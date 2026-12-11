#!/usr/bin/env python3
"""Qualify the exact current laundry candidate. Diagnostics only; no episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

from roboscenario import laundry_current
from roboscenario.laundry_model import SEEDS
from roboscenario.laundry_runtime import LaundryRoom


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def settle(room):
    steps = 0
    while room.motions:
        room.mj.mj_step(room.model, room.data, nstep=100)
        steps += 100
        if steps > 20000:
            raise AssertionError("Fixture command did not terminate")


def audit(seed, release, full):
    start = time.monotonic()
    room = LaundryRoom(seed, release=release)
    try:
        initial = room.state()
        assert initial["stored"] and initial["door_closed"], initial
        assert all(row["supported"] for row in initial["assets"]), initial["assets"]
        textiles = {}
        for name in room.textiles.records:
            room.hands.select(name)
            position = room.hands.center(name)
            room.hands.pick()
            lifted = room.state()
            assert room.hands.held == name
            assert room.hands.center(name)[2] - position[2] > 0.04
            assert lifted["textiles"][name]["vertical_extent_m"] > 0.1
            force = lifted["manual_textile_force_n"]
            room.hands.nudge(-1, -1)
            room.hands.release(place=True)
            placed = room.state()
            assert room.hands.held is None and placed["textiles"][name]["supported"]
            assert placed["textiles"][name]["finite"]
            assert placed["peak_sampled_textile_edge_strain"] < 0.1, placed[
                "peak_sampled_textile_edge_strain"
            ]
            assert force <= 1.500001
            textiles[name] = dict(
                lifted=lifted["textiles"][name],
                placed=placed["textiles"][name],
                force_limit_n=force,
                peak_sampled_edge_strain=placed["peak_sampled_textile_edge_strain"],
                passed=True,
            )
        fixtures, interlocks, motors = {}, {}, {}
        names = (
            (
                "washer",
                "dryer",
                "storage",
                "sink",
                "tap",
                "drawer_top",
                "drawer_middle",
                "drawer_bottom",
            )
            if full
            else ("washer",)
        )
        for name in names:
            if name == "washer":
                room.go_door(True)
            else:
                room.move_fixture(name, True)
            settle(room)
            joint = room.model.joint(name + "_hinge")
            q = int(joint.qposadr[0])
            opened = float(room.data.qpos[q])
            assert opened > float(joint.range[1]) * 0.9, (name, opened)
            if name in room.drums:
                try:
                    room.set_drum(name, True)
                except ValueError:
                    interlocks[name] = True
                else:
                    raise AssertionError("Open door allowed drum start")
            if name == "washer":
                room.go_door(False)
            else:
                room.move_fixture(name, False)
            settle(room)
            closed = float(room.data.qpos[q])
            assert abs(closed) < 0.025, (name, closed)
            fixtures[name] = dict(open_native=opened, closed_native=closed, passed=True)
            print(
                json.dumps(dict(seed=seed, fixture=name, elapsed_s=time.monotonic() - start)),
                flush=True,
            )
            if name in room.drums:
                room.set_drum(name, True)
                load_contact = False
                for _ in range(120):
                    room.mj.mj_step(room.model, room.data, nstep=10)
                    if name == "washer":
                        body = room.model.body("washer").id
                        local = room.data.xmat[body].reshape(3, 3).T @ (
                            room.data.geom_xpos[room.collision] - room.data.xpos[body]
                        )
                        assert (
                            -0.43 < local[1] < 0.30
                            and local[0] ** 2 + (local[2] - 0.65) ** 2 < 0.265**2
                        ), local
                        for contact in room.data.contact:
                            geoms = list(map(int, contact.geom))
                            if room.collision in geoms:
                                other = geoms[1 - geoms.index(room.collision)]
                                if other >= 0 and "washer-drum" in (
                                    room.model.geom(other).name or ""
                                ):
                                    load_contact = True
                spun = room.state()
                assert spun["drums"][name]["speed_rpm"] > 10, spun["drums"]
                assert abs(spun["drums"][name]["torque_nm"]) <= 3.000001
                if name == "washer":
                    assert load_contact, "No native drum-load contact during rotation"
                if name == "washer":
                    room.go_door(True)
                else:
                    room.move_fixture(name, True)
                assert abs(room.data.qvel[room.drums[name][0]]) < 0.025
                settle(room)
                motors[name] = dict(
                    spun=spun["drums"][name],
                    braked_before_open=True,
                    load_contained=name == "washer",
                    sampled_load_contact=load_contact,
                    passed=True,
                )
                if name == "washer":
                    room.go_door(False)
                else:
                    room.move_fixture(name, False)
                settle(room)
        warnings = [int(w.number) for w in room.data.warning]
        assert not any(warnings), warnings
        assert room.np.isfinite(room.data.qpos).all()
        return dict(
            seed=seed,
            initial=initial,
            textiles=textiles,
            fixtures=fixtures,
            interlocks=interlocks,
            motors=motors,
            warnings=warnings,
            elapsed_s=time.monotonic() - start,
            passed=True,
        )
    finally:
        room.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument(
        "--output", type=Path, help="Fresh diagnostic directory; does not publish the release"
    )
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    config = laundry_current.read_release(args.release)
    output = args.output or laundry_current.ROOT / config["qualification"]
    sources = Path(laundry_current.__file__).parent
    identity = dict(
        release_sha256=sha(args.release),
        implementation_sha256={
            name: sha(sources / name) for name in laundry_current.IMPLEMENTATION
        },
        asset_manifests_sha256={
            row["folder"]: sha(laundry_current.ROOT / row["folder"] / "manifest.json")
            for row in [*config["appliances"], *config.get("furniture", [])]
        },
    )
    rows = []
    if args.resume:
        progress = json.loads((output / "progress.json").read_text())
        assert progress["identity"] == identity, (
            "Candidate changed; use a fresh qualification directory"
        )
        rows = progress["rows"]
    else:
        output.mkdir(parents=True, exist_ok=False)
        (output / "sources").mkdir()
        for name in laundry_current.IMPLEMENTATION:
            shutil.copy2(sources / name, output / "sources" / name)
        shutil.copy2(args.release, output / "release.json")
        shutil.copy2(__file__, output / "sources" / Path(__file__).name)
    for seed in SEEDS:
        if any(row["seed"] == seed for row in rows):
            continue
        row = audit(seed, args.release, full=seed == SEEDS[0])
        rows.append(row)
        assert all(
            sha(sources / name) == expected
            for name, expected in identity["implementation_sha256"].items()
        ), "Implementation changed during qualification"
        assert sha(args.release) == identity["release_sha256"]
        write(output / "progress.json", dict(identity=identity, rows=rows))
    result = dict(
        **identity,
        rows=rows,
        passed=True,
        door_interlock_passed=True,
        native_drum_contact_passed=True,
        native_textile_handling_passed=bool(config.get("cloth")),
        native_backend=config["native_backend"],
        recording=False,
        generated_episodes=0,
        scene_sha256=rows[0]["initial"]["scene_identity"]["sha256"],
        scope="Manual native fixture/hem assistance; loaded rigid drum contact. Does not qualify robot manipulation, cloth washing, liquid, heat or material calibration.",
    )
    write(output / "qualification.json", result)
    print(json.dumps(dict(passed=True, output=str(output), seeds=list(SEEDS))), flush=True)


if __name__ == "__main__":
    main()
