#!/usr/bin/env python3
"""Manual native pickup/place audit of each rigid bedroom prop; no episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import numpy as np

from roboscenario.bedroom_textiles import BedroomTextiles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    names = (
        "bedroom_textiles.py",
        "phone_cord_native.py",
        "native_fixture_drive.py",
        "laundry_cloth.py",
        "laundry_textile_hands.py",
        "domestic.py",
    )
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    hashes = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
    for name in names:
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    rows = []
    room = BedroomTextiles()
    try:
        for item in room.spec["props"]:
            name = item["id"]
            if name in room.textiles.records:
                continue
            started = time.monotonic()
            room.reset(5101)
            body = room.hands.bodies[name]
            initial = room.data.xipos[body].copy()
            assert room.hands._supported(body), name
            gate = room.hands.gate(name)
            if gate:
                room.move_fixture(gate, True)
                while room.fixture_drives.goals:
                    room.mj.mj_step(room.model, room.data, nstep=100)
            room.hands.select(name)
            room.hands.pick()
            assert room.hands.held == name
            moved = float(np.linalg.norm(room.data.xipos[body] - initial))
            assert moved > 0.025, (name, moved)
            assert not room.hands._supported(body), (name, "pickup retained external support")
            room.hands.release(place=True)
            assert room.hands.held is None and room.hands._supported(body), (
                name,
                room.hands.message,
            )
            assert not room.data.warning.number.any()
            assert not room.data.qfrc_applied.any() and not room.data.xfrc_applied.any()
            assert hashes == {
                name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names
            }
            row = dict(
                asset=name,
                passed=True,
                stored_retrieval=bool(gate),
                native_displacement_m=moved,
                unsupported_pickup=True,
                supported_placement=True,
                elapsed_s=time.monotonic() - started,
            )
            rows.append(row)
            (args.output / "progress.json").write_text(
                json.dumps(dict(rows=rows, implementation_sha256=hashes), indent=2) + "\n"
            )
            print(json.dumps(row), flush=True)
        assert len(rows) == 17
        (args.output / "qualification.json").write_text(
            json.dumps(
                dict(
                    passed=True,
                    rows=rows,
                    implementation_sha256=hashes,
                    scene_identity=room.scene_identity,
                    scope="All seventeen rigid bedroom props at seed 5101, each from an independent reset, through bounded manual pickup, unsupported hold and native supported placement. Native linen is qualified separately. No robot-grasp or flexible fabric claim for these rigid props.",
                    recording=False,
                    generated_episodes=0,
                ),
                indent=2,
            )
            + "\n"
        )
    finally:
        room.close()


if __name__ == "__main__":
    main()
