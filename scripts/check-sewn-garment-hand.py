#!/usr/bin/env python3
"""Manual native hem lift/release check. No robot grasp or episode recording."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
from PIL import Image

from roboscenario.garment_ramped_grip import RampedGarmentHemGrip
from roboscenario.sewn_garment import native_garment_xml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timestep", type=float, choices=(0.00025, 0.0005, 0.001), default=0.001)
    parser.add_argument("--cached-reset", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    (args.output / "sources").mkdir()
    hashes = {}
    for name in ("sewn_garment.py", "garment_grip.py", "garment_ramped_grip.py"):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    started = time.monotonic()
    xml, mesh, receipt, surface = native_garment_xml(
        args.output, timestep=max(0.0005, args.timestep)
    )
    if args.timestep == 0.00025:
        root = ET.fromstring(xml)
        root.find("option").set("timestep", str(args.timestep))
        xml = ET.tostring(root, encoding="unicode")
        (args.output / "model.xml").write_text(xml + "\n")
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    edges = m.flex_edge.copy()
    rest = np.linalg.norm(d.flexvert_xpos[edges[:, 0]] - d.flexvert_xpos[edges[:, 1]], axis=1)
    rows = []
    renderer = mujoco.Renderer(m, width=960, height=600)
    grip = None
    peak_native_strain = 0.0
    reset_provenance = None

    def check_native_step():
        nonlocal peak_native_strain
        points = d.flexvert_xpos
        lengths = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
        strain = float(abs(lengths / rest - 1).max())
        peak_native_strain = max(peak_native_strain, strain)
        if strain >= 0.05 or not np.isfinite(d.qpos).all() or d.warning.number.any():
            sample("native-step-failure", True)
            raise AssertionError("Native-step garment strain/finite-state check failed")

    def sample(phase, render=False):
        points = d.flexvert_xpos.copy()
        lengths = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
        floor = m.geom("floor").id
        contacts = sum(floor in contact.geom and contact.dist <= 0 for contact in d.contact)
        row = dict(
            phase=phase,
            time_s=float(d.time),
            lowest_point_m=float(points[:, 2].min()),
            highest_point_m=float(points[:, 2].max()),
            floor_contacts=int(contacts),
            maximum_edge_strain=float(abs(lengths / rest - 1).max()),
            peak_native_step_edge_strain=peak_native_strain,
            finite=bool(np.isfinite(d.qpos).all()),
            native_warnings=d.warning.number.tolist(),
            solver_iterations=int(d.solver_niter.max()),
            manual_peak_force_n=grip.peak_force_n if grip else 0.0,
            elapsed_s=time.monotonic() - started,
        )
        rows.append(row)
        (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        native_state = np.empty(mujoco.mj_stateSize(m, signature))
        mujoco.mj_getState(m, d, native_state, signature)
        state_payload = dict(
            qpos=d.qpos,
            qvel=d.qvel,
            positions_m=points,
            state=native_state,
            signature=int(signature),
            rest_edge_lengths_m=rest,
        )
        np.savez(args.output / "last-native-state.npz", **state_payload)
        np.savez(args.output / f"state-{d.time:.6f}.npz", **state_payload)
        print(json.dumps(row), flush=True)
        assert (
            row["finite"] and not any(row["native_warnings"]) and row["maximum_edge_strain"] < 0.05
        ), row
        assert row["lowest_point_m"] > -0.004, row
        if render:
            renderer.update_scene(d, camera="overview")
            Image.fromarray(renderer.render()).save(args.output / (phase + ".png"))
        return row

    try:
        if args.cached_reset:
            folder = args.cached_reset
            cached = json.loads((folder / "manifest.json").read_text())
            for name, expected in cached["files"].items():
                assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected
            previous = mujoco.MjModel.from_xml_path(str((folder / "model.xml").resolve()))
            assert previous.nq == m.nq and previous.nv == m.nv
            for field in ("body_mass", "body_inertia", "flex_elem", "flex_edge", "flex_radius"):
                np.testing.assert_array_equal(getattr(previous, field), getattr(m, field))
            with np.load(folder / "initial-state.npz", allow_pickle=False) as saved:
                mujoco.mj_setState(m, d, saved["state"], int(saved["signature"]))
                np.testing.assert_array_equal(rest, saved["rest_edge_lengths_m"])
            mujoco.mj_forward(m, d)
            reset_provenance = dict(
                purpose="Matched-initial-state timestep refinement",
                source_native_model_sha256=cached["native_model_sha256"],
                source_state_sha256=cached["files"]["initial-state.npz"],
                source_timestep_s=float(previous.opt.timestep),
                evaluated_timestep_s=float(m.opt.timestep),
                reset_pose_edits=False,
            )
        else:
            initial = d.flexvert_xpos.copy()
            mujoco.mj_step(m, d, nstep=round(0.1 / m.opt.timestep))
            mujoco.mj_forward(m, d)
            sample("free-fall")
            drop = float((initial - d.flexvert_xpos).mean(0)[2])
            assert 0.045 < drop < 0.055, drop
            mujoco.mj_step(m, d, nstep=round(0.4 / m.opt.timestep))
            mujoco.mj_forward(m, d)
        sample("settled", True)
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        state = np.empty(mujoco.mj_stateSize(m, signature))
        mujoco.mj_getState(m, d, state, signature)
        np.savez(
            args.output / "initial-state.npz",
            state=state,
            signature=int(signature),
            rest_edge_lengths_m=rest,
        )
        grip = RampedGarmentHemGrip(m, d, mesh)
        begin = grip.target.copy()
        steps = round(4.3 / m.opt.timestep)
        for tick in range(steps):
            grip.target = begin + np.array([0, 0, 1.05]) * min(1, (tick + 1) / steps)
            grip.before_step()
            mujoco.mj_step(m, d)
            check_native_step()
            if (tick + 1) % round(0.25 / m.opt.timestep) == 0:
                sample("lifting")
        for _ in range(round(0.3 / m.opt.timestep)):
            grip.before_step()
            mujoco.mj_step(m, d)
            check_native_step()
        mujoco.mj_forward(m, d)
        held = sample("unsupported-hold", True)
        assert held["lowest_point_m"] > 0.01 and held["floor_contacts"] == 0, held
        grip.release()
        assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
        for _ in range(6):
            for _ in range(round(0.2 / m.opt.timestep)):
                mujoco.mj_step(m, d)
                check_native_step()
            sample("released-settling")
        mujoco.mj_forward(m, d)
        final = sample("released", True)
        assert (
            final["floor_contacts"] > 0 and final["highest_point_m"] < held["highest_point_m"] - 0.2
        ), final
        assert hashes == {
            name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
        }
        result = dict(
            passed=True,
            source_sha256=hashes,
            asset=receipt,
            rows=rows,
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
            manual_hem_nodes=grip.nodes.tolist(),
            maximum_manual_force_n=3.0,
            peak_sampled_edge_strain=max(r["maximum_edge_strain"] for r in rows),
            peak_native_step_edge_strain=peak_native_strain,
            handling_checked_every_native_step=True,
            native_timestep_s=float(m.opt.timestep),
            reset_provenance=reset_provenance,
            no_node_pins=True,
            no_pose_edits=True,
            manual_force_grasp=True,
            robot_grasp_qualified=False,
            scope="Private manual force-driven seven-node hem lift, unsupported hold and release of an unpinned two-panel sewn garment. Constitutive calibration, fingers/robot grasp, wet cloth and room integration remain unqualified.",
            current_room_promoted=False,
            generated_episodes=0,
            recording=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    finally:
        if grip:
            grip.release()
        renderer.close()


if __name__ == "__main__":
    main()
