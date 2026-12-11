"""Interactive native household robot viewer. No episode or dataset recording."""

import argparse
import base64
import contextlib
import hashlib
import io
import json
import math
import sys
import threading
import time

import mujoco
import numpy as np
from PIL import Image

from .domestic_model import ROOMS
from .household_cameras import FRONT_CAMERA, install_front_camera
from .household_ik import solve_pose
from .household_live_actions import GRASP_TOYS, LiveGrasp
from .household_mobile_env import make_native
from .household_mobile_navigation import base_action
from .room_detail import keep_camera_below_ceiling, native_camera_orbit
from .scanned_room_detail import SCANNED_GRASP_TOYS


class HouseholdRobotView:
    def __init__(self, seed, *, assets="authored", source_pillows=False, layout=None):
        if assets not in ("authored", "scanned"):
            raise ValueError("Choose a supported toy asset profile.")
        if assets == "scanned":
            from .scanned_room_detail import verify_scanned_toy_assets

            verify_scanned_toy_assets()
        self.asset_profile = assets
        self.source_pillows = source_pillows
        self.seed = seed
        from .storage_scene import process_room_xml, resolve_room, scene_summary

        scene = resolve_room(toys=assets, source_pillows=source_pillows, layout=layout)
        self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
        self.asset_models = scene_summary(scene)["assets"]
        self.env = make_native(
            asset="toy-car",
            seed=seed,
            has_renderer=False,
            has_offscreen_renderer=False,
            use_camera_obs=False,
            control_freq=20,
            horizon=1000000,
            ignore_done=True,
            load_model_on_init=False,
        )
        self.env.set_xml_processor(install_front_camera)
        self.env.set_xml_processor(lambda xml: process_room_xml(xml, scene.profile))
        self.env.reset()
        self.model, self.data = self.env.sim.model._model, self.env.sim.data._data
        self.native_model_sha256 = hashlib.sha256(self.env.sim.model.get_xml().encode()).hexdigest()
        self.model.vis.global_.offwidth = max(768, self.model.vis.global_.offwidth)
        self.model.vis.global_.offheight = max(512, self.model.vis.global_.offheight)
        self.robot = self.env.robots[0]
        ids = [self.model.joint(n).id for n in self.robot.robot_model.joints]
        self.qids, self.dofs = self.model.jnt_qposadr[ids], self.model.jnt_dofadr[ids]
        self.limits = self.model.jnt_range[ids]
        self.site = self.robot.eef_site_id["right"]
        self.base_site = self.env.household.base_site
        self.options = mujoco.MjvOption()
        self.options.geomgroup[0] = self.options.geomgroup[3] = 0
        self.options.sitegroup[:] = 0
        self.scene_camera = "play"
        self.primary_camera = "front"
        self.orbit = mujoco.MjvCamera()
        self.orbit.lookat[:] = [-0.35, -0.35, 0.55]
        self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = 4.8, 135.0, -35.0
        self.grip = -1.0
        self.grasp_action = None
        self.invalid = False
        self.message = "Live robot ready. Drive the base, move the arm and use the gripper."
        self.lock = threading.RLock()
        self.stop_event, self.ready, self.render_event = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        self.drive, self.arm = np.zeros(3), np.zeros(6)
        self.last_input = time.monotonic()
        self.cached_cameras, self.camera_time, self.render_error = {}, 0.0, None
        self.render_epoch = 0
        self.render_wall_time = time.monotonic()
        self.physics_thread = threading.Thread(target=self.physics_loop, daemon=True)
        self.render_thread = threading.Thread(target=self.render_loop, daemon=True)
        self.physics_thread.start()
        self.render_thread.start()
        if not self.ready.wait(50) or self.render_error:
            reason = self.render_error or "The native cameras did not become ready."
            self.close()
            raise RuntimeError(reason)

    def physics_loop(self):
        deadline = time.monotonic()
        while not self.stop_event.is_set():
            with self.lock:
                if not self.invalid:
                    camera_fresh = (
                        bool(self.cached_cameras) and time.monotonic() - self.render_wall_time < 1.0
                    )
                    fresh = time.monotonic() - self.last_input < 0.35 and camera_fresh
                    try:
                        if self.grasp_action and self.grasp_action.busy:
                            if self.grasp_action.status == "running":
                                if fresh:
                                    self.grasp_action.tick(self)
                                else:
                                    self.step_controls(
                                        self.data.qpos[self.qids], self.grip, np.zeros(3)
                                    )
                        else:
                            self.advance(
                                self.drive if fresh else np.zeros(3),
                                self.arm if fresh else np.zeros(6),
                                self.grip,
                            )
                        if not camera_fresh:
                            self.message = "Camera updating; robot movement is paused."
                    except Exception as exc:
                        if self.grasp_action and self.grasp_action.busy:
                            self.grasp_action.fail(str(exc))
                        else:
                            self.invalid = True
                            self.message = "Robot control stopped: " + str(exc)
            deadline += 0.05
            if time.monotonic() > deadline + 0.2:
                deadline = time.monotonic()
            self.stop_event.wait(max(0.0, deadline - time.monotonic()))

    def render_loop(self):
        renderer = None
        try:
            # The GL context stays on this thread. Render a private state copy
            # so a slow software renderer never blocks native control stepping.
            renderer = mujoco.Renderer(self.model, height=512, width=768)
            snapshot = mujoco.MjData(self.model)
            while not self.stop_event.is_set():
                next_frame = time.monotonic() + 0.25
                with self.lock:
                    snapshot.qpos[:] = self.data.qpos
                    snapshot.qvel[:] = self.data.qvel
                    snapshot.time = self.data.time
                    sample_time = float(self.data.time)
                    epoch = self.render_epoch
                    scene = self.scene_camera
                    primary = self.primary_camera
                    if not isinstance(scene, str):
                        keep_camera_below_ceiling(scene)
                        copied = mujoco.MjvCamera()
                        copied.lookat[:] = scene.lookat
                        copied.distance, copied.azimuth, copied.elevation = (
                            scene.distance,
                            scene.azimuth,
                            scene.elevation,
                        )
                        scene = copied
                mujoco.mj_forward(self.model, snapshot)
                images = {}
                main = (
                    ("front", "Front camera", FRONT_CAMERA)
                    if primary == "front"
                    else ("scene", "Scene camera", scene)
                )
                for key, name, camera in (
                    main,
                    ("wrist", "Wrist camera", "robot0_eye_in_hand"),
                ):
                    renderer.update_scene(snapshot, camera=camera, scene_option=self.options)
                    stream = io.BytesIO()
                    Image.fromarray(renderer.render().copy()).save(
                        stream, format="JPEG", quality=90
                    )
                    images[key] = dict(
                        name=name,
                        native_camera=camera if isinstance(camera, str) else "free scene camera",
                        image=base64.b64encode(stream.getvalue()).decode(),
                    )
                    if isinstance(camera, str):
                        camera_id = self.model.camera(camera).id
                        images[key]["mount_body"] = self.model.body(
                            self.model.cam_bodyid[camera_id]
                        ).name
                with self.lock:
                    if epoch == self.render_epoch:
                        self.cached_cameras, self.camera_time = images, sample_time
                        self.render_wall_time = time.monotonic()
                        self.ready.set()
                self.render_event.wait(max(0.01, next_frame - time.monotonic()))
                self.render_event.clear()
        except Exception as exc:
            with self.lock:
                self.render_error = str(exc)
                self.invalid = True
                self.message = "Camera renderer stopped. Reopen robot view."
            self.ready.set()
        finally:
            if renderer is not None:
                renderer.close()

    def frame(self):
        with self.lock:
            grasp = self.grasp_action.describe(self) if self.grasp_action else None
            message = grasp["message"] if grasp and not self.invalid else self.message
            if self.grasp_action and self.grasp_action.busy and not self.invalid:
                if time.monotonic() - self.render_wall_time >= 1.0:
                    message = "Grasp paused while the cameras update."
                elif time.monotonic() - self.last_input >= 0.35:
                    message = "Grasp paused while waiting for live controls."
            return dict(
                schema="roboscenario-household-robot-live-v1",
                recording=False,
                time_s=float(self.data.time),
                camera_time_s=self.camera_time,
                camera_age_s=max(0.0, float(self.data.time) - self.camera_time),
                camera_resolution_px=[768, 512],
                seed=self.seed,
                gripper_closed=self.grip > 0,
                physics_valid=not self.invalid,
                message=message,
                grasp=grasp,
                grasp_toys=SCANNED_GRASP_TOYS if self.asset_profile == "scanned" else GRASP_TOYS,
                asset_profile=self.asset_profile,
                source_pillows=getattr(self, "source_pillows", False),
                scene_identity=getattr(self, "scene_identity", None),
                asset_models=getattr(self, "asset_models", {}),
                native_model_sha256=getattr(self, "native_model_sha256", None),
                asset_labels={
                    "toy-car": "Scanned baby car",
                    "toy-train": "Scanned car-carrier train",
                    "robot-toy": "Scanned wooden robot",
                    "teddy": "Scanned teddy bear",
                }
                if self.asset_profile == "scanned"
                else {},
                material_scope=(
                    "Original 4K scans with rigid contacts. Car, train and wooden-robot "
                    "pickup checked. Teddy pickup remains in development. "
                    "Wheel motion and plush deformation are not simulated here."
                )
                if self.asset_profile == "scanned"
                else "",
                robot_state=dict(
                    base_position_m=self.data.site_xpos[self.base_site].tolist(),
                    tool_position_m=self.data.site_xpos[self.site].tolist(),
                    gripper_positions=[
                        float(self.data.qpos[self.model.joint(name).qposadr[0]])
                        for name in self.robot.gripper["right"].joints
                    ],
                ),
                cameras=self.cached_cameras,
                primary_camera="front" if "front" in self.cached_cameras else "scene",
            )

    def inside_floor(self, pose):
        state = self.env.household
        basis = self.data.site_xmat[self.base_site].reshape(3, 3)
        offset = basis.T @ (
            self.data.geom_xpos[state.chassis] - self.data.site_xpos[self.base_site]
        )
        c, s = math.cos(pose[2]), math.sin(pose[2])
        rotation = np.array([[c, -s], [s, c]])
        centre = np.asarray(pose[:2]) + rotation @ offset[:2]
        half = abs(rotation) @ self.model.geom_size[state.chassis, :2]
        floor = self.data.geom_xpos[state.floor, :2]
        extent = self.model.geom_size[state.floor, :2]
        return bool(
            np.all(centre - half > floor - extent + 0.01)
            and np.all(centre + half < floor + extent - 0.01)
        )

    def advance(self, drive, arm, grip):
        if self.invalid:
            raise ValueError("Reset the robot view before moving after a physics error.")
        self.grip = float(grip)
        self.message = "Live control · no recording."
        data = self.data
        rotation = data.site_xmat[self.base_site].reshape(3, 3)
        heading = math.atan2(rotation[1, 0], rotation[0, 0])
        goal = data.qpos[self.qids].copy()
        if np.any(arm):
            position = data.site_xpos[self.site] + rotation @ (np.asarray(arm[:3]) * 0.012)
            orientation = data.site_xmat[self.site].reshape(3, 3).copy()
            turn = rotation @ (np.asarray(arm[3:]) * 0.025)
            angle = float(np.linalg.norm(turn))
            if angle:
                quaternion = np.r_[math.cos(angle / 2), turn / angle * math.sin(angle / 2)]
                change = np.empty(9)
                mujoco.mju_quat2Mat(change, quaternion)
                orientation = change.reshape(3, 3) @ orientation
            solved = solve_pose(
                self.model,
                data.qpos.copy(),
                self.qids,
                self.dofs,
                self.limits,
                self.site,
                position,
                orientation,
                iterations=70,
            )
            if solved["position_error_m"] < 0.015 and solved["orientation_error_rad"] < 0.08:
                goal = np.asarray(solved["joints_rad"])
            else:
                self.message = "Arm reach limit. Move the base or change arm direction."
        target = np.r_[
            data.site_xpos[self.base_site, :2] + rotation[:2, :2] @ (np.asarray(drive[:2]) * 0.065),
            heading + float(drive[2]) * 0.1,
        ]
        base = base_action(self.env, target) if self.inside_floor(target) else np.zeros(3)
        if not self.inside_floor(target):
            self.message = "Room boundary reached. Drive back toward the room."
        self.step_controls(goal, self.grip, base)

    def step_controls(self, goal, grip, base, *, absolute=False):
        data = self.data
        self.grip = float(grip)
        delta = (np.asarray(goal) - data.qpos[self.qids]) / 0.12
        delta /= max(1.0, float(np.max(abs(delta))) / 0.3)
        action = self.robot.composite_controller.create_action_vector(
            {
                "right": np.asarray(goal) if absolute else delta,
                "right_gripper": [self.grip],
                "base": base,
                "torso": [0.0],
                "base_mode": 0.0,
            }
        )
        before = float(data.time)
        controller = self.robot.composite_controller.part_controllers["right"]
        original = controller.input_type
        try:
            if absolute:
                controller.input_type = "absolute"
            self.env.step(action)
        finally:
            controller.input_type = original
        warnings = (
            mujoco.mjtWarning.mjWARN_BADQPOS,
            mujoco.mjtWarning.mjWARN_BADQVEL,
            mujoco.mjtWarning.mjWARN_BADQACC,
            mujoco.mjtWarning.mjWARN_BADCTRL,
            mujoco.mjtWarning.mjWARN_CONTACTFULL,
            mujoco.mjtWarning.mjWARN_CNSTRFULL,
        )
        if (
            data.time - before < 0.046
            or any(data.warning[w].number for w in warnings)
            or np.any(data.xfrc_applied)
            or np.any(data.qfrc_applied)
        ):
            self.invalid = True
            raise ValueError("Native physics error. Reset the robot view to continue.")

    def activate_orbit(self):
        self.primary_camera = "scene"
        if isinstance(self.scene_camera, str):
            _, point, _, _, _ = ROOMS["living-room"]["views"][self.scene_camera]
            self.orbit.lookat[:] = point
            self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = native_camera_orbit(
                self.model, self.data, self.scene_camera, point
            )
        self.scene_camera = self.orbit
        self.render_event.set()

    def command(self, value):
        with self.lock:
            result = self._command(value)
        if value == {"action": "reset"}:
            if not self.ready.wait(8):
                raise ValueError("The cameras are still resetting. Reopen robot view.")
            return self.frame()
        return result

    def _command(self, value):
        if value == {"action": "frame"}:
            return self.frame()
        if value == {"action": "reset"}:
            if self.grasp_action:
                self.grasp_action.cancel()
                self.grasp_action = None
            self.render_epoch += 1
            self.ready.clear()
            self.env.household_seed = self.seed
            self.env.reset()
            self.invalid, self.grip = False, -1.0
            self.primary_camera = "front"
            self.drive, self.arm = np.zeros(3), np.zeros(6)
            self.last_input = time.monotonic()
            self.render_event.set()
            self.message = "Robot and room reset. No recording is active."
        elif value == {"action": "cancel-grasp"}:
            if self.grasp_action:
                self.grasp_action.cancel()
            self.drive, self.arm = np.zeros(3), np.zeros(6)
        elif set(value) == {"grasp"} and value["grasp"] in GRASP_TOYS:
            if self.asset_profile == "scanned" and value["grasp"] not in SCANNED_GRASP_TOYS:
                raise ValueError("Scanned pickup supports the car, train and wooden robot.")
            if self.invalid:
                raise ValueError("Reset the robot view after a physics error.")
            if self.grasp_action and self.grasp_action.busy:
                raise ValueError("Cancel the current grasp before choosing another toy.")
            if self.grip > 0:
                raise ValueError("Open the gripper before starting another grasp.")
            self.drive, self.arm = np.zeros(3), np.zeros(6)
            if self.asset_profile == "scanned":
                from .mesh_live_grasp import MeshLiveGrasp

                self.grasp_action = MeshLiveGrasp(self, value["grasp"])
            else:
                self.grasp_action = LiveGrasp(self, value["grasp"])
            self.last_input = time.monotonic()
            self.grasp_action.thread.start()
        elif set(value) == {"drive", "arm", "gripper"}:
            for key, count in (("drive", 3), ("arm", 6)):
                if (
                    not isinstance(value[key], list)
                    or len(value[key]) != count
                    or any(
                        type(n) not in (int, float) or not math.isfinite(n) or abs(n) > 1
                        for n in value[key]
                    )
                ):
                    raise ValueError("Choose finite robot controls between -1 and 1.")
            if type(value["gripper"]) not in (int, float) or value["gripper"] not in (-1, 1):
                raise ValueError("Choose open or closed gripper.")
            if self.invalid:
                raise ValueError("Reset the robot view after a physics error.")
            self.last_input = time.monotonic()
            if self.grasp_action and self.grasp_action.busy:
                return self.frame()
            self.drive, self.arm = np.asarray(value["drive"]), np.asarray(value["arm"])
            self.grip, self.last_input = float(value["gripper"]), time.monotonic()
        elif set(value) == {"primary_camera"} and value["primary_camera"] in ("front", "scene"):
            self.primary_camera = value["primary_camera"]
            self.render_event.set()
        elif set(value) == {"camera"}:
            direction = value["camera"]
            if direction not in ("left", "right", "up", "down", "near", "far"):
                raise ValueError("Choose a scene camera control.")
            self.activate_orbit()
            if direction in ("left", "right"):
                self.orbit.azimuth += -12 if direction == "left" else 12
            elif direction in ("up", "down"):
                self.orbit.elevation = np.clip(
                    self.orbit.elevation + (-8 if direction == "up" else 8), -85, -5
                )
            else:
                self.orbit.distance = np.clip(
                    self.orbit.distance * (0.85 if direction == "near" else 1.15), 0.8, 8.0
                )
        elif set(value) == {"focus"}:
            name = value["focus"]
            try:
                body = self.model.body(name).id
            except KeyError as exc:
                raise ValueError("Choose a room asset.") from exc
            self.orbit.lookat[:] = self.data.xipos[body]
            self.orbit.distance = 1.8
            self.scene_camera = self.orbit
            self.primary_camera = "scene"
            self.render_event.set()
        elif set(value) == {"view"} and value["view"] in (
            "play",
            "overview",
            "storage",
            "lounge",
            "media",
            "reading",
        ):
            self.model.camera(value["view"])
            self.scene_camera = value["view"]
            self.primary_camera = "scene"
            self.render_event.set()
        else:
            raise ValueError("Choose a valid live robot command.")
        return self.frame()

    def close(self):
        with self.lock:
            if self.grasp_action:
                self.grasp_action.cancel()
        self.stop_event.set()
        self.render_event.set()
        for thread in (self.physics_thread, self.render_thread):
            thread.join(timeout=3)
        self.env.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=4101)
    parser.add_argument("--assets", choices=("authored", "scanned"), default="authored")
    parser.add_argument("--source-pillows", action="store_true")
    parser.add_argument("--layout", choices=("rover", "rover-source-storage"))
    args = parser.parse_args(argv)
    view = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            view = HouseholdRobotView(
                args.seed,
                assets=args.assets,
                source_pillows=args.source_pillows,
                layout=args.layout,
            )
        for line in sys.stdin:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    value = view.command(json.loads(line))
            except (ValueError, KeyError) as exc:
                value = {"error": str(exc)}
            print(json.dumps(value, allow_nan=False), flush=True)
    except Exception as exc:
        print(json.dumps({"unavailable": str(exc)}), flush=True)
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
