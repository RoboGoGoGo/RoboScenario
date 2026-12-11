#!/usr/bin/env python3
"""Fresh two-panel thin-shell impact using native continuum stretch and bend."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--substep",type=float,choices=(.00025,.0005,.001),default=.0005)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    source = ROOT/"runs/sewn-garment-reference-thickness-v2"
    original = mujoco.MjModel.from_xml_path(str(source/"model.xml"))
    root = ET.parse(source/"model.xml").getroot()
    root.remove(root.find("equality"))
    root.find("option").set("timestep",str(args.substep))
    for flex in root.findall("./deformable/flex"):
        assert flex.find("elasticity").get("elastic2d") == "bend"
        flex.find("elasticity").set("elastic2d","both")
    xml = ET.tostring(root,encoding="unicode")
    (args.output/"model.xml").write_text(xml+"\n")
    model = mujoco.MjModel.from_xml_string(xml)
    assert model.neq == 0 and model.nflex == 2 and model.nv == original.nv
    for name in ("body_mass","body_inertia","body_pos","body_quat","jnt_type","jnt_axis",
        "flex_elem","flex_edge","flex_vert","flex_texcoord","flex_radius"):
        np.testing.assert_array_equal(getattr(model,name),getattr(original,name))
    coupon = ROOT/"runs/native-membrane-tension-v1/qualification.json"
    constitutive = json.loads(coupon.read_text())
    assert constitutive["passed"] and constitutive["material_constants"] == dict(
        young_pa=2e6,poisson=.3,thickness_m=.0006,rayleigh_damping_s=.03)
    data,observer = mujoco.MjData(model),mujoco.MjData(model)
    mujoco.mj_forward(model,data)
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    state = np.empty(mujoco.mj_stateSize(model,signature))
    rows,peak,started,failure = [],0.0,time.monotonic(),None
    try:
        for tick in range(round(.8/model.opt.timestep)):
            mujoco.mj_step(model,data)
            mujoco.mj_getState(model,data,state,signature)
            mujoco.mj_setState(model,observer,state,signature)
            mujoco.mj_kinematics(model,observer)
            mujoco.mj_comPos(model,observer)
            mujoco.mj_flex(model,observer)
            ratio = observer.flexedge_length/model.flexedge_length0
            strain = float(np.abs(ratio-1).max())
            peak = max(peak,strain)
            invalid = (strain >= .05 or observer.flexvert_xpos[:,2].min() <= -.004
                or data.warning.number.any() or not np.isfinite(data.qpos).all()
                or not np.isfinite(data.qvel).all())
            if invalid or (tick+1)%100 == 0:
                row = dict(time_s=float(data.time),maximum_current_qpos_edge_strain=strain,
                    minimum_edge_length_ratio=float(ratio.min()),maximum_edge_length_ratio=float(ratio.max()),
                    lowest_point_m=float(observer.flexvert_xpos[:,2].min()),highest_point_m=float(observer.flexvert_xpos[:,2].max()),
                    native_warning_counts=data.warning.number.tolist(),arena_high_water_bytes=int(data.maxuse_arena),
                    elapsed_wall_s=time.monotonic()-started)
                rows.append(row)
                (args.output/"progress.json").write_text(json.dumps(dict(rows=rows),indent=2)+"\n")
                print(json.dumps(row),flush=True)
            if invalid:
                failure = "Unchanged current-qpos strain, floor-clearance or finite-state limit failed"
                break
    finally:
        mujoco.mj_getState(model,data,state,signature)
        np.savez(args.output/"last-native-state.npz",state=state,signature=int(signature))
        shutil.copy2(__file__,args.output/Path(__file__).name)
        result = dict(diagnostic_completed=failure is None,impact_within_unchanged_limits=failure is None,
            failure=failure,rows=rows,peak_current_qpos_edge_strain=peak,
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
            source_model_sha256=hashlib.sha256((source/"model.xml").read_bytes()).hexdigest(),
            constitutive_coupon_sha256=hashlib.sha256(coupon.read_bytes()).hexdigest(),
            source_vertices_and_triangles_retained=True,body_masses_and_joint_fields_bit_exact=True,
            artificial_edge_equalities_replaced_by_continuum_stretch=True,reference_geometry_changed=False,
            material_constants=constitutive["material_constants"],physical_material_calibrated=False,
            native_timestep_s=float(model.opt.timestep),fresh_native_initial_state=True,
            original_trajectory_replay_qualified=False,handling_qualified=False,
            current_room_promoted=False,recording=False,generated_episodes=0)
        (args.output/"diagnostic.json").write_text(json.dumps(result,indent=2)+"\n")
    if failure:
        raise AssertionError(failure)


if __name__ == "__main__":
    main()
