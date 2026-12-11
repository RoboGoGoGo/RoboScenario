"""Current native laundry interaction, with actuated drums and a door interlock."""

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

from . import laundry_current
from .laundry import LaundryRoom as LegacyLaundryRoom
from .laundry_model import VIEWS


class MotorDynamics:
    def __init__(self, room, module):
        self.room, self.module = room, module

    def __getattr__(self, name):
        return getattr(self.module, name)

    def mj_step(self, model, data, nstep=1):
        for _ in range(nstep):
            self.room.before_step()
            for name, (dof, actuator) in self.room.drums.items():
                if self.room.running[name]:
                    torque = 2.5 * (2.0 - data.qvel[dof])
                else:
                    q = int(model.joint(name + "_drum").qposadr[0])
                    torque = 30 * (self.room.drum_hold[name] - data.qpos[q]) - 8 * data.qvel[dof]
                data.ctrl[actuator] = self.room.np.clip(torque, -3, 3)
            self.module.mj_step(model, data)


class LaundryRoom(LegacyLaundryRoom):
    def __init__(self, seed, *, release=None):
        import mujoco
        import numpy as np

        if mujoco.__version__ != "4.1.0":
            raise ValueError(
                "The current laundry worker requires its checked MuJoCo 4.1.0 environment"
            )
        self.np = np
        self.config = laundry_current.read_release(release)
        scene = laundry_current.resolve_room(release=release)
        self.layout = "rover"
        self.native_model_sha256 = hashlib.sha256(scene.xml.encode()).hexdigest()
        self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
        self.model = mujoco.MjModel.from_xml_string(scene.xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        from .laundry_cloth import Textiles

        self.textiles = Textiles(self.model, self.data, self.config)
        self.motions = {}
        self.hands = None
        self.drums = {
            name: (
                int(self.model.joint(name + "_drum").dofadr[0]),
                self.model.actuator(name + "_drum_motor").id,
            )
            for name in ("washer", "dryer")
        }
        self.running = {name: False for name in self.drums}
        self.drum_hold = {name: 0.0 for name in self.drums}
        self.mj = MotorDynamics(self, mujoco)
        self.hinge = self.model.joint("washer_hinge")
        self.item = self.model.body("practice_block").id
        self.collision = self.model.geom("practice_block_collision").id
        self.drive = int(self.hinge.dofadr[0])
        self.q = int(self.hinge.qposadr[0])
        self.q_item = int(self.model.joint("practice_block_free").qposadr[0])
        self.renderer, self.orbit, self.view = None, None, "overview"
        self.step_seconds = 0.0
        self.reset(seed)

    def reset(self, seed):
        self.motions = {}
        self.hands = None
        self.running = {name: False for name in self.drums}
        self.drum_hold = {name: 0.0 for name in self.drums}
        super().reset(seed)
        from .laundry_textile_hands import MixedLaundryHands

        self.hands = MixedLaundryHands(self)
        self.mj.mj_step(self.model, self.data, nstep=320)

    def before_step(self):
        if self.hands is not None and hasattr(self.hands, "before_step"):
            self.hands.before_step()
        for name, motion in list(self.motions.items()):
            q, dof = motion["q"], motion["dof"]
            slide, target = motion["slide"], motion["target"]
            motion["setpoint"] += float(
                self.np.clip(
                    target - motion["setpoint"],
                    -motion["speed"] * self.model.opt.timestep,
                    motion["speed"] * self.model.opt.timestep,
                )
            )
            motion["remaining"] -= 1
            reached = (
                abs(target - self.data.qpos[q]) < (0.0025 if slide else 0.012)
                and abs(self.data.qvel[dof]) < 0.02
            )
            if reached or motion["remaining"] <= 0:
                self.data.qfrc_applied[dof] = 0
                del self.motions[name]
                self.message = (
                    name.replace("_", " ").title() + " reached its target."
                    if reached
                    else "The fixture stopped before its target. Clear the opening and try again."
                )
            else:
                self.data.qfrc_applied[dof] = self.np.clip(
                    motion["kp"] * (motion["setpoint"] - self.data.qpos[q])
                    - motion["kd"] * self.data.qvel[dof],
                    -motion["limit"],
                    motion["limit"],
                )

    def set_drum(self, name, enabled):
        joint = self.model.joint(name + "_hinge")
        if enabled and (
            abs(self.data.qpos[int(joint.qposadr[0])]) > math.radians(3)
            or self.hands.held
            or name in self.motions
        ):
            raise ValueError(
                "Close the appliance door and place the held item before spinning the drum."
            )
        self.running[name] = enabled
        if not enabled:
            self.stop_drum(name)
        self.message = name.title() + (" drum spinning." if enabled else " drum stopping.")

    def stop_drum(self, name):
        self.running[name] = False
        self.drum_hold[name] = float(
            self.data.qpos[int(self.model.joint(name + "_drum").qposadr[0])]
        )
        dof, _ = self.drums[name]
        stable = 0
        for _ in range(2500):
            stable = stable + 1 if abs(self.data.qvel[dof]) < 0.01 else 0
            if stable >= 20:
                break
            self.mj.mj_step(self.model, self.data)
        if stable < 20:
            raise ValueError("The drum is still slowing down. Wait before opening the door.")

    def go_door(self, opened):
        if opened:
            self.stop_drum("washer")
        self._fixture("washer", opened)

    def move_fixture(self, name, opened):
        if name == "dryer" and opened:
            self.stop_drum("dryer")
        self._fixture(name, opened)

    def _fixture(self, name, opened):
        joint = self.model.joint(name + "_hinge")
        q, dof = int(joint.qposadr[0]), int(joint.dofadr[0])
        slide = int(joint.type[0]) == int(self.mj.mjtJoint.mjJNT_SLIDE)
        target = float(joint.range[1]) * 0.97 if opened else 0.0
        setpoint = float(self.data.qpos[q])
        speed = 0.08 if slide else 0.6
        limit = 55.0 if slide else 14.0
        kp, kd = (600.0, 60.0) if slide else (90.0, 18.0)
        if name == "tap":
            kp, kd, limit = 2.0, 0.2, 1.2
        self.motions[name] = dict(
            q=q,
            dof=dof,
            slide=slide,
            target=target,
            setpoint=setpoint,
            speed=speed,
            limit=limit,
            kp=kp,
            kd=kd,
            remaining=math.ceil((abs(target - setpoint) / speed + 3) / self.model.opt.timestep),
        )
        self.message = name.replace("_", " ").title() + (" opening…" if opened else " closing…")

    def state(self):
        value = super().state()
        textile_metrics = self.textiles.metrics(self.mj)
        for asset in value["assets"]:
            asset["blocked_by"] = self.hands.gate(asset["id"])
            if asset["id"] in textile_metrics:
                asset.update(textile_metrics[asset["id"]])
        body = self.model.body("washer").id
        local = self.data.xmat[body].reshape(3, 3).T @ (
            self.data.geom_xpos[self.collision] - self.data.xpos[body]
        )
        value["stored"] = bool(
            any("washer-drum" in name for name in value["support"])
            and abs(local[1] + 0.02) < 0.29
            and local[0] ** 2 + (local[2] - 0.65) ** 2 < 0.263**2
        )
        value.update(
            scene_identity=self.scene_identity,
            simulation_time_s=float(self.data.time),
            simulation_running=bool(any(self.running.values()) or self.motions or self.hands.held),
            recording=False,
            native_backend="mujoco-4.1.0",
            fixture_states={name + "-drum": enabled for name, enabled in self.running.items()},
            drums={
                name: dict(
                    running=self.running[name],
                    speed_rpm=float(self.data.qvel[dof]) * 60 / (2 * math.pi),
                    torque_nm=float(self.data.actuator_force[actuator]),
                    angle_rad=float(
                        self.data.qpos[int(self.model.joint(name + "_drum").qposadr[0])]
                    ),
                )
                for name, (dof, actuator) in self.drums.items()
            },
            step_seconds=self.step_seconds,
            fixture_motions=sorted(self.motions),
            textiles=textile_metrics,
            manual_textile_force_n=self.hands.grip["peak_force_n"] if self.hands.grip else 0.0,
            peak_sampled_textile_edge_strain=self.hands.peak_edge_strain,
        )
        return value

    def frame(self):
        if any(self.running.values()) or self.motions or self.hands.held:
            start = time.monotonic()
            self.mj.mj_step(self.model, self.data, nstep=50)
            self.step_seconds = time.monotonic() - start
        result = super().frame()
        if self.hands.selected in self.textiles.records:
            from .laundry import HEIGHT, WIDTH

            fid = self.textiles.records[self.hands.selected]["fid"]
            self.renderer.enable_segmentation_rendering()
            try:
                pixels = self.renderer.render()
                ys, xs = self.np.nonzero(
                    (pixels[:, :, 0] == fid) & (pixels[:, :, 1] == self.mj.mjtObj.mjOBJ_FLEX)
                )
                if len(xs):
                    closest = self.np.argmin((xs - xs.mean()) ** 2 + (ys - ys.mean()) ** 2)
                    result["pin"] = dict(
                        x=float((xs[closest] + 0.5) / WIDTH), y=float((ys[closest] + 0.5) / HEIGHT)
                    )
            finally:
                self.renderer.disable_segmentation_rendering()
        return result

    def camera_ray(self, pixel):
        from .laundry import HEIGHT, WIDTH

        if self.renderer is None:
            self.image(self.view)
        camera = self.renderer.scene.camera[0]
        eye = (camera.pos + self.renderer.scene.camera[1].pos) / 2
        span = camera.frustum_top - camera.frustum_bottom
        ray = (
            camera.forward * camera.frustum_near
            + self.np.cross(camera.forward, camera.up) * ((pixel[0] - 0.5) * span * WIDTH / HEIGHT)
            + camera.up
            * ((camera.frustum_top + camera.frustum_bottom) / 2 + (0.5 - pixel[1]) * span)
        )
        return eye, ray / self.np.linalg.norm(ray)

    def point(self, pixel):
        eye, ray = self.camera_ray(pixel)
        if self.hands.held in self.textiles.records:
            position = self.hands.center(self.hands.held)
            if abs(ray[2]) < 0.08:
                raise ValueError("Choose a nearby surface in the camera view.")
            distance = (position[2] - eye[2]) / ray[2]
            if distance <= 0:
                raise ValueError("Choose a point in front of the camera.")
            delta = eye + distance * ray - position
            self.hands._move(
                position + delta * min(1.0, 0.5 / max(0.001, self.np.linalg.norm(delta)))
            )
            self.message = "Towel moved. Place it on a surface or drop it."
            return
        if not self.hands.held:
            found = self.np.full(1, -1, dtype=self.np.int32)
            distance = self.mj.mj_ray(
                self.model,
                self.data,
                eye,
                ray,
                self.np.array([1, 1, 0, 0, 0, 0], dtype=self.np.uint8),
                1,
                -1,
                found,
            )
            best = distance if distance >= 0 else float("inf")
            textile = None
            for name, record in self.textiles.records.items():
                hit = self.mj.mj_rayFlex(
                    self.model, self.data, 0, False, False, True, False, record["fid"], eye, ray
                )
                if 0 <= hit < best:
                    best, textile = hit, name
            if textile:
                self.hands.select(textile)
                self.selected_fixture = None
                self.message = self.hands.message
                return
            if found[0] >= 0:
                body = int(self.model.geom_bodyid[int(found[0])])
                controls = {
                    "washer": "washer",
                    "washer_door": "washer",
                    "washer_drum": "washer-drum",
                    "dryer": "dryer",
                    "dryer_door": "dryer",
                    "dryer_drum": "dryer-drum",
                    "wall_storage": "storage",
                    "storage_door": "storage",
                    "utility_sink": "sink",
                    "sink_cabinet_door": "sink-door",
                    "tap_lever": "sink",
                    "folding_unit": "folding",
                    "drawer_top": "drawer-top",
                    "drawer_middle": "drawer-middle",
                    "drawer_bottom": "drawer-bottom",
                }
                while body:
                    name = self.model.body(body).name
                    if name in controls:
                        self.selected_fixture = controls[name]
                        self.hands.selected = None
                        self.message = "Fixture selected."
                        return
                    body = int(self.model.body_parentid[body])
        return super().point(pixel)

    def command(self, value):
        if not isinstance(value, dict):
            raise ValueError("Choose a listed laundry command.")
        if value == {"action": "frame"}:
            return self.frame()
        if set(value) == {"focus"} and value["focus"] in self.textiles.records:
            self.hands.select(value["focus"])
            self.selected_fixture = None
            self.orbit = self.mj.MjvCamera()
            self.orbit.lookat[:] = self.hands.center(value["focus"])
            self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = 1.0, 90, -35
            return self.frame()
        if set(value) == {"fixture", "open"} and value["fixture"] in ("washer-drum", "dryer-drum"):
            if type(value["open"]) is not bool:
                raise ValueError("Choose spin or stop.")
            self.set_drum(value["fixture"].split("-")[0], value["open"])
            return self.frame()
        if set(value) == {"focus"} and value["focus"] in ("washer-drum", "dryer-drum"):
            self.view, self.orbit = "transfer", None
            self.selected_fixture = value["focus"]
            self.hands.selected = None
            return self.frame()
        return super().command(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("interact", "render"), required=True)
    parser.add_argument("--seed", type=int, default=3101)
    parser.add_argument("--layout", choices=("rover",), default="rover")
    parser.add_argument("--release", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        room = LaundryRoom(args.seed, release=args.release)
    except (ValueError, OSError) as error:
        if args.mode == "interact":
            print(json.dumps(dict(unavailable=str(error))), flush=True)
            raise SystemExit(2)
        raise
    try:
        if args.mode == "interact":
            for line in sys.stdin:
                try:
                    reply = room.command(json.loads(line))
                except (ValueError, KeyError, TypeError) as error:
                    reply = dict(error=str(error))
                print(json.dumps(reply, allow_nan=False), flush=True)
        else:
            from PIL import Image

            if args.output is None:
                parser.error("--output is required")
            args.output.mkdir(parents=True, exist_ok=False)
            for view in VIEWS:
                room.view = view
                Image.fromarray(room.image(view)).save(args.output / (view + ".png"))
            (args.output / "summary.json").write_text(
                json.dumps(
                    dict(
                        passed=True,
                        model_sha256=room.native_model_sha256,
                        views=list(VIEWS),
                        recording=False,
                    ),
                    indent=2,
                )
                + "\n"
            )
    finally:
        room.close()


if __name__ == "__main__":
    main()
