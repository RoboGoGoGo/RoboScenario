#!/usr/bin/env python3
"""Native physical-field parity and scratch sparse-solve timing, no episodes."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.garment_node_order import reorder_node_bodies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=Path("runs/sewn-garment-hand-v2"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    xml = (args.source / "model.xml").read_text()
    original = mujoco.MjModel.from_xml_string(xml)
    changed, recipe = reorder_node_bodies(xml, original)
    ordered = mujoco.MjModel.from_xml_string(changed)
    fields = (
        "body_mass",
        "body_ipos",
        "body_iquat",
        "body_inertia",
        "body_pos",
        "body_quat",
        "body_dofnum",
    )
    for first in range(original.nbody):
        name = original.body(first).name
        if name:
            second = ordered.body(name).id
            for field in fields:
                np.testing.assert_array_equal(
                    getattr(original, field)[first], getattr(ordered, field)[second]
                )
    for field in ("flex_elem", "flex_texcoord", "flex_matid", "flex_radius", "flex_dim"):
        np.testing.assert_array_equal(getattr(original, field), getattr(ordered, field))
    with np.load(args.source / "last-native-state.npz") as state:
        qpos, qvel = state["qpos"].copy(), state["qvel"].copy()
    reference = mujoco.MjData(original)
    reference.qpos[:] = qpos
    reference.qvel[:] = qvel
    reordered = mujoco.MjData(ordered)
    for index in range(original.nbody):
        if not original.body_dofnum[index]:
            continue
        target = ordered.body(original.body(index).name).id
        a, b = int(original.body_jntadr[index]), int(ordered.body_jntadr[target])
        qa, qb = int(original.jnt_qposadr[a]), int(ordered.jnt_qposadr[b])
        da, db = int(original.body_dofadr[index]), int(ordered.body_dofadr[target])
        assert original.body_dofnum[index] == ordered.body_dofnum[target] == 3
        reordered.qpos[qb : qb + 3] = qpos[qa : qa + 3]
        reordered.qvel[db : db + 3] = qvel[da : da + 3]
    timings = {}
    for name, m, d in (("original", original, reference), ("ordered", ordered, reordered)):
        samples = []
        for _ in range(5):
            start = time.perf_counter()
            mujoco.mj_forward(m, d)
            samples.append(time.perf_counter() - start)
        timings[name] = dict(
            median_forward_wall_s=float(np.median(samples)),
            samples_s=samples,
            solver_niter=d.solver_niter.tolist(),
            contacts=int(d.ncon),
        )
    np.testing.assert_array_equal(reference.flexvert_xpos, reordered.flexvert_xpos)
    assert reference.ncon == reordered.ncon
    maximum = 0.0
    for body in range(original.nbody):
        if not original.body_dofnum[body]:
            continue
        other = ordered.body(original.body(body).name).id
        a, b = int(original.body_dofadr[body]), int(ordered.body_dofadr[other])
        maximum = max(
            maximum, float(abs(reference.qacc[a : a + 3] - reordered.qacc[b : b + 3]).max())
        )
        np.testing.assert_allclose(
            reference.qacc[a : a + 3], reordered.qacc[b : b + 3], rtol=1e-8, atol=1e-7
        )
    (args.output / "model.xml").write_text(changed + "\n")
    result = dict(
        passed=True,
        recipe=recipe,
        timings=timings,
        max_acceleration_difference_m_s2=maximum,
        source_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
        ordered_model_sha256=hashlib.sha256(changed.encode()).hexdigest(),
        scope="Sibling node declaration permutation preserves named physical fields and flex topology. Scratch geometry is bit exact; acceleration solve agrees within declared numerical tolerance. Does not qualify a dynamic grip or claim a controlled throughput benchmark.",
        current_room_promoted=False,
        recording=False,
        generated_episodes=0,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(dict(passed=True, timings=timings, max_acceleration_difference_m_s2=maximum)),
        flush=True,
    )


if __name__ == "__main__":
    main()
