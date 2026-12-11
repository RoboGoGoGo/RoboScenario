#!/usr/bin/env python3
"""Audit exact native CAD valve dynamics independently of expensive liquid runs."""

import argparse
import hashlib
import importlib.metadata
import json
import shutil
from pathlib import Path

import numpy as np

from roboscenario.cad_contact_urdf import cad_contact_urdf
from roboscenario.cad_joint_dynamics import (
    bind_cad_joint_dynamics,
    native_joint_efforts,
    numpy_values,
)
from roboscenario.utility_sink_flow import ROOT


def main():
    import genesis as gs

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    assert importlib.metadata.version("genesis-world") == "1.5.0"
    xml, asset, recipe = cad_contact_urdf(
        ROOT / "runs/asset-candidates/cad-utility-sink-v2",
        efforts={"sink-door": 14, "sink-tap": 1.2},
        speeds={"sink-door": 0.5, "sink-tap": 0.8},
        full_surface_parts=("sink-rounded-bowl", "sink-curved-spout"),
    )
    path = args.output / "model.urdf"
    path.write_text(xml + "\n")
    gs.init(backend=gs.cpu, logging_level="warning", seed=37)
    scene = gs.Scene(sim_options=gs.options.SimOptions(dt=0.01, substeps=20), show_viewer=False)
    fixture = scene.add_entity(
        gs.morphs.URDF(
            file=str(path.resolve()), fixed=True, convexify=False, decimate=False, watertighten=None
        )
    )
    scene.build()
    before = {
        name: numpy_values(getattr(fixture, "get_dofs_" + name)()).tolist()
        for name in ("armature", "damping", "frictionloss")
    }
    bindings = bind_cad_joint_dynamics(fixture, asset)
    tap = fixture.get_joint("sink-tap_joint").dofs_idx_local[0]
    door = fixture.get_joint("sink-door_joint").dofs_idx_local[0]
    kp, kv, limits = np.zeros(2), np.zeros(2), np.zeros(2)
    kp[tap], kv[tap], limits[tap] = 2, 0.2, 1.2
    kp[door], kv[door], limits[door] = 90, 18, 14
    fixture.set_dofs_kp(kp)
    fixture.set_dofs_kv(kv)
    fixture.set_dofs_force_range(-limits, limits)
    native_ranges = fixture.get_dofs_force_range()
    for actual, expected in zip(native_ranges, (-limits, limits)):
        np.testing.assert_allclose(numpy_values(actual), expected, rtol=1e-6)
    maximum = next(link for link in asset["links"] if link["name"] == "sink-tap")["joint"]["range"][
        1
    ]
    target = 0.0
    rows = []
    solver = scene.sim.rigid_solver
    for tick in range(430):
        goal = 0.97 * maximum if 10 <= tick < 190 else 0
        target += float(np.clip(goal - target, -0.008, 0.008))
        targets = np.zeros(2)
        targets[tap] = target
        fixture.control_dofs_position(targets)
        scene.step()
        control, transmitted = native_joint_efforts(fixture)
        assert (abs(control) <= limits + 1e-5).all()
        position = numpy_values(fixture.get_dofs_position())
        velocity = numpy_values(fixture.get_dofs_velocity())
        acceleration = numpy_values(fixture.get_dofs_acc())
        passive = solver.dyn_state.dofs.qf_passive.to_numpy().reshape(-1)
        armature = numpy_values(fixture.get_dofs_armature())
        inferred_friction = transmitted - control + armature * acceleration - passive
        row = dict(
            tick=tick + 1,
            time_s=(tick + 1) * 0.01,
            target_rad=target,
            position_rad=position.tolist(),
            velocity_rad_s=velocity.tolist(),
            control_nm=control.tolist(),
            transmitted_nm=transmitted.tolist(),
            passive_nm=passive.tolist(),
            acceleration_rad_s2=acceleration.tolist(),
            inferred_friction_nm=inferred_friction.tolist(),
        )
        rows.append(row)
    friction_limit = numpy_values(fixture.get_dofs_frictionloss())
    friction_peak = np.abs([r["inferred_friction_nm"] for r in rows]).max(0)
    diagnostic = dict(
        passed=True,
        backend="genesis-1.5.0",
        before_binding=before,
        native_bindings=bindings,
        native_control_ranges_nm=[numpy_values(v).tolist() for v in native_ranges],
        sampled_peak_control_nm=np.abs([r["control_nm"] for r in rows]).max(0).tolist(),
        sampled_peak_transmitted_nm=np.abs([r["transmitted_nm"] for r in rows]).max(0).tolist(),
        inferred_friction_peak_nm=friction_peak.tolist(),
        friction_limit_nm=friction_limit.tolist(),
        transmitted_getter_friction_within_declared_bounds=bool(
            (friction_peak <= friction_limit + 1e-4).all()
        ),
        final_valve_fraction=float(rows[-1]["position_rad"][tap] / maximum),
        source_contact_recipe=recipe,
        rows=rows,
        liquid_qualified=False,
        recording=False,
        generated_episodes=0,
    )
    assert diagnostic["final_valve_fraction"] < 0.02
    source = ROOT / "src/roboscenario"
    (args.output / "sources").mkdir()
    diagnostic["source_sha256"] = {}
    for name in ("cad_joint_dynamics.py", "cad_contact_urdf.py", "cad_urdf.py"):
        diagnostic["source_sha256"][name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    (args.output / "qualification.json").write_text(json.dumps(diagnostic, indent=2) + "\n")
    print(
        json.dumps(
            {k: v for k, v in diagnostic.items() if k not in ("rows", "source_contact_recipe")}
        ),
        flush=True,
    )
    gs.destroy()


if __name__ == "__main__":
    main()
