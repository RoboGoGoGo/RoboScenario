"""Qualify current furniture in the furnished bedroom; no episode generation."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario import furniture_room as room_module
from roboscenario.cad_assembly import read_asset
from roboscenario.domestic import DomesticRoom
from roboscenario.furniture_clearance import inspect


class MotionAudit:
    def __init__(self):
        self.peak = 0.0

    def __getattr__(self, name):
        return getattr(mujoco, name)

    def mj_step(self, model, data, *args, **kwargs):
        self.peak = max(self.peak, float(np.max(abs(data.qfrc_applied))))
        mujoco.mj_step(model, data, *args, **kwargs)


def properties(room, config):
    rows = []
    for entry in config["instances"]:
        asset = read_asset(room_module.ROOT / entry["folder"])
        old = asset["links"][0]["name"]
        for link in asset["links"]:
            name = entry["id"] + link["name"][len(old) :]
            body = room.model.body(name)
            rotation = np.empty(9)
            mujoco.mju_quat2Mat(rotation, body.iquat)
            rotation = rotation.reshape(3, 3)
            assert np.isclose(body.mass[0], link["mass_kg"], rtol=1e-12)
            assert np.allclose(body.ipos, link["center_of_mass_m"], atol=1e-12)
            assert np.allclose(
                rotation @ np.diag(body.inertia) @ rotation.T, link["inertia_kg_m2"], atol=1e-10
            )
            rows.append(dict(body=name, mass_kg=float(body.mass[0])))
    return rows


def payload_checks(room, release):
    xml = room_module.resolve_room("bedroom", layout=room_module.LAYOUT, release=release).xml
    root = ET.fromstring(xml)
    payloads = []
    for key in (
        "nightstand-left-bottom",
        "nightstand-left-top",
        "nightstand-right-bottom",
        "nightstand-right-top",
        "desk-drawer",
        "bed-drawer-left",
        "bed-drawer-right",
    ):
        body = room.model.body(key).id
        floor = next(
            g
            for g in range(room.model.ngeom)
            if room.model.geom_bodyid[g] == body
            and (room.model.geom(g).name or "").endswith("-floor_contact_0")
        )
        pos = room.data.geom_xpos[floor].copy()
        pos[2] += room.model.geom_size[floor, 2] + 0.021
        name = "diagnostic-payload-" + key
        element = ET.SubElement(
            root.find("worldbody"), "body", name=name, pos=" ".join(map(str, pos))
        )
        ET.SubElement(element, "freejoint", name=name + "_free")
        ET.SubElement(
            element,
            "geom",
            name=name + "_geom",
            type="box",
            size=".02 .02 .02",
            mass=".25",
            friction=".65 .01 .001",
            rgba=".8 .3 .2 1",
            solref=".004 1",
            solimp=".99 .999 .0005",
        )
        payloads.append((key, name))
    loaded = object.__new__(room_module.Bedroom)
    DomesticRoom.__init__(
        loaded, "bedroom", 5101, detail_processor=lambda _: ET.tostring(root, encoding="unicode")
    )
    loaded.fixtures = copy.deepcopy(room.fixtures)
    loaded.scene_identity = dict(diagnostic="loaded furniture", base_model_sha256=room.identity)

    def supported(body):
        force = np.empty(6)
        for index, c in enumerate(loaded.data.contact):
            a, b = (int(loaded.model.geom_bodyid[g]) for g in c.geom)
            if (a == body) == (b == body):
                continue
            mujoco.mj_contactForce(loaded.model, loaded.data, index, force)
            if force[0] * c.frame[2] * (-1 if a == body else 1) > 0.1:
                return True
        return False

    rows = []
    try:
        for key, name in payloads:
            body = loaded.model.body(name).id
            before = loaded.data.xipos[body].copy()
            assert supported(body), name
            loaded.move_fixture(key, True)
            travel = float(np.linalg.norm(loaded.data.xipos[body] - before))
            joint = loaded.model.joint(key + "_joint")
            expected = 0.97 * float(joint.range[1])
            assert abs(travel - expected) < 0.02, (key, travel, expected)
            assert supported(body), name
            loaded.move_fixture(key, False)
            residual = float(np.linalg.norm(loaded.data.xipos[body] - before))
            assert residual < 0.02 and supported(body), (key, residual)
            rows.append(
                dict(
                    fixture=key,
                    payload_kg=0.25,
                    opening_travel_m=travel,
                    expected_travel_m=expected,
                    return_error_m=residual,
                    supported=True,
                )
            )
        assert not loaded.data.warning.number.any()
        assert not loaded.data.qfrc_applied.any() and not loaded.data.xfrc_applied.any()
        return dict(
            passed=True,
            rows=rows,
            scope="Separate augmented furnished model, same release plus seven 250 g free payloads. Native contact support and bounded joint forces; no object support or pose assistance.",
        )
    finally:
        loaded.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    config = room_module.read_release(args.release)
    output = room_module.ROOT / config["qualification"]
    release_sha = hashlib.sha256(args.release.read_bytes()).hexdigest()
    implementations = {
        name: hashlib.sha256(Path(room_module.__file__).with_name(name).read_bytes()).hexdigest()
        for name in room_module.IMPLEMENTATION
    }
    progress = {}
    if output.exists():
        if not args.resume:
            raise FileExistsError("Use --resume only for an unchanged diagnostic release")
        progress = json.loads((output / "progress.json").read_text())
        assert (
            progress["release_sha256"] == release_sha
            and progress["implementation_sha256"] == implementations
        )
    else:
        output.mkdir(parents=True, exist_ok=False)
    room = room_module.Bedroom(5101, release=args.release)
    print(json.dumps(dict(stage="compiled", model_sha256=room.identity)), flush=True)
    try:
        mass = properties(room, config)
        passengers = {}
        for item in room.spec["props"]:
            if item.get("gate"):
                passengers.setdefault(item["gate"], []).append(item["id"])
        if progress.get("clearance_passed"):
            clearance = json.loads((output / "clearance.json").read_text())
        else:
            clearance = inspect(
                room.model, room.data, list(room.fixtures.values()), passengers=passengers
            )
            (output / "clearance.json").write_text(json.dumps(clearance, indent=2) + "\n")
        print(
            json.dumps(dict(stage="clearance passed", configurations=clearance["configurations"])),
            flush=True,
        )
        audit = MotionAudit()
        room.mj = audit
        rows = progress.get("rows", [])
        for seed in (5101, 5113, 5129):
            if seed in {row["seed"] for row in rows}:
                continue
            room.reset(seed)
            assert all(p["supported"] for p in room.state()["assets"])
            cycles = []
            for key, spec in room.fixtures.items():
                if not spec.get("joint"):
                    continue
                audit.peak = 0.0
                room.move_fixture(key, True)
                opened = room.fraction(key)
                assert opened > 0.90, (key, opened, room.message)
                assert all(p["supported"] for p in room.state()["assets"])
                room.move_fixture(key, False)
                closed = room.fraction(key)
                assert closed < 0.04, (key, closed, room.message)
                assert audit.peak <= spec["manual_drive"]["force"] + 1e-8
                cycles.append(
                    dict(
                        fixture=key,
                        opened=opened,
                        closed=closed,
                        peak_applied_force_or_torque=audit.peak,
                    )
                )
            for key in ("wardrobe-linen", "wardrobe-jumper", "drawer-notebook"):
                gate = room.hands.container(key)
                assert room.hands.gate(key) == gate
                room.move_fixture(gate, True)
                room.hands.select(key)
                room.hands.pick()
                assert room.hands.held == key
                room.hands.release(place=True)
                assert room.hands.held is None and room.hands._supported(room.hands.bodies[key])
                room.move_fixture(gate, False)
            assert all(p["supported"] for p in room.state()["assets"])
            assert np.isfinite(room.data.qpos).all() and np.isfinite(room.data.qvel).all()
            assert not room.data.warning.number.any()
            assert not room.data.qfrc_applied.any() and not room.data.xfrc_applied.any()
            rows.append(
                dict(
                    seed=seed,
                    cycles=cycles,
                    stored_item_retrievals=3,
                    all_loose_assets_supported=True,
                    native_warnings=0,
                )
            )
            print(json.dumps(dict(stage="seed passed", seed=seed)), flush=True)
            (output / "progress.json").write_text(
                json.dumps(
                    dict(
                        release_sha256=release_sha,
                        implementation_sha256=implementations,
                        model_sha256=room.identity,
                        clearance_passed=True,
                        rows=rows,
                    ),
                    indent=2,
                )
                + "\n"
            )
        room.reset(5101)
        payloads = payload_checks(room, args.release)
        assert hashlib.sha256(args.release.read_bytes()).hexdigest() == release_sha
        assert implementations == {
            name: hashlib.sha256(
                Path(room_module.__file__).with_name(name).read_bytes()
            ).hexdigest()
            for name in room_module.IMPLEMENTATION
        }
        result = dict(
            passed=True,
            release_sha256=hashlib.sha256(args.release.read_bytes()).hexdigest(),
            model_sha256=room.identity,
            scene_identity=room.scene_identity,
            mujoco_version=mujoco.__version__,
            implementation_sha256={
                name: hashlib.sha256(
                    Path(room_module.__file__).with_name(name).read_bytes()
                ).hexdigest()
                for name in room_module.IMPLEMENTATION
            },
            asset_manifests_sha256={
                entry["folder"]: hashlib.sha256(
                    (room_module.ROOT / entry["folder"] / "manifest.json").read_bytes()
                ).hexdigest()
                for entry in config["instances"]
            },
            storage_clearance_passed=True,
            supported_assets_passed=True,
            imported_mass_com_inertia_match=True,
            mass_properties=mass,
            rows=rows,
            payload_checks_passed=True,
            robot_furniture_manipulation_qualified=False,
            textiles="rigid sleeping/loose surfaces",
            recording=False,
        )
        for name, value in [
            ("qualification.json", result),
            ("clearance.json", clearance),
            ("payloads.json", payloads),
        ]:
            (output / name).write_text(json.dumps(value, indent=2) + "\n")
        print(json.dumps(result), flush=True)
    finally:
        room.close()


if __name__ == "__main__":
    main()
