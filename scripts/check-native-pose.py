#!/usr/bin/env python3
"""Native renderer observations versus an independently forwarded scratch state."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.native_pose import NativePoseObserver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room",choices=("laundry","bedroom"),required=True)
    parser.add_argument("--artifact",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    manifest = json.loads((args.artifact / "manifest.json").read_text())
    if args.room == "bedroom":
        from roboscenario.material_rover_view import MaterialRoverView

        factory = MaterialRoverView
    else:
        from roboscenario.rover_optical_view import OpticalLaundryView

        factory = OpticalLaundryView
    view = None
    try:
        view = factory(current=True)
        observer = NativePoseObserver(view.model,manifest)
        reference = mujoco.MjData(view.model)
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        rows = []
        for sample in range(4):
            state = np.empty(mujoco.mj_stateSize(view.model,signature))
            mujoco.mj_getState(view.model,view.data,state,signature)
            started = time.monotonic()
            actual = observer.snapshot(view.data)
            elapsed = time.monotonic()-started
            assert actual == observer.snapshot(view.data)
            # mj_step leaves some positional caches at the pre-integration
            # phase. Compare against freshly forwarded current qpos instead.
            mujoco.mj_setState(view.model,reference,state,signature)
            mujoco.mj_forward(view.model,reference)
            np.testing.assert_array_equal(actual["body_positions_m"],reference.xpos[observer.bodies])
            np.testing.assert_array_equal(actual["body_quaternions_wxyz"],reference.xquat[observer.bodies])
            for f,dim in enumerate(actual["flex_dimensions"]):
                first,count = int(view.model.flex_vertadr[f]),int(view.model.flex_vertnum[f])
                np.testing.assert_array_equal(actual["flex_positions_m"][f],reference.flexvert_xpos[first:first+count])
                if dim == 1:
                    assert actual["flex_normals"][f] is None
            for camera in actual["cameras"]:
                identity = view.model.camera(camera["name"]).id
                np.testing.assert_array_equal(camera["position_m"],reference.cam_xpos[identity])
                np.testing.assert_array_equal(camera["rotation_matrix"],reference.cam_xmat[identity].reshape(3,3))
            after = np.empty_like(state)
            mujoco.mj_getState(view.model,view.data,after,signature)
            np.testing.assert_array_equal(after,state)
            rows.append(dict(time_s=actual["time_s"],observer_wall_s=elapsed,dimensions=actual["flex_dimensions"],bodies=len(actual["body_ids"]),cameras=len(actual["cameras"])))
            if sample<3:
                view.rover.command(arm=(0,0,1,0,0,0))
        assert view.rover.last_plan["accepted"]
        source = Path(__file__).resolve().parents[1] / "src/roboscenario/native_pose.py"
        shutil.copy2(source,args.output / "native_pose-source.py")
        shutil.copy2(__file__,args.output / "check-source.py")
        result = dict(
            passed=True,room=args.room,native_model_sha256=view.identity,scene_sha256=view.scene.lock()["scene_sha256"],
            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            artifact_manifest_sha256=hashlib.sha256((args.artifact / "manifest.json").read_bytes()).hexdigest(),
            repeated_snapshots_identical=True,independent_current_qpos_forward_parity=True,
            complete_integration_state_and_solver_caches_unchanged=True,
            native_rod_and_shell_positions_preserved=True,native_cartesian_command_accepted=True,
            rows=rows,current_room_promoted=False,recording=False,generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result,indent=2) + "\n")
        print(json.dumps(result),flush=True)
    except Exception as error:
        (args.output / "failure.json").write_text(json.dumps(dict(passed=False,error=repr(error)),indent=2) + "\n")
        raise
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
