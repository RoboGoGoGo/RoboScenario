#!/usr/bin/env python3
"""Check unique source-vertex force binding without stepping native physics."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.garment_panel_grip import NativePanelHemGrip
from roboscenario.garment_ramped_grip import RampedGarmentHemGrip
from roboscenario.sewn_garment import ROOT, read_garment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    rows = []
    for folder,panels in ((ROOT/"runs/sewn-garment-hand-v5",1),
        (ROOT/"runs/sewn-garment-reference-thickness-v2",2)):
        model = mujoco.MjModel.from_xml_path(str(folder/"model.xml"))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model,data)
        mesh,_ = read_garment(folder/"source-asset" if panels == 2 else None)
        signature = mujoco.mjtState.mjSTATE_INTEGRATION

        def state():
            value = np.empty(mujoco.mj_stateSize(model,signature))
            mujoco.mj_getState(model,data,value,signature)
            return value

        before = state()
        caches = {key:getattr(data,key).copy() for key in ("xpos","xmat","flexvert_xpos","qacc","qacc_warmstart","efc_force")}
        grip = NativePanelHemGrip(model,data,mesh)
        np.testing.assert_array_equal(state(),before)
        assert len(set(grip.bodies)) == 7
        assert model.nflex == panels
        if panels == 1:
            legacy = mujoco.MjData(model)
            mujoco.mj_setState(model,legacy,before,signature)
            mujoco.mj_forward(model,legacy)
            original = RampedGarmentHemGrip(model,legacy,mesh)
            np.testing.assert_array_equal(grip.bodies,original.bodies)
            original.before_step()
            grip.before_step()
            np.testing.assert_array_equal(data.xfrc_applied,legacy.xfrc_applied)
            grip.release()
        for key,value in caches.items():
            np.testing.assert_array_equal(getattr(data,key),value)
        # Deliberately leave executing positional caches stale. The new bridge
        # must observe current qpos while preserving those executing caches.
        data.qpos[model.jnt_qposadr[model.body_jntadr[grip.bodies[0]]]] += .0002
        scratch = mujoco.MjData(model)
        scratch.qpos[:] = data.qpos
        mujoco.mj_kinematics(model,scratch)
        before = state()
        points = grip.data.flexvert_xpos
        np.testing.assert_array_equal(points,scratch.xpos[grip.source_body_ids])
        np.testing.assert_array_equal(state(),before)
        for key,value in caches.items():
            np.testing.assert_array_equal(getattr(data,key),value)
        rows.append(dict(native_panels=panels,source_vertices=len(points),unique_hem_bodies=7,
            readonly_current_qpos_binding=True,executing_integration_state_and_caches_unchanged=True,
            original_force_law_bit_exact_at_same_pose=panels == 1))
    helper = ROOT/"src/roboscenario/garment_panel_grip.py"
    shutil.copy2(helper,args.output/helper.name)
    shutil.copy2(__file__,args.output/Path(__file__).name)
    result = dict(passed=True,rows=rows,helper_sha256=hashlib.sha256(helper.read_bytes()).hexdigest(),
        no_time_steps=True,handling_qualified=False,current_room_promoted=False,
        recording=False,generated_episodes=0)
    (args.output/"qualification.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
