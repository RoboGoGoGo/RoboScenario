#!/usr/bin/env python3
"""Test a two-panel seam assembly at retained free fall; no episodes or promotion."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.garment_panel_shells import split_panel_shells
from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    assert mujoco.__version__=="4.1.0"
    original_xml = (ROOT/"runs/sewn-garment-hand-v5/model.xml").read_text()
    xml,assembly = split_panel_shells(original_xml)
    (args.output/"model.xml").write_text(xml+"\n")
    original = mujoco.MjModel.from_xml_string(original_xml)
    source = mujoco.MjData(original)
    checkpoint = ROOT/"runs/sewn-garment-hand-v5/state-5.300000.npz"
    with np.load(checkpoint,allow_pickle=False) as saved:
        mujoco.mj_setState(original,source,saved["state"],int(saved["signature"]))
    m = mujoco.MjModel.from_xml_string(xml)
    d,observer = mujoco.MjData(m),mujoco.MjData(m)
    assert m.nbody==original.nbody and m.nv==original.nv and m.nflex==2 and m.neq==2
    for field in ("body_mass","body_inertia","body_pos","body_quat","body_parentid","jnt_type","jnt_axis","jnt_bodyid"):
        np.testing.assert_array_equal(getattr(m,field),getattr(original,field))
    assert all(m.body(i).name==original.body(i).name for i in range(m.nbody))
    assert m.nplugin==0
    d.time = source.time
    for field in ("qpos","qvel","act","qacc_warmstart","ctrl","qfrc_applied","xfrc_applied","mocap_pos","mocap_quat","userdata"):
        getattr(d,field)[:] = getattr(source,field)
    assert source.eq_active.tolist()==[True]
    d.eq_active[:] = True
    assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
    mujoco.mj_forward(m,d)
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    state = np.empty(mujoco.mj_stateSize(m,signature))
    start,started = float(d.time),time.monotonic()
    rows,peak,failure = [],0.0,None
    try:
        for tick in range(round(.3/m.opt.timestep)):
            mujoco.mj_step(m,d)
            # Inspect current qpos in scratch; mj_step's positional caches can
            # still describe its preintegration phase. No executing mj_forward.
            mujoco.mj_getState(m,d,state,signature)
            mujoco.mj_setState(m,observer,state,signature)
            mujoco.mj_kinematics(m,observer)
            mujoco.mj_comPos(m,observer)
            mujoco.mj_flex(m,observer)
            ratio = observer.flexedge_length/m.flexedge_length0
            maximum = float(np.abs(ratio-1).max())
            peak = max(peak,maximum)
            invalid = maximum>=.05 or observer.flexvert_xpos[:,2].min()<=-.004 or d.warning.number.any() or not np.isfinite(d.qpos).all() or not np.isfinite(d.qvel).all()
            if invalid or (tick+1)%40==0:
                row = dict(time_s=float(d.time),elapsed_native_s=float(d.time-start),
                    maximum_current_qpos_edge_strain=maximum,peak_native_step_edge_strain=peak,
                    minimum_edge_ratio=float(ratio.min()),maximum_edge_ratio=float(ratio.max()),
                    lowest_point_m=float(observer.flexvert_xpos[:,2].min()),
                    maximum_node_speed_m_s=float(np.linalg.norm(d.qvel.reshape(-1,3),axis=1).max()),
                    native_warnings=d.warning.number.tolist(),elapsed_wall_s=time.monotonic()-started)
                rows.append(row)
                print(json.dumps(row),flush=True)
                (args.output/"progress.json").write_text(json.dumps(dict(rows=rows),indent=2)+"\n")
            if invalid:
                failure="Unchanged strain, floor-clearance or finite-state limit failed"
                break
    finally:
        mujoco.mj_getState(m,d,state,signature)
        np.savez(args.output/"last-native-state.npz",state=state,signature=int(signature),qpos=d.qpos,qvel=d.qvel)
        helper=ROOT/"src/roboscenario/garment_panel_shells.py"
        shutil.copy2(helper,args.output/helper.name)
        shutil.copy2(__file__,args.output/Path(__file__).name)
        result=dict(diagnostic_completed=failure is None,impact_within_unchanged_limits=failure is None,
            failure=failure,assembly=assembly,rows=rows,peak_native_step_edge_strain=peak,
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),helper_sha256=hashlib.sha256(helper.read_bytes()).hexdigest(),
            source_checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
            initial_physical_state_transfer_declared=True,original_trajectory_replay_qualified=False,
            existing_body_mass_inertia_and_joints_bit_exact=True,current_qpos_geometry_checked_every_step=True,
            handling_qualified=False,current_room_promoted=False,recording=False,generated_episodes=0)
        (args.output/"diagnostic.json").write_text(json.dumps(result,indent=2)+"\n")
    if failure:
        raise AssertionError(failure)


if __name__=="__main__":
    main()
