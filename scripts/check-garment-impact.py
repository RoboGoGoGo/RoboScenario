#!/usr/bin/env python3
"""Isolate garment impact from a retained free-fall checkpoint; no episodes."""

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
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timestep", type=float, default=0.00025)
    parser.add_argument("--contact", choices=("passive", "constraint"), default="passive")
    parser.add_argument("--duration", type=float, default=0.3)
    parser.add_argument("--contact-time-constant", type=float)
    parser.add_argument("--bend-young", type=float, choices=(0, 2e4, 2e5, 2e6), default=2e6)
    parser.add_argument("--edge-stiffness", type=float, choices=(1e8, 1e9, 1e10), default=1e8)
    parser.add_argument("--self-contact", choices=("auto", "none"), default="auto")
    parser.add_argument("--sliding-friction", type=float, choices=(0, 0.7), default=0.7)
    parser.add_argument("--collision-radius", type=float, choices=(0.0003, 0.0015), default=0.0015)
    args = parser.parse_args()
    if args.timestep not in (0.001, 0.0005, 0.00025, 0.000125, 0.0000625):
        parser.error("Choose a declared impact timestep refinement")
    if not 0 < args.duration <= 1.0:
        parser.error("Impact diagnostic duration must be within one second")
    if args.contact_time_constant is not None and not (
        2 * args.timestep <= args.contact_time_constant <= 0.02
    ):
        parser.error("Contact time constant must resolve at least two native steps")
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copy2(__file__, args.output / "diagnostic-source.py")
    source = ROOT / "runs/sewn-garment-hand-v5"
    checkpoint = source / "state-5.300000.npz"
    root = ET.parse(source / "model.xml").getroot()
    root.find("option").set("timestep", format(args.timestep, ".17g"))
    root.find("./deformable/flex/contact").set(
        "passive", "true" if args.contact == "passive" else "false"
    )
    if args.contact_time_constant is not None:
        # Both sides contribute to native contact mixing. Keep impedance,
        # friction, geometry and mass unchanged; declare the two solref edits.
        for contact in (
            root.find("./deformable/flex/contact"),
            root.find("./worldbody/geom[@name='floor']"),
        ):
            contact.set("solref", f"{args.contact_time_constant:.17g} 1")
    flex = root.find("./deformable/flex")
    flex.set("radius", format(args.collision_radius, ".17g"))
    flex.find("contact").set("selfcollide", args.self_contact)
    for contact in (flex.find("contact"), root.find("./worldbody/geom[@name='floor']")):
        contact.set("friction", f"{args.sliding_friction:.17g} .01 .001")
    if args.bend_young == 0:
        flex.remove(flex.find("elasticity"))
    else:
        flex.find("elasticity").set("young", str(args.bend_young))
    root.find("./equality/flex").set(
        "solref", f"{-args.edge_stiffness:.17g} {-2*np.sqrt(args.edge_stiffness):.17g}"
    )
    xml = ET.tostring(root, encoding="unicode")
    (args.output / "model.xml").write_text(xml + "\n")
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    with np.load(checkpoint, allow_pickle=False) as saved:
        mujoco.mj_setState(m, d, saved["state"], int(saved["signature"]))
        rest = saved["rest_edge_lengths_m"].copy()
        np.testing.assert_array_equal(d.qpos, saved["qpos"])
        np.testing.assert_array_equal(d.qvel, saved["qvel"])
    assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
    mujoco.mj_forward(m, d)
    start = float(d.time)
    started = time.monotonic()
    edges = m.flex_edge.copy()
    peak = 0.0
    rows = []
    failure = None
    try:
        for tick in range(round(args.duration / m.opt.timestep)):
            mujoco.mj_step(m, d)
            p = d.flexvert_xpos
            ratio = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1) / rest
            strain = abs(ratio - 1)
            maximum = float(strain.max())
            peak = max(peak, maximum)
            invalid = (
                maximum >= 0.05
                or d.warning.number.any()
                or not np.isfinite(d.qpos).all()
                or not np.isfinite(d.qvel).all()
                or p[:, 2].min() <= -0.004
            )
            if invalid or (tick + 1) % round(0.01 / m.opt.timestep) == 0:
                worst = int(strain.argmax())
                row = dict(
                    time_s=float(d.time),
                    elapsed_native_s=float(d.time - start),
                    maximum_edge_strain=maximum,
                    peak_native_step_edge_strain=peak,
                    worst_edge=worst,
                    worst_edge_vertices=edges[worst].tolist(),
                    worst_edge_rest_length_m=float(rest[worst]),
                    worst_edge_length_ratio=float(ratio[worst]),
                    minimum_edge_length_ratio=float(ratio.min()),
                    maximum_edge_length_ratio=float(ratio.max()),
                    lowest_point_m=float(p[:, 2].min()),
                    highest_point_m=float(p[:, 2].max()),
                    native_warnings=d.warning.number.tolist(),
                    solver_iterations=int(d.solver_niter.max()),
                    maximum_node_speed_m_s=float(np.linalg.norm(d.qvel.reshape(-1, 3), axis=1).max()),
                    elapsed_wall_s=time.monotonic() - started,
                )
                rows.append(row)
                (args.output / "progress.json").write_text(
                    json.dumps(dict(rows=rows), indent=2) + "\n"
                )
                print(json.dumps(row), flush=True)
            if invalid:
                failure = "Native-step strain, clearance or finite-state requirement failed"
                break
    finally:
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        complete_state = np.empty(mujoco.mj_stateSize(m, signature))
        mujoco.mj_getState(m, d, complete_state, signature)
        np.savez(
            args.output / "last-native-state.npz",
            qpos=d.qpos,
            qvel=d.qvel,
            positions_m=d.flexvert_xpos,
            rest_edge_lengths_m=rest,
            state=complete_state,
            signature=int(signature),
        )
        result = dict(
            diagnostic_completed=failure is None,
            impact_within_inextensible_limit=failure is None,
            failure=failure,
            rows=rows,
            native_timestep_s=float(m.opt.timestep),
            contact=args.contact,
            contact_time_constant_s=args.contact_time_constant,
            bending_young_pa=args.bend_young,
            edge_constraint_stiffness=args.edge_stiffness,
            self_contact=args.self_contact,
            sliding_friction=args.sliding_friction,
            collision_radius_m=args.collision_radius,
            peak_native_step_edge_strain=peak,
            source_checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
            handling_checked_every_native_step=True,
            full_handling_qualified=False,
            current_room_promoted=False,
            recording=False,
            generated_episodes=0,
        )
        (args.output / "diagnostic.json").write_text(json.dumps(result, indent=2) + "\n")
    if failure:
        raise AssertionError(failure)


if __name__ == "__main__":
    main()
