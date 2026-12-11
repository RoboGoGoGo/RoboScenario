#!/usr/bin/env python3
"""Native gravity, support and topology check for one sewn cloth asset; no episodes."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from roboscenario.sewn_garment import native_garment_xml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    xml, mesh, receipt, surface = native_garment_xml(args.output)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    count = int(model.flex_vertnum[0])
    first = int(model.flex_vertadr[0])
    qpos = data.qpos.copy()
    initial = data.flexvert_xpos[first : first + count].copy()
    edges = model.flex_edge.copy()
    rest = np.linalg.norm(initial[edges[:, 0]] - initial[edges[:, 1]], axis=1)
    renderer = mujoco.Renderer(model, width=960, height=600)
    rows = []
    try:
        for phase, steps in (
            ("initial", 0),
            ("free-fall", 100),
            ("floor-contact", 200),
            ("settling", 200),
        ):
            if steps:
                mujoco.mj_step(model, data, nstep=steps)
            mujoco.mj_forward(model, data)
            points = data.flexvert_xpos[first : first + count]
            lengths = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
            row = dict(
                phase=phase,
                time_s=float(data.time),
                finite=bool(np.isfinite(data.qpos).all()),
                lowest_point_m=float(points[:, 2].min()),
                highest_point_m=float(points[:, 2].max()),
                mean_drop_m=float((initial - points).mean(0)[2]),
                maximum_edge_strain=float(abs(lengths / rest - 1).max()),
                native_contacts=int(data.ncon),
                native_warnings=data.warning.number.tolist(),
                elapsed_s=time.monotonic() - start,
            )
            rows.append(row)
            print(json.dumps(row), flush=True)
            (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
            np.savez(
                args.output / "last-native-state.npz",
                qpos=data.qpos,
                qvel=data.qvel,
                positions_m=points,
            )
            assert row["finite"] and not any(row["native_warnings"])
            assert row["maximum_edge_strain"] < 0.05, row
            assert row["lowest_point_m"] > -0.004, row
            if phase == "free-fall":
                assert 0.045 < row["mean_drop_m"] < 0.055, row
            if phase in ("initial", "settling"):
                renderer.update_scene(data, camera="overview")
                Image.fromarray(renderer.render()).save(args.output / (phase + ".png"))
        assert not np.array_equal(data.qpos, qpos)
        assert not data.xfrc_applied.any() and not data.qfrc_applied.any()
        result = dict(
            passed=True,
            rows=rows,
            asset=receipt,
            appearance=surface,
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
            scope="Private sewn garment source and area-lumped mass, unpinned gravity fall and floor contact. Material calibration, manual pickup, robot manipulation and room integration remain unqualified.",
            current_room_promoted=False,
            generated_episodes=0,
            recording=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    finally:
        renderer.close()


if __name__ == "__main__":
    main()
