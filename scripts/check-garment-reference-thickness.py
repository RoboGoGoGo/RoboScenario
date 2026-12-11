#!/usr/bin/env python3
"""Fresh physical-thickness shell impact; no retained trajectory transfer."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.garment_panel_shells import split_panel_shells
from roboscenario.sewn_garment import ROOT, native_garment_xml, read_garment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    assert mujoco.__version__ == "4.1.0"
    mesh, original = read_garment()
    asset = args.output/"source-asset"
    asset.mkdir()
    for name in ("cutting-pattern.geo_unrolled", "cutting-pattern.msh"):
        shutil.copy2(ROOT/"runs/asset-candidates/sewn-cotton-tee-v1"/name, asset/name)
    mesh["vertices_m"][:, 2] *= .06  # ±5 mm -> ±0.3 mm, with seam z=0.
    np.savez(asset/"garment.npz", **mesh)
    receipt = dict(original)
    receipt.update(reference_panel_center_separation_m=.0006, collision_radius_m=.0003,
        parent_manifest_sha256=hashlib.sha256((ROOT/"runs/asset-candidates/sewn-cotton-tee-v1/manifest.json").read_bytes()).hexdigest(),
        reference_loft_changed=True, cutting_pattern_xy_triangles_uv_and_area_mass_preserved=True,
        files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in asset.iterdir()})
    (asset/"manifest.json").write_text(json.dumps(receipt, indent=2)+"\n")
    xml, _, _, _ = native_garment_xml(args.output, folder=asset, timestep=.0005)
    root = ET.fromstring(xml)
    size = root.find("size")
    if size is None:
        size = ET.SubElement(root, "size")
    size.set("memory", "2G")
    root.find("option").set("timestep", ".00025")
    root.find("./deformable/flex").set("radius", ".0003")
    root.find(".//body[@name='cotton-tee']").set("pos", "0 0 1.1")
    xml, assembly = split_panel_shells(ET.tostring(root, encoding="unicode"))
    (args.output/"model.xml").write_text(xml+"\n")
    model = mujoco.MjModel.from_xml_string(xml)
    data, observer = mujoco.MjData(model), mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    assert model.nflex == 2 and model.nv == 3*original["vertices"]
    assert np.isclose(model.body_mass.sum(), original["mass_kg"], rtol=1e-12)
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    state = np.empty(mujoco.mj_stateSize(model, signature))
    rows, peak, failure, started = [], 0.0, None, time.monotonic()
    try:
        for tick in range(round(.8/model.opt.timestep)):
            mujoco.mj_step(model, data)
            mujoco.mj_getState(model, data, state, signature)
            mujoco.mj_setState(model, observer, state, signature)
            mujoco.mj_kinematics(model, observer)
            mujoco.mj_comPos(model, observer)
            mujoco.mj_flex(model, observer)
            ratio = observer.flexedge_length/model.flexedge_length0
            strain = float(np.abs(ratio-1).max())
            peak = max(peak, strain)
            invalid = (strain >= .05 or observer.flexvert_xpos[:,2].min() <= -.004
                or data.warning.number.any() or not np.isfinite(data.qpos).all()
                or not np.isfinite(data.qvel).all())
            if invalid or (tick+1)%200 == 0:
                row = dict(time_s=float(data.time), maximum_current_qpos_edge_strain=strain,
                    lowest_point_m=float(observer.flexvert_xpos[:,2].min()),
                    highest_point_m=float(observer.flexvert_xpos[:,2].max()),
                    maximum_node_speed_m_s=float(np.linalg.norm(data.qvel.reshape(-1,3),axis=1).max()),
                    native_warning_counts=data.warning.number.tolist(),
                    arena_high_water_bytes=int(data.maxuse_arena),
                    elapsed_wall_s=time.monotonic()-started)
                rows.append(row)
                (args.output/"progress.json").write_text(json.dumps(dict(rows=rows),indent=2)+"\n")
                print(json.dumps(row),flush=True)
            if invalid:
                failure = "Unchanged current-qpos strain, floor-clearance or finite-state limit failed"
                break
    finally:
        mujoco.mj_getState(model, data, state, signature)
        np.savez(args.output/"last-native-state.npz",state=state,signature=int(signature))
        shutil.copy2(__file__,args.output/Path(__file__).name)
        result = dict(diagnostic_completed=failure is None, impact_within_unchanged_limits=failure is None,
            failure=failure, rows=rows, peak_current_qpos_edge_strain=peak,
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(), assembly=assembly,
            reference_panel_center_separation_m=.0006, collision_radius_m=.0003,
            initial_height_m=1.1, native_arena_memory="2G",
            fresh_native_initial_state=True, retained_checkpoint_transferred=False,
            original_trajectory_replay_qualified=False, handling_qualified=False,
            current_room_promoted=False, recording=False, generated_episodes=0)
        (args.output/"diagnostic.json").write_text(json.dumps(result,indent=2)+"\n")
    if failure:
        raise AssertionError(failure)


if __name__ == "__main__":
    main()
