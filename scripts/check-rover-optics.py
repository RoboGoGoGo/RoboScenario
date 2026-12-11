#!/usr/bin/env python3
"""Exact-state optical migration, native ray clearance and physical trajectory parity."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.laundry_rover_view import LaundryRoverView
from roboscenario.rover_optics import (
    install_view_optics,
    model_identity,
    recompile_optics,
    wrist_clearance,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--room",choices=("laundry","bedroom"),default="laundry")
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    source = Path(__file__).resolve().parents[1]/"src/roboscenario/rover_optics.py"
    shutil.copy2(source,args.output/"rover_optics-source.py")
    shutil.copy2(__file__,args.output/"check-source.py")
    if args.room == "laundry":
        view = LaundryRoverView(current=True)
    else:
        from roboscenario.material_rover_view import MaterialRoverView

        view = MaterialRoverView(current=True)
    try:
        model,data,xml = recompile_optics(view.model,view.data,view.rover.xml)
        (args.output/"model.xml").write_text(xml+"\n")
        current = wrist_clearance(view.model,view.data)
        corrected = wrist_clearance(model,data)
        assert not current["clear"] and corrected["clear"]
        assert corrected["finger_workspace_visible"], corrected["finger_workspace_rays"]
        # The new optics leave all native integration fields bit exact for
        # an independently stepped physical trajectory, including the towel.
        original = mujoco.MjData(view.model)
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        state = np.empty(mujoco.mj_stateSize(view.model,signature))
        mujoco.mj_getState(view.model,view.data,state,signature)
        mujoco.mj_setState(view.model,original,state,signature)
        mujoco.mj_forward(view.model,original)
        for _ in range(250):
            mujoco.mj_step(view.model,original)
            mujoco.mj_step(model,data)
        for field in ("qpos","qvel","flexvert_xpos","qacc_warmstart"):
            np.testing.assert_array_equal(getattr(original,field),getattr(data,field))
        assert not data.warning.number.any()
        assert wrist_clearance(model,data)["clear"]
        assert wrist_clearance(model,data)["finger_workspace_visible"]
        parent_identity = view.identity
        assert install_view_optics(view)["clear"]
        assert view.model is view.rover.model and view.data is view.rover.data
        assert view.identity == model_identity(xml)
        view.rover.command(arm=(0,0,1,0,0,0))
        assert view.rover.last_plan["accepted"]
        observer = mujoco.MjData(view.model)
        state = np.empty(mujoco.mj_stateSize(view.model,signature))
        mujoco.mj_getState(view.model,view.data,state,signature)
        mujoco.mj_setState(view.model,observer,state,signature)
        mujoco.mj_forward(view.model,observer)
        assert wrist_clearance(view.model,observer)["clear"]
        assert wrist_clearance(view.model,observer)["finger_workspace_visible"]
        assert source.read_bytes() == (args.output/"rover_optics-source.py").read_bytes()
        result = dict(
            passed=True,source_sha256={"rover_optics.py":hashlib.sha256(source.read_bytes()).hexdigest()},
            scene_sha256=view.scene.lock()["scene_sha256"],
            room=args.room,parent_native_model_sha256=parent_identity,native_model_sha256=model_identity(xml),
            current=current,corrected=corrected,
            complete_integration_state_preserved=True,physical_fields_bit_exact=True,
            matched_native_trajectory_steps=250,matched_trajectory_bit_exact=True,
            installed_view_fields_consistent=True,native_cartesian_command_accepted=True,
            scope="Private authored wrist mount and clipping correction; native full-visual-mesh rays check the central 20% of the image and visibility of 27 points in a 4x4x10cm workspace beyond the fingertips. No measured hardware calibration or robot grasp qualification.",
            current_room_promoted=False,recording=False,generated_episodes=0,
        )
        (args.output/"qualification.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(dict(passed=True,native_model_sha256=result["native_model_sha256"],ray_clearance=corrected["clear"],near_clip_m=corrected["native_near_clip_m"])),flush=True)
    finally:
        view.close()


if __name__ == "__main__":
    main()
