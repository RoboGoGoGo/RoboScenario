"""Staged detailed observations through the existing native bedroom controls."""

import argparse
import contextlib
import hashlib
import json
import sys
from pathlib import Path

from .material_rover_view import MaterialRoverView
from .native_pose import NativePoseObserver
from .native_projection import NativeProjectionObserver

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT/"runs/native-pbr-bedroom-architecture-tangent-v1/scene"
POSE_QUALIFICATION = ROOT/"runs/native-pbr-bedroom-architecture-pose-v1/qualification.json"


class PBRBedroomView(MaterialRoverView):
    def __init__(self, seed=5101, *, current=False):
        if current:
            from .bedroom_pbr_release import verify

            verify()
        manifest_path = ARTIFACT/"manifest.json"
        manifest = json.loads(manifest_path.read_text())
        qualification = json.loads((ARTIFACT.parent/"qualification.json").read_text())
        pose = json.loads(POSE_QUALIFICATION.read_text())
        validation = json.loads((ARTIFACT/"khronos-validation.json").read_text())
        for name, expected in manifest["files_sha256"].items():
            target = (ARTIFACT/name).resolve()
            if not target.is_relative_to(ARTIFACT.resolve()) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise ValueError("Detailed bedroom resource changed")
        source_hashes = {name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                         for name in ("bedroom_pbr_view.py", "native_pose.py", "native_projection.py")}
        artifact_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        if (qualification.get("passed") is not True or pose.get("passed") is not True
            or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]
            or pose["source_sha256"] != source_hashes["native_pose.py"]
            or pose["artifact_manifest_sha256"] != artifact_hash):
            raise ValueError("Use the qualified detailed bedroom artifact and native observer")
        super().__init__(seed, current=True)
        if self.identity != qualification["native_model_sha256"] or self.identity != pose["native_model_sha256"]:
            self.close()
            raise ValueError("Detailed bedroom geometry and native model differ")
        self.current = current
        self.pbr_pose = NativePoseObserver(self.model, manifest)
        self.pbr_projection = NativeProjectionObserver(self.model, self.options)
        self.pbr_identity = dict(artifact_manifest_sha256=artifact_hash,
            native_model_sha256=self.identity, geometry_native_model_sha256=self.identity,
            implementation_sha256=source_hashes, current=current)

    def frame(self):
        result = super().frame()
        result["pbr_pose"] = self.pbr_pose.snapshot(self.data)
        primary = "rover_front" if self.primary_camera == "front" else self.orbit or self.scene_camera
        key = "front" if self.primary_camera == "front" else "scene"
        result["pbr_projections"] = {
            key:self.pbr_projection.snapshot(self.pbr_pose.observer, primary),
            "wrist":self.pbr_projection.snapshot(self.pbr_pose.observer, "robot0_eye_in_hand")}
        result["pbr_identity"] = self.pbr_identity
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=5101)
    parser.add_argument("--current", action="store_true")
    args = parser.parse_args()
    view = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            view = PBRBedroomView(args.seed,current=args.current)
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
