#!/usr/bin/env python3
"""Matched held-state release with native continuum shell stretch and bending."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.garment_membrane import membrane_xml
from roboscenario.membrane_metrics import MembraneMetrics
from roboscenario.sewn_garment import ROOT, read_garment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timestep", "--substep", type=float, default=0.001)
    parser.add_argument("--observe-after-strain-limit", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = ROOT / "runs/sewn-garment-hand-v5"
    checkpoint = source / "state-5.100000.npz"
    original_xml = (source / "model.xml").read_text()
    xml = membrane_xml(original_xml, timestep=args.timestep)
    (args.output / "model.xml").write_text(xml + "\n")
    original = mujoco.MjModel.from_xml_string(original_xml)
    reference = mujoco.MjData(original)
    with np.load(checkpoint, allow_pickle=False) as saved:
        mujoco.mj_setState(original, reference, saved["state"], int(saved["signature"]))
        rest = saved["rest_edge_lengths_m"].copy()
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mesh, _ = read_garment()
    meter = MembraneMetrics(mesh["vertices_m"], model.flex_elem.reshape(-1, 3))
    observer = mujoco.MjData(model)
    for field in (
        "body_mass",
        "body_inertia",
        "body_ipos",
        "body_iquat",
        "jnt_type",
        "jnt_pos",
        "jnt_axis",
        "dof_armature",
        "dof_damping",
        "flex_elem",
        "flex_vert",
        "flex_texcoord",
        "flex_radius",
    ):
        np.testing.assert_array_equal(
            getattr(model, field), getattr(original, field), err_msg=field
        )
    assert model.neq == 0
    signature = int(mujoco.mjtState.mjSTATE_INTEGRATION) & ~int(mujoco.mjtState.mjSTATE_EQ_ACTIVE)
    assert mujoco.mj_stateSize(original, signature) == mujoco.mj_stateSize(model, signature)
    state = np.empty(mujoco.mj_stateSize(original, signature))
    mujoco.mj_getState(original, reference, state, signature)
    mujoco.mj_setState(model, data, state, signature)
    np.testing.assert_array_equal(data.qpos, reference.qpos)
    np.testing.assert_array_equal(data.qvel, reference.qvel)
    # The declared command is release of the manual handle; every world force
    # being cleared belongs to that handle in the source checkpoint.
    assert (np.linalg.norm(data.xfrc_applied[:, :3], axis=1) > 0).sum() <= 7
    data.xfrc_applied[:] = 0
    assert not data.qfrc_applied.any()
    mujoco.mj_forward(model, data)
    start = float(data.time)
    peak = 0.0
    rows = []
    edges = model.flex_edge
    floor = model.geom("floor").id
    started = time.monotonic()

    def energy():
        sig = mujoco.mjtState.mjSTATE_INTEGRATION
        state = np.empty(mujoco.mj_stateSize(model, sig))
        mujoco.mj_getState(model, data, state, sig)
        mujoco.mj_setState(model, observer, state, sig)
        mujoco.mj_forward(model, observer)
        mujoco.mj_energyPos(model, observer)
        mujoco.mj_energyVel(model, observer)
        return dict(potential_j=float(observer.energy[0]), kinetic_j=float(observer.energy[1]))

    initial_energy = energy()
    try:
        for tick in range(round(1.2 / model.opt.timestep)):
            mujoco.mj_step(model, data)
            p = data.flexvert_xpos
            lengths = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1)
            strain = float(abs(lengths / rest - 1).max())
            peak = max(peak, strain)
            row = dict(
                time_s=float(data.time),
                release_time_s=float(data.time - start),
                max_edge_strain=strain,
                peak_native_step_edge_strain=peak,
                lowest_point_m=float(p[:, 2].min()),
                highest_point_m=float(p[:, 2].max()),
                floor_contacts=int(sum(floor in c.geom and c.dist <= 0 for c in data.contact)),
                native_warnings=data.warning.number.tolist(),
                elapsed_wall_s=time.monotonic() - started,
            )
            failed = (
                (strain >= 0.05 and not args.observe_after_strain_limit)
                or strain >= 1.0
                or not np.isfinite(data.qpos).all()
                or data.warning.number.any()
                or p[:, 2].min() <= -0.004
            )
            if failed or (tick + 1) % 100 == 0:
                row.update(meter.measure(p))
                row["native_energy"] = energy()
                rows.append(row)
                (args.output / "progress.json").write_text(
                    json.dumps(dict(rows=rows), indent=2) + "\n"
                )
                print(json.dumps(row), flush=True)
            if failed:
                raise AssertionError("Continuum shell release failed the native-step guard")
        assert rows[-1]["floor_contacts"] > 0 and rows[-1]["highest_point_m"] < 0.8
        result = dict(
            passed=peak < 0.05,
            diagnostic_completed=True,
            former_inextensibility_limit_passed=peak < 0.05,
            observed_after_strain_limit=args.observe_after_strain_limit,
            initial_native_energy=initial_energy,
            rows=rows,
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
            source_checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
            matched_initial_qpos_qvel=True,
            source_geometry_mass_and_uv_exact=True,
            native_continuum_stretch_and_bend=True,
            edge_equalities=0,
            young_pa=2e6,
            poisson=0.3,
            thickness_m=0.0006,
            rayleigh_damping_s=0.03,
            peak_native_step_edge_strain=peak,
            native_timestep_s=float(model.opt.timestep),
            full_garment_handling_qualified=False,
            current_room_promoted=False,
            recording=False,
            generated_episodes=0,
        )
        (args.output / ("qualification.json" if peak < 0.05 else "diagnostic.json")).write_text(
            json.dumps(result, indent=2) + "\n"
        )
    finally:
        (args.output / "sources").mkdir()
        shutil.copy2(
            ROOT / "src/roboscenario/garment_membrane.py",
            args.output / "sources/garment_membrane.py",
        )
        shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
        shutil.copy2(
            ROOT / "src/roboscenario/membrane_metrics.py",
            args.output / "sources/membrane_metrics.py",
        )
        np.savez(
            args.output / "last-native-state.npz",
            qpos=data.qpos,
            qvel=data.qvel,
            positions_m=data.flexvert_xpos,
        )


if __name__ == "__main__":
    main()
