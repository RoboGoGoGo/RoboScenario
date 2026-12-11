#!/usr/bin/env python3
"""Compare native edge-force responses at one retained complete impact state."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.sewn_garment import ROOT, read_garment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    shutil.copy2(__file__,args.output/Path(__file__).name)
    assert mujoco.__version__ == "4.1.0"
    mesh,_ = read_garment()
    points,faces = mesh["vertices_m"],mesh["triangles"]
    areas = np.linalg.norm(np.cross(points[faces[:,1]]-points[faces[:,0]],
        points[faces[:,2]]-points[faces[:,0]]),axis=1)/2
    lengths = np.stack([np.linalg.norm(points[faces[:,a]]-points[faces[:,b]],axis=1)
                        for a,b in ((0,1),(1,2),(2,0))],axis=1)
    quality = 4*np.sqrt(3)*areas/np.sum(lengths**2,axis=1)
    reference_folder = ROOT/"runs/sewn-garment-no-friction-impact-v1"
    reference_summary = json.loads((reference_folder/"diagnostic.json").read_text())
    reference_state = reference_folder/"last-native-state.npz"
    results = []
    for name in ("sewn-garment-fine-impact-v1", "sewn-garment-stiff-fine-impact-v1",
                 "sewn-garment-no-self-impact-v1", "sewn-garment-no-friction-impact-v1"):
        folder = ROOT/"runs"/name
        summary = json.loads((folder/"diagnostic.json").read_text())
        model_path,state_path = folder/"model.xml",reference_state
        m = mujoco.MjModel.from_xml_path(str(model_path))
        d = mujoco.MjData(m)
        with np.load(state_path,allow_pickle=False) as saved:
            mujoco.mj_setState(m,d,saved["state"],int(saved["signature"]))
            recorded_points = saved["positions_m"].copy()
            rest = saved["rest_edge_lengths_m"].copy()
        assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
        before = np.r_[d.time,d.qpos.copy(),d.qvel.copy(),d.act.copy()]
        mujoco.mj_forward(m,d)
        np.testing.assert_array_equal(np.r_[d.time,d.qpos,d.qvel,d.act],before)
        ratios = np.linalg.norm(d.flexvert_xpos[m.flex_edge[:,0]]-d.flexvert_xpos[m.flex_edge[:,1]],axis=1)/rest
        edge = int(reference_summary["rows"][-1]["worst_edge"])
        vertices = m.flex_edge[edge]
        native_lengths = d.flexedge_length.copy()
        eq_rows = np.flatnonzero(d.efc_type==mujoco.mjtConstraint.mjCNSTR_EQUALITY)
        active_edges = np.flatnonzero(m.flexedge_rigid==0)
        assert m.neq==1 and len(eq_rows)==len(active_edges)
        row = int(eq_rows[np.flatnonzero(active_edges==edge)[0]])
        residual = float(native_lengths[edge]-m.flexedge_length0[edge])
        assert abs(d.efc_pos[row]-residual) < 1e-12
        nodes = []
        for vertex in vertices:
            vertex = int(vertex)
            body = int(m.flex_vertbodyid[vertex])
            dof = int(m.body_dofadr[body])
            assert m.body_dofnum[body]==3
            incident = np.flatnonzero(np.any(faces==vertex,axis=1))
            nodes.append(dict(vertex=vertex,body=m.body(body).name,mass_kg=float(m.body_mass[body]),
                source_mass_kg=float(mesh["vertex_mass_kg"][vertex]),
                rest_position_m=points[vertex].tolist(),position_m=d.flexvert_xpos[vertex].tolist(),
                velocity_m_s=d.qvel[dof:dof+3].tolist(),acceleration_m_s2=d.qacc[dof:dof+3].tolist(),
                passive_force_n=d.qfrc_passive[dof:dof+3].tolist(),
                constraint_force_n=d.qfrc_constraint[dof:dof+3].tolist(),
                incident_triangle_quality=quality[incident].tolist(),incident_triangles=incident.tolist()))
        record = dict(run=name,model_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
            checkpoint_sha256=hashlib.sha256(state_path.read_bytes()).hexdigest(),time_s=float(d.time),
            last_step_solver_iterations=summary["rows"][-1]["solver_iterations"],
            probe_forward_solver_iterations=int(d.solver_niter.max()),
            controlled_common_state_probe=True,reference_run=reference_folder.name,
            original_variant_trajectory_replayed=False,
            timestep_s=float(m.opt.timestep),equality_solref=m.eq_solref.tolist(),
            equality_solimp=m.eq_solimp.tolist(),flex_contact_solref=m.flex_solref.tolist(),
            floor_contact_solref=m.geom_solref[m.geom("floor").id].tolist(),
            edge=edge,vertices=vertices.tolist(),rest_length_m=float(rest[edge]),
            model_rest_length_m=float(m.flexedge_length0[edge]),
            reference_recorded_preintegration_edge_strain=float(reference_summary["rows"][-1]["maximum_edge_strain"]),
            original_variant_recorded_peak_edge_strain=float(summary["rows"][-1]["maximum_edge_strain"]),
            current_qpos_edge_length_ratio=float(ratios[edge]),
            maximum_current_qpos_edge_strain=float(np.abs(ratios-1).max()),
            maximum_recorded_vs_current_position_difference_m=float(np.abs(recorded_points-d.flexvert_xpos).max()),
            native_equality_row=row,equality_position_residual_m=float(d.efc_pos[row]),
            equality_velocity_m_s=float(d.efc_vel[row]),equality_force_n=float(d.efc_force[row]),
            equality_reference_acceleration_m_s2=float(d.efc_aref[row]),
            equality_diagonal_A=float(d.efc_diagA[row]),
            equality_regularization=float(d.efc_R[row]),nodes=nodes,
            physical_state_unchanged=True,no_steps=True)
        if hasattr(d,"efc_KBIP"):
            record["equality_stiffness_damping_impedance"] = d.efc_KBIP[row].tolist()
        results.append(record)
        print(json.dumps(dict(run=name,edge=edge,force_n=record["equality_force_n"],
            native_edge_residual_m=residual,ratio=record["current_qpos_edge_length_ratio"])),flush=True)
    result = dict(diagnostic_completed=True,native_version=mujoco.__version__,rows=results,
        mesh_quality_percentiles=np.percentile(quality,[0,1,5,50,95,100]).tolist(),
        no_time_steps=True,current_room_promoted=False,garment_physics_qualified=False,
        controlled_common_state_probe=True,original_variant_trajectories_replayed=False,
        recording=False,generated_episodes=0)
    (args.output/"diagnostic.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    main()
