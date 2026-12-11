#!/usr/bin/env python3
"""Cache the checked native garment's settled reset state; no episodes or datasets."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = args.source
    qualification = json.loads((source / "qualification.json").read_text())
    if mujoco.__version__ != "4.1.0" or qualification.get("passed") is not True:
        raise ValueError("Require checked native 4.1 garment handling")
    for name, expected in qualification["source_sha256"].items():
        actual = Path(__file__).resolve().parents[1] / "src/roboscenario" / name
        if hashlib.sha256(actual.read_bytes()).hexdigest() != expected:
            raise ValueError("The qualified native garment implementation changed")
    xml = (source / "model.xml").read_text().strip()
    if hashlib.sha256(xml.encode()).hexdigest() != qualification["native_model_sha256"]:
        raise ValueError("Choose the qualified garment model")
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    edges = m.flex_edge.copy()
    p = d.flexvert_xpos.copy()
    rest = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1)
    if (source / "initial-state.npz").is_file():
        with np.load(source / "initial-state.npz", allow_pickle=False) as saved:
            mujoco.mj_setState(m, d, saved["state"], int(saved["signature"]))
            np.testing.assert_array_equal(saved["rest_edge_lengths_m"], rest)
        mujoco.mj_forward(m, d)
    else:
        mujoco.mj_step(m, d, nstep=round(0.1 / m.opt.timestep))
        mujoco.mj_forward(m, d)
        mujoco.mj_step(m, d, nstep=round(0.4 / m.opt.timestep))
        mujoco.mj_forward(m, d)
    lengths = np.linalg.norm(d.flexvert_xpos[edges[:, 0]] - d.flexvert_xpos[edges[:, 1]], axis=1)
    assert np.isfinite(d.qpos).all() and not d.warning.number.any()
    assert abs(lengths / rest - 1).max() < 0.05 and d.flexvert_xpos[:, 2].min() > -0.004
    assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    state = np.empty(mujoco.mj_stateSize(m, signature))
    mujoco.mj_getState(m, d, state, signature)
    np.savez(
        args.output / "initial-state.npz",
        state=state,
        signature=int(signature),
        rest_edge_lengths_m=rest,
    )
    (args.output / "model.xml").write_text(xml + "\n")
    shutil.copy2(source / "qualification.json", args.output / "native-handling.json")
    # A fresh model and data must reconstruct the exact cached initialization.
    independent = mujoco.MjModel.from_xml_path(str((args.output / "model.xml").resolve()))
    data = mujoco.MjData(independent)
    mujoco.mj_setState(independent, data, state, signature)
    mujoco.mj_forward(independent, data)
    np.testing.assert_array_equal(data.qpos, d.qpos)
    np.testing.assert_array_equal(data.qvel, d.qvel)
    np.testing.assert_array_equal(data.flexvert_xpos, d.flexvert_xpos)
    receipt = dict(
        format="roboscenario-sewn-garment-runtime-v1",
        native_backend="mujoco-4.1.0",
        native_model_sha256=qualification["native_model_sha256"],
        source_handling_qualification=str(source / "qualification.json"),
        source_handling_sha256=hashlib.sha256(
            (source / "qualification.json").read_bytes()
        ).hexdigest(),
        source_sha256=qualification["source_sha256"],
        initial_time_s=float(d.time),
        native_timestep_s=float(m.opt.timestep),
        state_signature=int(signature),
        complete_native_integration_state=True,
        initial_state_bit_exact=True,
        native_hands_qualified=True,
        robot_grasp_qualified=False,
        files={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in args.output.iterdir()
            if p.is_file()
        },
        recording=False,
        generated_episodes=0,
    )
    (args.output / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
