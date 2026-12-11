#!/usr/bin/env python3
"""Three-seed native linen and phone-rod checks; not a complete room release."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

from roboscenario.bedroom_textiles import BedroomTextiles
from roboscenario.domestic_model import ROOMS


def write(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def finish_fixture(room):
    for _ in range(200):
        if not room.fixture_drives.goals:
            return
        room.mj.mj_step(room.model, room.data, nstep=100)
    raise AssertionError("Incremental fixture did not finish")


def trial(seed):
    start = time.monotonic()
    room = BedroomTextiles(seed)
    try:
        initial = room.state()
        assert all(asset["supported"] for asset in initial["assets"]), initial["assets"]
        cable = initial["cable"]
        assert (
            abs(
                cable["simulated_vertex_mass_kg"]
                + cable["pinned_wire_mass_kg"]
                - cable["nominal_wire_mass_kg"]
            )
            < 1e-12
        )
        room.hands.select("wardrobe-linen")
        try:
            room.hands.pick()
        except ValueError:
            closed_gate = True
        else:
            raise AssertionError("Closed storage allowed linen extraction")
        room.move_fixture("wardrobe-left", True)
        finish_fixture(room)
        assert room.fraction("wardrobe-left") > 0.9
        room.hands.pick()
        picked = room.state()
        assert room.hands.held == "wardrobe-linen" and "wardrobe-linen" in room.hands.staged
        assert picked["textiles"]["wardrobe-linen"]["vertical_extent_m"] > 0.1
        unsupported = []
        peak_force = picked["manual_textile_force_n"]
        for _ in range(50):
            room.mj.mj_step(room.model, room.data, nstep=20)
            unsupported.append(not room.textiles.supported("wardrobe-linen", room.mj))
            peak_force = max(peak_force, room.hands.grip["peak_force_n"])
        assert all(unsupported), "Linen hold contacted room support"
        assert peak_force <= 1.500001
        room.hands.nudge(0, -1)
        room.hands.release(place=True)
        placed = room.state()
        assert placed["held"] is None and placed["textiles"]["wardrobe-linen"]["supported"]
        assert placed["peak_sampled_textile_edge_strain"] < 0.1
        room.hands.select("bedroom-phone")
        room.hands.pick()
        phone_picked = room.state()
        phone = room.hands.bodies["bedroom-phone"]
        assert not room.hands._supported(phone)
        room.hands._move(room.data.xipos[phone] + [0.1, 0, 0.06], steps=350)
        phone_moved = room.state()
        assert phone_moved["cable"]["vertical_extent_m"] > 0.15
        assert phone_moved["cable"]["maximum_edge_strain"] < 0.001
        assert phone_moved["cable"]["clamp_error_m"] < 1e-8
        assert phone_moved["cable"]["connector_error_m"] < 0.0005
        room.hands.release(place=True)
        final = room.state()
        assert final["held"] is None and room.hands._supported(phone)
        assert not room.data.xfrc_applied.any() and not room.data.qfrc_applied.any()
        warnings = [int(w.number) for w in room.data.warning]
        assert not any(warnings)
        return dict(
            seed=seed,
            passed=True,
            closed_storage_gate=closed_gate,
            initial=initial,
            linen_picked=picked,
            unsupported_hold_s=1.0,
            all_hold_samples_unsupported=True,
            force_limit_n=peak_force,
            linen_placed=placed,
            phone_picked=phone_picked,
            phone_moved=phone_moved,
            final=final,
            warnings=warnings,
            elapsed_s=time.monotonic() - start,
        )
    finally:
        room.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    names = [
        "bedroom_textiles.py",
        "phone_cord_native.py",
        "native_fixture_drive.py",
        "laundry_cloth.py",
        "laundry_textile_hands.py",
        "deformable_asset_components.py",
        "domestic.py",
        "furniture_room.py",
        "bedroom_material_runtime.py",
    ]
    hashes = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
    (args.output / "sources").mkdir()
    for name in names:
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    rows = []
    for seed in ROOMS["bedroom"]["seeds"]:
        row = trial(seed)
        rows.append(row)
        assert hashes == {
            name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names
        }, "Candidate changed during diagnostics"
        write(args.output / "progress.json", dict(rows=rows, implementation_sha256=hashes))
        print(json.dumps(dict(seed=seed, passed=True, elapsed_s=row["elapsed_s"])), flush=True)
    write(
        args.output / "qualification.json",
        dict(
            passed=True,
            rows=rows,
            implementation_sha256=hashes,
            scope="Native manual linen extraction/unsupported hold/placement and handset/rod handling across three seeds. Does not qualify all room fixtures, rendering, rover control, robot grasps or calibrated material properties.",
            current_room_promoted=False,
            recording=False,
            generated_episodes=0,
        ),
    )


if __name__ == "__main__":
    main()
