#!/usr/bin/env python3
"""Recheck CAD bedroom mechanics under native cloth/rod dynamics; no episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import numpy as np

from roboscenario.bedroom_textiles import BedroomTextiles
from roboscenario.domestic_model import ROOMS
from roboscenario.furniture_clearance import inspect


class ForceAudit:
    def __init__(self, module):
        self.module, self.peak = module, 0.0
        self.per_dof = None

    def __getattr__(self, name):
        return getattr(self.module, name)

    def mj_step(self, model, data):
        self.peak = max(self.peak, float(np.max(abs(data.qfrc_applied))))
        if self.per_dof is not None:
            np.maximum(self.per_dof, abs(data.qfrc_applied), out=self.per_dof)
        return self.module.mj_step(model, data)


def write(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def finish(room):
    for _ in range(300):
        if not room.fixture_drives.goals:
            return
        room.mj.mj_step(room.model, room.data, nstep=100)
    raise AssertionError("Fixture exceeded its declared simulation budget")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--concurrent",
        action="store_true",
        help="Stress all twelve native fixture drives simultaneously",
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    sources = args.output / "sources"
    sources.mkdir()
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    names = (
        "bedroom_textiles.py",
        "phone_cord_native.py",
        "native_fixture_drive.py",
        "laundry_cloth.py",
        "laundry_textile_hands.py",
        "domestic.py",
        "furniture_room.py",
        "furniture_clearance.py",
    )
    hashes = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
    for name in names:
        shutil.copy2(source / name, sources / name)
    shutil.copy2(__file__, sources / Path(__file__).name)
    room = BedroomTextiles()
    rows = []
    try:
        audit = ForceAudit(room.mj.module)
        room.mj.module = audit
        passengers = {}
        for item in room.spec["props"]:
            if item.get("gate") and item["id"] not in room.textiles.records:
                passengers.setdefault(item["gate"], []).append(item["id"])
        clearance = inspect(
            room.model, room.data, list(room.fixtures.values()), passengers=passengers
        )
        write(args.output / "clearance.json", clearance)
        print(
            json.dumps(dict(stage="clearance", configurations=clearance["configurations"])),
            flush=True,
        )
        for seed in ROOMS["bedroom"]["seeds"]:
            room.reset(seed)
            articulated = {key: spec for key, spec in room.fixtures.items() if spec.get("joint")}
            groups = (
                [articulated]
                if args.concurrent
                else [{key: spec} for key, spec in articulated.items()]
            )
            for group in groups:
                started = time.monotonic()
                audit.peak = 0.0
                audit.per_dof = np.zeros(room.model.nv)
                for key in group:
                    room.move_fixture(key, True)
                finish(room)
                opened = {key: room.fraction(key) for key in group}
                assert all(v > 0.9 for v in opened.values()), (opened, room.message)
                assert all(a["supported"] for a in room.state()["assets"]), room.state()["assets"]
                for key in group:
                    room.move_fixture(key, False)
                finish(room)
                closed = {key: room.fraction(key) for key in group}
                assert all(v < 0.04 for v in closed.values()), (closed, room.message)
                assert all(a["supported"] for a in room.state()["assets"]), room.state()["assets"]
                assert not room.data.warning.number.any()
                assert not room.data.qfrc_applied.any() and not room.data.xfrc_applied.any()
                assert np.isfinite(room.data.qpos).all() and np.isfinite(room.data.qvel).all()
                assert hashes == {
                    name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names
                }
                for key, spec in group.items():
                    dof = int(room.model.joint(spec["joint"]).dofadr[0])
                    peak = float(audit.per_dof[dof])
                    assert peak <= spec["manual_drive"]["force"] + 1e-8
                    row = dict(
                        seed=seed,
                        fixture=key,
                        opened=opened[key],
                        closed=closed[key],
                        peak_force_or_torque=peak,
                        all_assets_supported=True,
                        elapsed_s=time.monotonic() - started,
                        concurrent=args.concurrent,
                    )
                    rows.append(row)
                    print(json.dumps(row), flush=True)
                write(args.output / "progress.json", dict(rows=rows, implementation_sha256=hashes))
        assert len(rows) == 36
        write(
            args.output / "qualification.json",
            dict(
                passed=True,
                rows=rows,
                implementation_sha256=hashes,
                scene_identity=room.scene_identity,
                model_sha256=room.identity,
                concurrent=args.concurrent,
                scope="Three native open/close cycles of each of twelve bedroom joints under the native cloth/rod backend, bounded applied forces and support for all loose assets. Geometric clearance uses independent planning data. Does not qualify robot actions, calibrated materials or payload transport on this backend.",
                recording=False,
                generated_episodes=0,
                current_room_promoted=False,
            ),
        )
    finally:
        room.close()


if __name__ == "__main__":
    main()
