"""Live native scene shared by the manual drawer control and the robot probe."""

import argparse
import base64
import io
import json
import math
import sys
from contextlib import redirect_stdout
from pathlib import Path

from .drawer_open_teacher import DrawerOpenRecoveryTeacher
from .kitchen_hands import ObjectHands
from .kitchen_parts import DEFAULT_PART, PARTS
from .kitchen_stock import make_stock_scene, parse_scene
from .original_pull_teacher import MeasuredDrawerPullTeacher

FIXTURE = PARTS[DEFAULT_PART].fixture
WIDTH, HEIGHT = 900, 540
TARGET = 0.95


class StockPullTeacher(DrawerOpenRecoveryTeacher):
    supported_tasks = ("RoboScenarioStockedKitchen",)


class StockMeasuredPullTeacher(MeasuredDrawerPullTeacher):
    supported_tasks = StockPullTeacher.supported_tasks


class PrepDrawer:
    def __init__(
        self,
        raw,
        seed,
        *,
        show_robot=False,
        offset=(-0.36, -0.20),
        robot_part=DEFAULT_PART,
        robot_torso_height=None,
        max_steps=750,
    ):
        import mujoco
        import numpy as np

        self.mj, self.np = mujoco, np
        room, _, _ = parse_scene(raw)
        self.env, blueprint = make_stock_scene(
            raw,
            room,
            interaction_drawer=PARTS[robot_part].fixture if show_robot else None,
            interaction_offset=offset if show_robot else None,
            interaction_torso_height=robot_torso_height if show_robot else None,
            max_steps=max_steps,
        )
        self.renderer = None
        try:
            self.env.reset(seed)
            self.native = self.env.env
            self.drawer = self.native.drawer = self.native.get_fixture(
                PARTS[robot_part].fixture if show_robot else FIXTURE
            )
            self.model = self.native.sim.model._model
            self.data = self.native.sim.data._data
            self.views = raw["views"]
            self.show_robot = show_robot
            self.camera = mujoco.MjvCamera()
            self.select(robot_part if show_robot else DEFAULT_PART)
            self.zero = np.zeros(len(self.env.spec.action_names))
            for _ in range(18):
                self.env.step(self.zero)
            self.hands = ObjectHands(self)
            self.part_bodies = {
                int(self.model.joint(f"{part.fixture}_{part.joint}").bodyid[0]): key
                for key, part in PARTS.items()
            }
            self.stock_positions = {
                item.name: (body, self.data.xpos[body].copy())
                for item in self.native.stock_items
                if item.station in self.native.stock_bays
                for body in [self.model.body(self.native.objects[item.name].root_body).id]
            }
            self.opts = mujoco.MjvOption()
            self.opts.geomgroup[0], self.opts.geomgroup[1] = 0, 1
            layout = blueprint["layout"]["room"]
            removed = {row["name"] for row in layout["walls"] if row["wall_side"] == "front"}
            removed |= {
                win["name"] for win in layout.get("windows", []) if win["attach_to"] in removed
            }
            hidden = tuple(name + "_room" for name in removed)
            if not show_robot:
                hidden += ("robot0_", "gripper0_", "mobilebase0_")
            for i in range(self.model.ngeom):
                if self.model.geom(i).name.startswith(hidden) or self.model.body(
                    self.model.geom_bodyid[i]
                ).name.startswith(hidden):
                    self.model.geom_rgba[i, 3] = 0
        except BaseException:
            self.close()
            raise

    @property
    def fraction(self):
        return float(self.np.clip(self.data.qpos[self.qpos] / self.stroke, 0, 1))

    def select(self, key):
        if getattr(self, "hands", None) and self.hands.held:
            raise ValueError("Place or drop the held item before switching fixtures.")
        if not isinstance(key, str) or key not in PARTS:
            raise ValueError("Choose a listed kitchen fixture.")
        part = PARTS[key]
        joint = self.model.joint(f"{part.fixture}_{part.joint}")
        hinge = part.mode == "hinge"
        expected = self.mj.mjtJoint.mjJNT_HINGE if hinge else self.mj.mjtJoint.mjJNT_SLIDE
        if joint.type[0] != expected:
            raise ValueError(f"{part.title} is missing its native joint.")
        fixture = self.native.get_fixture(part.fixture)
        limit = joint.range[0] if part.travel < 0 else joint.range[1]
        stroke = (
            -float(fixture.size[1] * 0.55) if part.mode == "drawer" else limit * abs(part.travel)
        )
        if not joint.range[0] <= stroke <= joint.range[1] or abs(stroke) < 0.01:
            raise ValueError(f"{part.title} is outside its native travel limits.")
        self.key, self.part, self.hinge = key, part, hinge
        if getattr(self, "hands", None):
            self.hands.selected = None
            self.hands.message = ""
        self.joint = joint.id
        moving = {int(joint.bodyid[0])}
        for body in range(1, self.model.nbody):
            if int(self.model.body_parentid[body]) in moving:
                moving.add(body)
        self.moving = moving
        self.qpos = int(joint.qposadr[0])
        self.dof = int(joint.dofadr[0])
        self.stroke = float(stroke)
        self.handle = self.model.geom(f"{part.fixture}_{part.handle}").id
        point = self.data.geom_xpos[self.handle].copy()
        self.origin = point.copy()
        axis = self.data.xaxis[self.joint] * self.np.sign(stroke)
        if part.mode == "drawer":
            origin = point - self.data.xaxis[self.joint] * self.data.qpos[self.qpos]
            self.camera.lookat[:] = (
                origin + axis * 0.15 + [0, 0, 0.15 if key == DEFAULT_PART else 0.27]
            )
            self.camera.distance = 1.75 if not self.show_robot else 2.32
            self.camera.azimuth = self.np.degrees(self.np.arctan2(axis[1], axis[0])) + 146
            self.camera.elevation = -23
        else:
            view = self.views[part.view]
            self.set_camera(view, zoom=1.16)
            if key == "freezer":
                self.camera.lookat[:] += [0, -0.08, -0.56]
                self.camera.distance *= 1.18
            if key == "fridge":
                self.camera.lookat[:] += [0.13, -0.24, -0.06]
                self.camera.distance *= 1.41

    def set_camera(self, view, *, zoom=1):
        self.camera.lookat[:] = view["target_m"]
        self.camera.distance = view["distance_m"] * zoom
        self.camera.azimuth = view["azimuth_deg"]
        self.camera.elevation = view["elevation_deg"]

    def part_fraction(self, key):
        part = PARTS[key]
        joint = self.model.joint(f"{part.fixture}_{part.joint}")
        if part.mode == "drawer":
            travel = -float(self.native.get_fixture(part.fixture).size[1] * 0.55)
        else:
            travel = joint.range[0 if part.travel < 0 else 1] * abs(part.travel)
        return float(self.np.clip(self.data.qpos[joint.qposadr[0]] / travel, 0, 1))

    def select_pixel(self, point):
        self.renderer.update_scene(self.data, camera=self.camera, scene_option=self.opts)
        self.renderer.enable_segmentation_rendering()
        try:
            image = self.renderer.render()
        finally:
            self.renderer.disable_segmentation_rendering()
        x, y = min(WIDTH - 1, int(point[0] * WIDTH)), min(HEIGHT - 1, int(point[1] * HEIGHT))
        geom, kind = image[y, x]
        if geom < 0 or kind != self.mj.mjtObj.mjOBJ_GEOM:
            self.hands.message = "No interactive item at that point."
            return
        body = int(self.model.geom_bodyid[geom])
        item = self.hands.owner(body)
        if item is not None:
            self.hands.select(item, view=None, keep_camera=True)
            return
        while body:
            if body in self.part_bodies:
                self.select(self.part_bodies[body])
                return
            body = int(self.model.body_parentid[body])
        self.hands.message = "No interactive item at that point."

    def move(self, fraction):
        """Bounded force or torque on the native joint. Contacts aren't bypassed."""
        if self.hands.selected:
            raise ValueError("Select a fixture before moving its joint.")
        if type(fraction) not in (float, int) or not 0 <= fraction <= 1:
            raise ValueError("Choose a fixture position from 0 to 1.")
        target = self.stroke * fraction
        # Thin cupboard leaves have much lower inertia than an appliance door.
        # Their existing passive damping is sufficient near the target; high
        # explicit derivative gains cause the small hinges to chatter.
        if self.key.startswith("cupboard-"):
            kp, kd, limit, steps = 18, 0.65, 5, 1000
        elif self.hinge:
            kp, kd, limit, steps = 60, 8, 16, 1900
        elif self.key == "freezer":
            kp, kd, limit, steps = 200, 22, 42, 1900
        else:
            kp, kd, limit, steps = 360, 34, 32, 360
        try:
            for _ in range(steps):
                error = target - self.data.qpos[self.qpos]
                speed = self.data.qvel[self.dof]
                if abs(error) < max(0.0015, abs(self.stroke) * 0.02) and abs(speed) < 0.025:
                    break
                self.data.qfrc_applied[self.dof] = self.np.clip(
                    kp * error - kd * speed, -limit, limit
                )
                self.mj.mj_step(self.model, self.data)
        finally:
            self.data.qfrc_applied[self.dof] = 0

    def render(self):
        if self.renderer is None:
            gl = self.model.vis.global_
            gl.offwidth, gl.offheight = WIDTH, HEIGHT
            self.renderer = self.mj.Renderer(self.model, height=HEIGHT, width=WIDTH)
        self.renderer.update_scene(self.data, camera=self.camera, scene_option=self.opts)
        return self.renderer.render()

    def camera_basis(self):
        cam = self.renderer.scene.camera[0]
        other = self.renderer.scene.camera[1]
        eye = (cam.pos + other.pos) / 2
        right = self.np.cross(cam.forward, cam.up)
        return cam, eye, right, cam.forward

    def camera_ray(self, pixel):
        cam, eye, right, forward = self.camera_basis()
        span = cam.frustum_top - cam.frustum_bottom
        center = (cam.frustum_top + cam.frustum_bottom) / 2
        ray = (
            forward * cam.frustum_near
            + right * ((pixel[0] - 0.5) * span * WIDTH / HEIGHT)
            + cam.up * (center + (0.5 - pixel[1]) * span)
        )
        return eye, ray / self.np.linalg.norm(ray)

    def frame(self):
        from PIL import Image

        image = self.render()
        cam, eye, right, _ = self.camera_basis()
        center = (cam.frustum_top + cam.frustum_bottom) / 2
        span = cam.frustum_top - cam.frustum_bottom

        def project(point):
            local = point - eye
            depth = local @ cam.forward
            if depth < 0.001:
                return [-1, -1]
            return [
                float(0.5 + (local @ right * cam.frustum_near / depth) / span * HEIGHT / WIDTH),
                float(0.5 - (local @ cam.up * cam.frustum_near / depth - center) / span),
            ]

        pos = self.data.geom_xpos[self.handle].copy()
        axis = self.data.xaxis[self.joint]
        if self.hinge:
            pivot = self.data.xanchor[self.joint]
            radial = pos - pivot
            delta = self.stroke * 0.08
            next_pos = (
                pivot + radial * math.cos(delta) + self.np.cross(axis, radial) * math.sin(delta)
            )
            next_pos += axis * (axis @ radial) * (1 - math.cos(delta))
            drag_axis = (self.np.array(project(next_pos)) - project(pos)) / 0.08
        else:
            # Compare the endpoints of the full straight stroke, not the
            # perspective-dependent local motion of this sample.
            start = pos - axis * self.data.qpos[self.qpos]
            drag_axis = self.np.array(project(start + axis * self.stroke)) - project(start)
        out = io.BytesIO()
        Image.fromarray(image).save(out, format="JPEG", quality=84)
        name = self.hands.selected
        body = self.hands.bodies[name] if name else None
        item_pos = self.data.xipos[body].copy() if body is not None else None
        collisions = set()
        for c in self.data.contact[: self.data.ncon]:
            a, b = c.geom1, c.geom2
            if (int(self.model.geom_bodyid[a]) in self.moving) != (
                int(self.model.geom_bodyid[b]) in self.moving
            ) and c.dist < -0.001:
                collisions.add((self.model.geom(a).name, self.model.geom(b).name))
        return {
            "part": self.key,
            "part_positions": {key: self.part_fraction(key) for key in PARTS},
            "fixture": self.part.fixture,
            "fraction": self.fraction,
            "travel_m": float(abs(self.data.qpos[self.qpos])) if not self.hinge else None,
            "range_m": abs(self.stroke) if not self.hinge else None,
            "angle_deg": abs(math.degrees(self.data.qpos[self.qpos])) if self.hinge else None,
            "handle": project(pos),
            "drag_axis": drag_axis.tolist(),
            "joint_velocity": float(self.data.qvel[self.dof]),
            "joint_damping": float(self.model.dof_damping[self.dof]),
            "joint_friction": float(self.model.dof_frictionloss[self.dof]),
            "object": name,
            "held": self.hands.held,
            "blocked_by": self.hands.gate(name),
            "item_position": item_pos.tolist() if item_pos is not None else None,
            "item_pin": project(item_pos) if item_pos is not None else None,
            "item_supported": self.hands._supported(body) if body is not None else None,
            "message": self.hands.message,
            "collisions": sorted(collisions),
            "stock_drift_m": max(
                (
                    float(self.np.linalg.norm(self.data.xpos[body] - initial))
                    for body, initial in self.stock_positions.values()
                ),
                default=0.0,
            ),
            "image": base64.b64encode(out.getvalue()).decode("ascii"),
        }

    def close(self):
        if self.renderer is not None:
            self.renderer.close()
        self.env.close()


def robot_probe(scene, seed, output, *, measured=True, record=False):
    from PIL import Image

    output.mkdir(parents=True, exist_ok=False)
    Image.fromarray(scene.render()).save(output / "start.png")
    policy = (StockMeasuredPullTeacher if measured else StockPullTeacher)(scene.env)
    (torso_qpos,) = scene.native.robots[0]._ref_torso_joint_pos_indexes
    torso_start = float(scene.data.qpos[torso_qpos])
    start = scene.fraction
    consecutive = peak = 0
    details = []
    frames = []
    for step in range(700):
        action = policy.action()
        # Run the native controller. Never move the drawer via the manual driver.
        scene.native.step(action)
        fraction = scene.fraction
        if record and step % 4 == 0:
            frames.append(Image.fromarray(scene.render()).resize((600, 360)))
        if step % 10 == 0:
            details.append(
                [step, fraction, policy.stage, policy.retry, policy.arm.ref_pos.tolist()]
            )
        peak = max(peak, fraction)
        consecutive = consecutive + 1 if fraction >= TARGET else 0
        if consecutive >= 8:
            break
    result = {
        "seed": seed,
        "part": scene.key,
        "fixture": scene.drawer.name,
        "steps": step + 1,
        "initial": start,
        "final": scene.fraction,
        "peak": peak,
        "robot_anchor": scene.native.init_robot_base_pos_anchor.tolist(),
        "robot_initial_torso_m": torso_start,
        "handle_start": scene.origin.tolist(),
        "passed": start < 0.02
        and consecutive >= 8
        and policy.counts.get("original_pull_contact_ticks", 0) > 0,
        "contacts": policy.counts,
        "trace": details,
        "scope": "Privileged scripted robot controller with native contact, not a learned policy.",
    }
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    final = Image.fromarray(scene.render())
    final.save(output / "final.png")
    if frames:
        frames[0].save(
            output / "robot.gif",
            save_all=True,
            append_images=[*frames[1:], final.resize((600, 360))],
            duration=[200] * len(frames) + [1200],
            loop=0,
        )
    return 0 if result["passed"] else 1


def audit_stocked_items(scene, output):
    """Isolate each pickup from the same physical stocked start."""
    for part in ("fridge", "cupboard-left", "cupboard-right"):
        scene.select(part)
        scene.move(1)
    signature = scene.mj.mjtState.mjSTATE_INTEGRATION
    saved = scene.np.empty(scene.mj.mj_stateSize(scene.model, signature))
    scene.mj.mj_getState(scene.model, scene.data, saved, signature)
    rows = []
    for name, body in scene.hands.bodies.items():
        scene.mj.mj_setState(scene.model, scene.data, saved, signature)
        scene.mj.mj_forward(scene.model, scene.data)
        scene.hands = ObjectHands(scene)
        scene.hands.select(name)
        start = scene.data.xipos[body].copy()
        scene.hands.pick()
        lifted = scene.data.xipos[body].copy()
        held = scene.hands.held == name
        clear = scene.hands.gate(name) is None
        bay = scene.hands.items[name].station in scene.native.stock_bays
        withdrawn = not bay or name in scene.hands.staged
        pick_message = scene.hands.message
        if held:
            scene.hands.release(place=False)
        rows.append(
            {
                "name": name,
                "held": held,
                "height_gain_m": float(lifted[2] - start[2]),
                "opened_storage": clear,
                "withdrawn": withdrawn,
                "settled_after_release": scene.hands._supported(body),
                "pick_message": pick_message,
            }
        )
        output.write_text(json.dumps(rows, indent=2) + "\n")
    return not all(
        row["held"] and row["withdrawn"] and row["settled_after_release"] for row in rows
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--seed", type=int, default=1181)
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--robot-report", type=Path)
    reports.add_argument(
        "--fridge-report", type=Path, help="Run the headless PandaOmron hinge probe"
    )
    reports.add_argument(
        "--fridge-transfer-report",
        type=Path,
        help="Run the headless PandaOmron fridge-to-worktop probe",
    )
    reports.add_argument(
        "--asset-report", type=Path, help="Audit native pickup and drop for each item"
    )
    reports.add_argument(
        "--access-report", type=Path, help="Check full fixture travel and refrigerator aisle access"
    )
    parser.add_argument(
        "--robot-part",
        choices=[key for key, part in PARTS.items() if part.mode == "drawer"],
        default=DEFAULT_PART,
        help="Select a prep drawer for the scripted robot probe",
    )
    parser.add_argument(
        "--offset", type=float, nargs=2, help="Override the fixture-relative stance"
    )
    parser.add_argument("--controller", choices=("measured", "recovery"), default="measured")
    parser.add_argument(
        "--robot-torso-height", type=float, help="Set the PandaOmron torso height at reset"
    )
    parser.add_argument("--record", action="store_true", help="Save a GIF of the robot trial")
    parser.add_argument(
        "--preopened", action="store_true", help="Debug shelf retrieval from an already-open door"
    )
    parser.add_argument(
        "--retrieve-only", action="store_true", help="Stop after verified withdrawal"
    )
    parser.add_argument(
        "--handle-height-offset", type=float, help="Vertical offset on the fridge handle in meters"
    )
    parser.add_argument(
        "--guarded-grasp", action="store_true", help="Test a slower, contact-aware carton approach"
    )
    args = parser.parse_args()
    fridge_trial = args.fridge_report is not None or args.fridge_transfer_report is not None
    if fridge_trial and args.record:
        parser.error("Fridge probes are headless. --record applies to the drawer probe.")
    if (
        args.preopened or args.retrieve_only or args.guarded_grasp
    ) and args.fridge_transfer_report is None:
        parser.error("Fridge transfer options only apply to --fridge-transfer-report.")
    if args.handle_height_offset is not None and (
        not fridge_trial or not -0.16 <= args.handle_height_offset <= 0.16
    ):
        parser.error("Choose a fridge handle height offset between -0.16 and 0.16 m.")
    robot_trial = args.robot_report is not None or fridge_trial
    if args.robot_torso_height is not None and (
        not robot_trial or not 0 <= args.robot_torso_height <= 0.34
    ):
        parser.error("Choose a torso height from 0 to 0.34 m for a robot report.")
    offset = tuple(args.offset or ((0.0, -0.55) if fridge_trial else (-0.36, -0.20)))
    if args.preopened and args.offset is None:
        from .stocked_fridge_transfer import SHELF_STANCE

        offset = SHELF_STANCE
    manifest = json.loads(args.manifest.read_text())
    handle_height_offset = args.handle_height_offset
    if handle_height_offset is None:
        handle_height_offset = (
            -0.12 if args.fridge_transfer_report and "landing_shelf" in manifest else 0.0
        )
    protocol = sys.stdout
    with redirect_stdout(sys.stderr):
        scene = PrepDrawer(
            manifest,
            args.seed,
            show_robot=robot_trial,
            offset=offset,
            robot_part="fridge" if fridge_trial else args.robot_part,
            robot_torso_height=args.robot_torso_height,
            max_steps=2150 if args.fridge_transfer_report else 750,
        )
        try:
            if args.asset_report is not None:
                return audit_stocked_items(scene, args.asset_report)
            if args.access_report is not None:
                from .kitchen_access import audit_access

                return audit_access(scene, manifest, args.seed, args.access_report)
            if args.fridge_transfer_report is not None:
                from .stocked_fridge_transfer import run_transfer_probe

                return run_transfer_probe(
                    scene,
                    manifest,
                    args.seed,
                    args.fridge_transfer_report,
                    offset=offset,
                    preopened=args.preopened,
                    retrieve_only=args.retrieve_only,
                    handle_height_offset=handle_height_offset,
                    guarded_grasp=args.guarded_grasp,
                )
            if args.fridge_report is not None:
                from .stocked_fridge_probe import run_fridge_probe

                return run_fridge_probe(
                    scene,
                    manifest,
                    args.seed,
                    args.fridge_report,
                    offset=offset,
                    handle_height_offset=handle_height_offset,
                )
            if args.robot_report is not None:
                return robot_probe(
                    scene,
                    args.seed,
                    args.robot_report,
                    measured=args.controller == "measured",
                    record=args.record,
                )
            for line in sys.stdin:
                try:
                    request = json.loads(line)
                    if "part" in request:
                        scene.select(request["part"])
                    elif "object" in request:
                        scene.hands.select(request["object"], view=request.get("view"))
                    elif "fraction" in request:
                        scene.move(request["fraction"])
                    elif "point" in request:
                        scene.hands.point(request["point"])
                    elif "nudge" in request:
                        scene.hands.nudge(*request["nudge"])
                    elif request.get("action") == "pick":
                        scene.hands.pick()
                    elif request.get("action") in ("place", "drop"):
                        scene.hands.release(place=request["action"] == "place")
                    result = scene.frame()
                except ValueError as error:
                    result = {"error": str(error)}
                print(json.dumps(result, allow_nan=False), file=protocol, flush=True)
        finally:
            scene.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
