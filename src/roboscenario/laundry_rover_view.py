"""Native current-laundry rover and wrist cameras, isolated from the solver."""

import argparse
import contextlib
import hashlib
import json
import sys

import numpy as np

from .laundry_latched_scene import resolve_latched_room
from .laundry_model import SEEDS, VIEWS
from .laundry_rover_control import LaundryRover
from .laundry_rover_release import implementation_hashes, verify
from .material_rover_view import MaterialRoverView


class LaundryRoverView(MaterialRoverView):
    def __init__(self, seed=3101, *, current=False):
        import mujoco

        from .room_clock import start_clock

        if type(seed) is not int or seed not in SEEDS:
            raise ValueError("Choose a listed laundry seed")
        self.seed, self.current = seed, current
        self.scene = resolve_latched_room()
        release = verify(self.scene.lock()["scene_sha256"]) if current else None
        self.source_hashes = implementation_hashes()
        self.rover = LaundryRover(self.scene)
        self.mj = mujoco
        self.primary_camera, self.scene_camera = "front", "overview"
        self.orbit = None
        self.model, self.data = self.rover.model, self.rover.data
        self.render_data = mujoco.MjData(self.model)
        self.identity = hashlib.sha256(self.rover.xml.encode()).hexdigest()
        if release and self.identity != release["native_model_sha256"]:
            raise ValueError("The laundry rover model differs from its qualification")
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
        actual = self.data
        signature = self.mj.mjtState.mjSTATE_INTEGRATION
        state = np.empty(self.mj.mj_stateSize(self.model, signature))
        self.mj.mj_getState(self.model, actual, state, signature)
        caches = {
            field: getattr(actual, field).copy()
            for field in ("qacc", "qacc_warmstart", "efc_force", "qfrc_constraint")
        }
        self.mj.mj_setState(self.model, self.render_data, state, signature)
        self.data = self.render_data
        try:
            frame = super().frame()
        finally:
            self.data = actual
        after = np.empty_like(state)
        self.mj.mj_getState(self.model, actual, after, signature)
        np.testing.assert_array_equal(after, state)
        for field, before in caches.items():
            np.testing.assert_array_equal(getattr(actual, field), before)
        frame.update(
            material_scope="Current CAD laundry and native towel. Rover and wrist cameras are physical mounts; Scene is external. Robot textile grasping, cloth tumbling, water, full navigation and wheel dynamics remain unqualified.",
            camera_solver_caches_unchanged=True,
        )
        return frame

    def command(self, value):
        if value == {"action": "reset"}:
            seed, current = self.seed, self.current
            self.close()
            self.__init__(seed, current=current)
            return self.frame()
        if set(value) == {"view"}:
            if not isinstance(value["view"], str) or value["view"] not in VIEWS:
                raise ValueError("Choose a listed laundry camera")
            self.scene_camera, self.primary_camera = value["view"], "scene"
            self.orbit = None
            return self.frame()
        if set(value) == {"camera"} and self.primary_camera == "scene" and self.orbit is None:
            from .room_detail import native_camera_orbit

            # A fixed native camera stores pose, not a focus point. Choose
            # a point on its actual optical axis so switching to orbit keeps
            # the same view instead of jumping to another room's targets.
            camera = self.model.camera(self.scene_camera).id
            point = (
                self.data.cam_xpos[camera]
                - 2 * self.data.cam_xmat[camera].reshape(3, 3)[:, 2]
            )
            self.orbit = self.mj.MjvCamera()
            self.orbit.lookat[:] = point
            self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = native_camera_orbit(
                self.model, self.data, self.scene_camera, point
            )
        return super().command(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=3101)
    parser.add_argument("--layout", choices=("rover",), default="rover")
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    view = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            view = LaundryRoverView(args.seed, current=not args.candidate)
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
