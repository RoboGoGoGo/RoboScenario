"""Staged detailed manual room using unchanged native appliance and asset controls."""

import argparse
import contextlib
import hashlib
import json
import sys
from pathlib import Path

from .laundry_latched_interactive import InteractiveLatchedLaundryRoom
from .laundry_model import SEEDS
from .laundry_pbr_view import ARTIFACT
from .native_pose import NativePoseObserver
from .native_projection import NativeProjectionObserver


class PBRManualLaundry(InteractiveLatchedLaundryRoom):
    def __init__(self,seed=3101,*,current=False):
        if current:
            from .laundry_pbr_release import verify as verify_pbr

            verify_pbr()
        from .laundry_latched_release import verify

        release = verify()
        super().__init__(seed)
        if self.native_model_sha256!=release["native_model_sha256"]:
            raise ValueError("The manual room differs from its qualified native release")
        manifest = json.loads((ARTIFACT / "manifest.json").read_text())
        for name,expected in manifest["files_sha256"].items():
            target = (ARTIFACT / name).resolve()
            if not target.is_relative_to(ARTIFACT.resolve()) or hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
                raise ValueError("The manual detailed visual resource changed")
        validation = json.loads((ARTIFACT / "khronos-validation.json").read_text())
        if validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]:
            raise ValueError("Use the independently qualified detailed visual artifact")
        document = json.loads((ARTIFACT / "scene.gltf").read_text())
        # The composed rover appends its geometry. Prove the entire manual
        # room still has the same native identifiers before hiding that robot.
        bodies = {key:value for key,value in manifest["body_nodes"].items() if int(key)<self.model.nbody}
        for identity,node in bodies.items():
            if document["nodes"][node]["name"]!=(self.model.body(int(identity)).name or "body:"+identity):
                raise ValueError("The manual room body bindings changed")
        for row in manifest["surface_records"]:
            identity = row["native_geom_id"]
            if identity<self.model.ngeom and document["nodes"][row["node"]]["name"]!=(self.model.geom(identity).name or "geom:"+str(identity)):
                raise ValueError("The manual room geometry bindings changed")
        self.pbr_pose = NativePoseObserver(self.model,manifest | dict(body_nodes=bodies))
        option = self.mj.MjvOption()
        option.geomgroup[3] = 0
        from .laundry import HEIGHT, WIDTH

        self.pbr_projection = NativeProjectionObserver(self.model,option,aspect=WIDTH/HEIGHT)
        self.pbr_identity = dict(
            artifact_manifest_sha256=hashlib.sha256((ARTIFACT / "manifest.json").read_bytes()).hexdigest(),
            native_model_sha256=self.native_model_sha256,manual_visible_geometry_limit=self.model.ngeom,
            implementation_sha256={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in ("laundry_pbr_manual.py","native_pose.py","native_projection.py")},
            current=current,
        )

    def image(self,view):
        # Render current qpos in scratch data, retaining the executing solver
        # caches. mj_step may leave those caches in its pre-integration phase.
        self.pbr_latest_pose = self.pbr_pose.snapshot(self.data)
        executing = self.data
        self.data = self.pbr_pose.observer
        try:
            return super().image(view)
        finally:
            self.data = executing

    def frame(self):
        result = super().frame()
        assert self.pbr_latest_pose["time_s"]==float(self.data.time)
        result.update(
            pbr_pose=self.pbr_latest_pose,pbr_identity=self.pbr_identity,pbr_primary_key="main",
            pbr_projections=dict(main=self.pbr_projection.snapshot(self.pbr_pose.observer,self.orbit or self.view)),
        )
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,choices=SEEDS,default=3101)
    parser.add_argument("--layout",choices=("rover",),default="rover")
    parser.add_argument("--current",action="store_true")
    args = parser.parse_args()
    from .laundry_latched_release import implementation_hashes

    room = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            room = PBRManualLaundry(args.seed,current=args.current)
        for line in sys.stdin:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    result = room.command(json.loads(line))
                result.update(implementation_sha256=implementation_hashes(),current_latch_release=True,candidate=not args.current,generated_episodes=0,recording=False)
            except (ValueError,TypeError,KeyError) as error:
                result = dict(error=str(error))
            print(json.dumps(result,allow_nan=False),flush=True)
    except Exception as error:
        print(json.dumps(dict(unavailable=str(error))),flush=True)
    finally:
        if room is not None:
            room.close()


if __name__ == "__main__":
    main()
