"""Private request-stepped bedroom rover with physical front/wrist cameras.

Not selected by the public room routes. No robot grasp helper, recording,
object forces or background motion between requests.
"""

import argparse
import base64
import contextlib
import hashlib
import io
import json
import sys
import time

import numpy as np

from .bedroom_current_materials import resolve_room
from .material_rover_control import CartesianMaterialRover


class MaterialRoverView:
    def __init__(self, seed=5101, *, current=False):
        import mujoco

        from .domestic_model import ROOMS
        from .room_clock import start_clock

        if type(seed) is not int or seed not in ROOMS["bedroom"]["seeds"]:
            raise ValueError("Choose a listed bedroom seed")

        self.seed, self.current = seed, current
        self.scene = resolve_room()
        from .material_rover_release import implementation_hashes, verify

        release = verify(self.scene.lock()["scene_sha256"]) if current else None
        self.source_hashes = implementation_hashes()
        self.rover = CartesianMaterialRover(self.scene)
        self.mj = mujoco
        self.primary_camera, self.scene_camera = "front", "overview"
        self.orbit = None
        self.model, self.data = self.rover.model, self.rover.data
        self.identity = hashlib.sha256(self.rover.xml.encode()).hexdigest()
        if release and self.identity != release["native_model_sha256"]:
            raise ValueError("The composed rover model differs from its qualification")
        self.options = mujoco.MjvOption()
        self.options.geomgroup[3] = 0
        self.options.sitegroup[:] = 0
        self.renderer = None
        self.message = "Drive the rover or move its arm. Use the wrist camera to check the gripper."
        self.invalid = False
        start_clock(self.model, self.data)
        for _ in range(9):
            self.rover.command()

    def frame(self):
        from PIL import Image

        started = time.monotonic()
        self.mj.mj_forward(self.model, self.data)
        if self.renderer is None:
            self.renderer = self.mj.Renderer(self.model, width=768, height=512)
        cameras = {}
        primary = (
            ("front", "Rover front camera", "rover_front")
            if self.primary_camera == "front"
            else ("scene", "Scene camera", self.orbit or self.scene_camera)
        )
        for key, label, camera in (
            primary,
            ("wrist", "Wrist camera", "robot0_eye_in_hand"),
        ):
            self.renderer.update_scene(self.data, camera=camera, scene_option=self.options)
            stream = io.BytesIO()
            Image.fromarray(self.renderer.render()).save(stream, format="JPEG", quality=90)
            cameras[key] = dict(name=label, image=base64.b64encode(stream.getvalue()).decode())
        return dict(
            schema="roboscenario-household-robot-live-v1",
            candidate=not self.current,
            current=self.current,
            recording=False,
            generated_episodes=0,
            seed=self.seed,
            time_s=float(self.data.time),
            camera_time_s=float(self.data.time),
            camera_age_s=0,
            camera_render_wall_s=time.monotonic() - started,
            camera_resolution_px=[768, 512],
            scene_identity=dict(
                sha256=self.scene.lock()["scene_sha256"], profile=self.scene.profile
            ),
            native_model_sha256=self.identity,
            implementation_sha256=self.source_hashes,
            native_backend="mujoco-4.1.0",
            physics_valid=not self.invalid,
            gripper_closed=self.rover.finger_opening < 0.02,
            grasp=None,
            grasp_toys=[],
            message=self.message,
            material_scope="Detailed CAD furniture, native wardrobe linen and phone rod. Other fabrics are rigid. Robot material grasping and full-room navigation remain unqualified.",
            robot_state=dict(
                base_position_m=self.data.xpos[self.rover.base].tolist(),
                tool_position_m=self.data.site_xpos[self.rover.site].tolist(),
                gripper_positions=[
                    float(
                        self.data.qpos[
                            self.model.joint("gripper0_right_finger_joint" + suffix).qposadr[0]
                        ]
                    )
                    for suffix in ("1", "2")
                ],
            ),
            last_arm_plan=self.rover.last_plan,
            last_drive_plan=self.rover.last_drive,
            cameras=cameras,
            primary_camera=self.primary_camera,
            request_stepped=True,
        )

    def command(self, value):
        if value == {"action": "frame"}:
            pass
        elif value == {"action": "reset"}:
            seed, current = self.seed, self.current
            self.close()
            self.__init__(seed, current=current)
        elif set(value) == {"primary_camera"} and value["primary_camera"] in ("front", "scene"):
            self.primary_camera = value["primary_camera"]
        elif set(value) == {"view"} and value["view"] in ("overview", "wardrobe", "desk", "bed"):
            if self.mj.mj_name2id(self.model, self.mj.mjtObj.mjOBJ_CAMERA, value["view"]) < 0:
                raise ValueError("Choose a camera present in this native room")
            self.scene_camera, self.primary_camera = value["view"], "scene"
            self.orbit = None
        elif set(value) == {"camera"} and value["camera"] in (
            "left",
            "right",
            "up",
            "down",
            "near",
            "far",
        ):
            from .domestic_model import ROOMS
            from .room_detail import keep_camera_below_ceiling, native_camera_orbit

            if self.primary_camera != "scene":
                raise ValueError("Select Scene before moving the external camera")
            if self.orbit is None:
                self.orbit = self.mj.MjvCamera()
                point = (
                    self.scene.provenance.get("layout_definition", {})
                    .get("cameras", {})
                    .get(self.scene_camera, {})
                    .get("target_m", ROOMS["bedroom"]["views"][self.scene_camera][1])
                )
                self.orbit.lookat[:] = point
                self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = native_camera_orbit(
                    self.model, self.data, self.scene_camera, point
                )
            direction = value["camera"]
            if direction in ("left", "right"):
                self.orbit.azimuth += -12 if direction == "left" else 12
            elif direction in ("up", "down"):
                self.orbit.elevation = float(
                    np.clip(self.orbit.elevation + (-8 if direction == "up" else 8), -85, -5)
                )
            else:
                self.orbit.distance = float(
                    np.clip(self.orbit.distance * (0.9 if direction == "near" else 1.1), 0.4, 12)
                )
            keep_camera_below_ceiling(self.orbit)
        elif set(value) == {"drive", "arm", "gripper"}:
            if self.invalid:
                raise ValueError("Reset after a native physics error")
            if (
                not all(
                    isinstance(value[key], list)
                    and len(value[key]) == count
                    and all(
                        type(v) in (int, float) and np.isfinite(v) and abs(v) <= 1
                        for v in value[key]
                    )
                    for key, count in (("drive", 3), ("arm", 6))
                )
                or type(value["gripper"]) not in (int, float)
                or value["gripper"] not in (-1, 1)
            ):
                raise ValueError("Choose finite bounded Cartesian controls")
            started = time.monotonic()
            try:
                plan = self.rover.command(
                    drive=(np.asarray(value["drive"]) * 0.15).tolist(),
                    arm=value["arm"],
                    gripper=value["gripper"],
                )
            except RuntimeError:
                self.invalid = True
                raise
            self.message = (
                "Arm target blocked or beyond reach."
                if any(value["arm"]) and plan and not plan["accepted"]
                else "Native actuator control. No recording."
            )
            frame = self.frame()
            frame["command_wall_s"] = time.monotonic() - started
            return frame
        else:
            raise ValueError("Choose a listed native rover control")
        return self.frame()

    def close(self):
        if self.renderer is not None:
            self.renderer.close()
            self.renderer = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=5101)
    parser.add_argument("--current", action="store_true")
    args = parser.parse_args()
    view = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            view = MaterialRoverView(args.seed, current=args.current)
        for line in sys.stdin:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    result = view.command(json.loads(line))
            except (ValueError, TypeError, KeyError) as error:
                result = dict(error=str(error))
            print(json.dumps(result, allow_nan=False), flush=True)
    except Exception as error:
        print(json.dumps(dict(unavailable=str(error))), flush=True)
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
