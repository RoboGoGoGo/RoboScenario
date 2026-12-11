"""Current laundry rover with ray-checked optics and true close-range visibility."""

import argparse
import contextlib
import json
import sys

from . import laundry_rover_release, rover_optics_release
from .laundry_rover_view import LaundryRoverView
from .rover_optics import install_view_optics


class OpticalLaundryView(LaundryRoverView):
    def __init__(self,seed=3101,*,current=False):
        parent = laundry_rover_release.verify()
        super().__init__(seed,current=False)
        if self.identity != parent["native_model_sha256"]:
            raise ValueError("The optical parent differs from its physical qualification")
        self.clearance = install_view_optics(self)
        if not self.clearance["clear"] or not self.clearance["finger_workspace_visible"]:
            raise ValueError("The wrist optical workspace is physically obstructed")
        self.source_hashes = rover_optics_release.implementation_hashes()
        if current:
            release = rover_optics_release.verify(self.scene.lock()["scene_sha256"])
            if self.identity != release["native_model_sha256"]:
                raise ValueError("The optical model differs from its qualification")
        self.current = current

    def frame(self):
        result = super().frame()
        result.update(
            optics_revision="wrist-clearance-v1",
            native_near_clip_m=self.clearance["native_near_clip_m"],
            native_far_clip_m=self.clearance["native_far_clip_m"],
            initial_wrist_visual_ray_clearance=True,
            initial_finger_workspace_visible=True,
        )
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=3101)
    parser.add_argument("--candidate",action="store_true")
    args = parser.parse_args()
    view = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            view = OpticalLaundryView(args.seed,current=not args.candidate)
        for line in sys.stdin:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    result = view.command(json.loads(line))
            except (ValueError,TypeError,KeyError) as error:
                result = dict(error=str(error))
            print(json.dumps(result,allow_nan=False),flush=True)
    except Exception as error:
        print(json.dumps(dict(unavailable=str(error))),flush=True)
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
