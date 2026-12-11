#!/usr/bin/env python3
"""Qualify full-detail continuum-shell hem handling after its fresh impact pass."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.garment_panel_grip import NativePanelHemGrip
from roboscenario.membrane_metrics import MembraneMetrics
from roboscenario.sewn_garment import ROOT, read_garment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    source = ROOT/"runs/sewn-garment-thin-membrane-impact-v1"
    impact = json.loads((source/"diagnostic.json").read_text())
    assert impact["impact_within_unchanged_limits"] is True and impact["rows"][-1]["time_s"] > .799
    binding = json.loads((ROOT/"runs/garment-panel-grip-binding-v1/qualification.json").read_text())
    assert binding["passed"] is True
    assert binding["helper_sha256"] == hashlib.sha256((ROOT/"src/roboscenario/garment_panel_grip.py").read_bytes()).hexdigest()
    args.output.mkdir(parents=True,exist_ok=False)
    xml = (source/"model.xml").read_text()
    assert hashlib.sha256(xml.rstrip("\n").encode()).hexdigest() == impact["native_model_sha256"]
    shutil.copy2(source/"model.xml",args.output/"model.xml")
    model = mujoco.MjModel.from_xml_string(xml)
    data,observer = mujoco.MjData(model),mujoco.MjData(model)
    with np.load(source/"last-native-state.npz",allow_pickle=False) as saved:
        mujoco.mj_setState(model,data,saved["state"],int(saved["signature"]))
    mujoco.mj_forward(model,data)
    assert not data.warning.number.any() and not data.xfrc_applied.any()
    mesh,receipt = read_garment(ROOT/"runs/sewn-garment-reference-thickness-v2/source-asset")
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    state = np.empty(mujoco.mj_stateSize(model,signature))
    grip = NativePanelHemGrip(model,data,mesh)
    meter = MembraneMetrics(mesh["vertices_m"],mesh["triangles"])
    minimum_stretch,maximum_stretch = 1.0,1.0
    start = float(data.time)
    target = grip.target.copy()
    rows,peak,started,failure = [],0.0,time.monotonic(),None

    def measure(phase):
        nonlocal peak,minimum_stretch,maximum_stretch
        mujoco.mj_getState(model,data,state,signature)
        mujoco.mj_setState(model,observer,state,signature)
        mujoco.mj_kinematics(model,observer)
        mujoco.mj_comPos(model,observer)
        mujoco.mj_flex(model,observer)
        ratio = observer.flexedge_length/model.flexedge_length0
        strain = float(np.abs(ratio-1).max())
        peak = max(peak,strain)
        metrics = meter.measure(observer.xpos[grip.source_body_ids])
        minimum_stretch = min(minimum_stretch,metrics["minimum_principal_stretch"])
        maximum_stretch = max(maximum_stretch,metrics["maximum_principal_stretch"])
        row = dict(phase=phase,time_s=float(data.time),maximum_current_qpos_edge_strain=strain,
            lowest_point_m=float(observer.flexvert_xpos[:,2].min()),highest_point_m=float(observer.flexvert_xpos[:,2].max()),
            maximum_manual_force_n=grip.peak_force_n,native_warning_counts=data.warning.number.tolist(),
            elapsed_wall_s=time.monotonic()-started,independent_membrane_metrics=metrics)
        valid = strain < .05 and row["lowest_point_m"] > -.004 and not data.warning.number.any() and np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()
        if not valid or round((data.time-start)/model.opt.timestep)%1000 == 0:
            rows.append(row)
            (args.output/"progress.json").write_text(json.dumps(dict(rows=rows),indent=2)+"\n")
            print(json.dumps(row),flush=True)
        if not valid:
            raise AssertionError("Unchanged current-qpos strain, floor-clearance or finite-state limit failed")
        return row

    try:
        measure("settled")
        for tick in range(round(4.3/model.opt.timestep)):
            grip.target = target+np.array([0,0,1.05])*min(1,(tick+1)*model.opt.timestep/4.3)
            grip.before_step()
            mujoco.mj_step(model,data)
            measure("lifting")
        for _ in range(round(.3/model.opt.timestep)):
            grip.before_step()
            mujoco.mj_step(model,data)
            held = measure("unsupported-hold")
        assert held["lowest_point_m"] > .01 and held["maximum_manual_force_n"] <= 3.000000001
        grip.release()
        assert not data.xfrc_applied.any() and not data.qfrc_applied.any()
        for _ in range(round(1.2/model.opt.timestep)):
            mujoco.mj_step(model,data)
            final = measure("released")
        assert final["highest_point_m"] < held["highest_point_m"]-.2
    except Exception as error:
        failure = repr(error)
        raise
    finally:
        mujoco.mj_getState(model,data,state,signature)
        np.savez(args.output/"last-native-state.npz",state=state,signature=int(signature))
        sources = {}
        for name in ("garment_panel_grip.py","garment_ramped_grip.py","garment_grip.py","membrane_metrics.py"):
            path = ROOT/"src/roboscenario"/name
            sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            shutil.copy2(path,args.output/name)
        shutil.copy2(__file__,args.output/Path(__file__).name)
        result = dict(passed=failure is None,failure=failure,rows=rows,source_sha256=sources,
            impact_qualification_sha256=hashlib.sha256((source/"diagnostic.json").read_bytes()).hexdigest(),
            native_model_sha256=impact["native_model_sha256"],peak_current_qpos_edge_strain=peak,
            minimum_principal_stretch=minimum_stretch,maximum_principal_stretch=maximum_stretch,
            maximum_manual_force_n=grip.peak_force_n,manual_hem_nodes=grip.nodes.tolist(),
            unique_physical_grip_bodies=len(set(grip.bodies)),mass_kg=receipt["mass_kg"],
            handling_checked_every_native_step=True,no_node_pins=True,no_pose_edits=True,
            robot_grasp_qualified=False,room_integration_qualified=False,
            current_room_promoted=False,recording=False,generated_episodes=0)
        (args.output/"qualification.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__ == "__main__":
    main()
