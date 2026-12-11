"""Staged full-detail renderer observations through the current laundry worker."""

import argparse
import contextlib
import hashlib
import json
import sys
from pathlib import Path

from .native_pose import NativePoseObserver
from .native_projection import NativeProjectionObserver
from .rover_optical_view import OpticalLaundryView

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "runs/native-pbr-laundry-finishes-v2/scene"


class PBRLaundryView(OpticalLaundryView):
    def __init__(self,seed=3101,*,current=False,artifact=None):
        if current:
            from .laundry_pbr_release import verify

            verify()
        self.artifact = Path(artifact or ARTIFACT).resolve()
        manifest_path = self.artifact / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        qualification = json.loads((self.artifact.parent / "qualification.json").read_text())
        for name,expected in manifest["files_sha256"].items():
            target = (self.artifact / name).resolve()
            if not target.is_relative_to(self.artifact) or hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
                raise ValueError("The staged PBR asset resource changed")
        validation = json.loads((self.artifact / "khronos-validation.json").read_text())
        if qualification.get("passed") is not True or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]:
            raise ValueError("Use the independently checked native visual artifact")
        super().__init__(seed,current=True)
        if qualification["native_model_sha256"]!=self.optical_parent_identity:
            self.close()
            raise ValueError("The visual artifact and optical parent have different native geometry")
        self.current = current
        self.pbr_pose = NativePoseObserver(self.model,manifest)
        self.pbr_projection = NativeProjectionObserver(self.model,self.options)
        self.pbr_identity = dict(
            artifact_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            geometry_native_model_sha256=qualification["native_model_sha256"],
            native_model_sha256=self.identity,
            implementation_sha256={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in ("laundry_pbr_view.py","native_pose.py","native_projection.py")},
            current=current,
        )

    def frame(self):
        result = super().frame()
        pose = self.pbr_pose.snapshot(self.data)
        primary = "rover_front" if self.primary_camera=="front" else self.orbit or self.scene_camera
        key = "front" if self.primary_camera=="front" else "scene"
        result["pbr_pose"] = pose
        result["pbr_projections"] = {
            key:self.pbr_projection.snapshot(self.pbr_pose.observer,primary),
            "wrist":self.pbr_projection.snapshot(self.pbr_pose.observer,"robot0_eye_in_hand"),
        }
        result["pbr_identity"] = self.pbr_identity
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=3101)
    parser.add_argument("--current",action="store_true")
    args = parser.parse_args()
    view = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            view = PBRLaundryView(args.seed,current=args.current)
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
