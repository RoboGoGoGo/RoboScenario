"""Compose the single current bedroom from a checked furniture release manifest."""

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from . import storage_scene
from .cad_contacts import attach_assembly, read_asset
from .domestic import DomesticRoom
from .domestic_model import build
from .room_detail import detailed_room_xml
from .room_layout import apply_layout
from .scene_bundle import compile_native_scene

ROOT = Path(__file__).resolve().parents[2]
LAYOUT = "rover-cad-dresser"
RELEASE = Path(__file__).with_name("assets") / "room_detail/bedroom-current.json"
IMPLEMENTATION = (
    "furniture_room.py",
    "furniture_clearance.py",
    "cad_assembly.py",
    "cad_contacts.py",
    "domestic.py",
)


def read_release(path=None):
    path = Path(path or RELEASE)
    value = json.loads(path.read_text())
    if value.get("schema") != "roboscenario-furniture-release-v1" or value.get("room") != "bedroom":
        raise ValueError("Choose a checked bedroom furniture release")
    ids = [entry["id"] for entry in value["instances"]]
    if len(ids) != len(set(ids)) or set(ids) != {
        "bed",
        "dresser",
        "wardrobe",
        "desk",
        "nightstand-left",
        "nightstand-right",
    }:
        raise ValueError("Current furniture needs one instance of each bedroom fixture")
    for entry in value["instances"]:
        folder = Path(entry["folder"])
        if (
            folder.is_absolute()
            or ".." in folder.parts
            or not (ROOT / folder).resolve().is_relative_to(ROOT)
        ):
            raise ValueError("Furniture resources must stay inside the checkout")
    return value


def process_xml(xml, release=None):
    config = read_release(release)
    root = ET.fromstring(xml)
    world = root.find("worldbody")
    fixtures = []
    for entry in config["instances"]:
        old = world.find("body[@name='" + entry["id"] + "']")
        if old is None:
            raise ValueError("Missing furniture placement: " + entry["id"])
        retained = [
            copy.deepcopy(g)
            for g in old
            if g.tag == "geom"
            and any(
                g.get("name", "").startswith(prefix)
                for prefix in entry.get("retain_geom_prefixes", [])
            )
        ]
        position = list(map(float, old.get("pos").split()))
        world.remove(old)
        added = attach_assembly(root, ROOT / entry["folder"], name=entry["id"], position=position)
        body = world.find("body[@name='" + entry["id"] + "']")
        body.extend(retained)
        for fixture in added:
            fixture["view"] = entry["view"]
            if fixture["joint"]:
                joint = root.find(".//joint[@name='" + fixture["joint"] + "']")
                slide = joint.get("type") == "slide"
                fixture["manual_drive"] = dict(
                    kp=600.0 if slide else 90.0,
                    kd=60.0 if slide else 18.0,
                    force=60.0 if slide else 12.0,
                    speed=0.08 if slide else 0.5,
                )
        fixtures.extend(added)
    for name, offset in config.get("object_offsets_m", {}).items():
        body = world.find("body[@name='" + name + "']")
        if body is None or len(offset) != 3:
            raise ValueError("Missing furniture-associated object: " + name)
        body.set(
            "pos",
            " ".join(
                format(float(a) + float(b), ".17g") for a, b in zip(body.get("pos").split(), offset)
            ),
        )
    xml, _ = apply_layout(ET.tostring(root, encoding="unicode"), "bedroom", "rover")
    return xml, fixtures


def resolve_room(
    room="living-room",
    *,
    toys="authored",
    source_pillows=False,
    layout=None,
    expected_lock=None,
    release=None,
):
    if layout != LAYOUT:
        return storage_scene.resolve_room(
            room,
            toys=toys,
            source_pillows=source_pillows,
            layout=layout,
            expected_lock=expected_lock,
        )
    if room != "bedroom" or toys != "authored" or source_pillows:
        raise ValueError("Current bedroom furniture requires the bedroom asset profile")
    config = read_release(release)
    base = storage_scene.resolve_room("bedroom", layout="rover")
    xml, fixtures = process_xml(detailed_room_xml(build("bedroom")[0], "bedroom"), release)
    info = {
        d["id"].split("/assets/", 1)[1]: dict(
            name=d["name"],
            kind=d["data"]["kind"],
            license=d["data"]["license"],
            source=d["data"]["visual"].get("source"),
        )
        for d in base.definitions[1:]
    }
    provenance = copy.deepcopy(base.provenance)
    provenance["cad_fixtures"], provenance["cad_instances"] = fixtures, config["instances"]
    provenance["furniture_release"] = config
    provenance["furniture_release_sha256"] = hashlib.sha256(
        Path(release or RELEASE).read_bytes()
    ).hexdigest()
    resources = list(base.paths.values())
    ids = []
    for entry in config["instances"]:
        folder = ROOT / entry["folder"]
        asset = read_asset(folder)
        source = dict(
            asset=asset["asset"],
            source="Parametric CAD · build123d / OpenCascade",
            license=asset["license"],
            manifest_sha256=hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
            visual_triangles=sum(p["faces"] for p in asset["parts"]),
            geometry_decimated=False,
            physical_scope=asset["physics_scope"],
            file_resources={
                name: "resources/" + sha + Path(name).suffix.lower()
                for name, sha in asset["files"].items()
            },
        )
        info[entry["id"]] = dict(
            name=entry.get("name", entry["id"].replace("-", " ").title()),
            kind="articulated-furniture"
            if any(link["joint"] for link in asset["links"])
            else "furniture",
            license="Apache-2.0 AND CC-BY-4.0",
            source=source,
        )
        provenance["sources"].append(source)
        resources.extend([folder / "manifest.json", *(folder / name for name in asset["files"])])
        if asset["asset"] not in ids:
            ids.append(asset["asset"])
    for name in IMPLEMENTATION:
        provenance["implementation_sha256"][name] = hashlib.sha256(
            Path(__file__).with_name(name).read_bytes()
        ).hexdigest()
    provenance["scope"] = (
        "CAD furniture and native bounded drawer/door forces. Authored densities, friction and ideal guides/hinges; fixed frames. Sleeping/textile surfaces are rigid until a separate material qualification. No robot furniture manipulation claim."
    )
    scene = compile_native_scene(
        xml,
        identity="roboscenario/rooms/bedroom/current",
        name="Willow & Linen",
        profile={**base.profile, "layout": LAYOUT, "cad_assets": ids},
        provenance=provenance,
        asset_info=info,
        extra_resources=resources,
    )
    return scene.verify(expected_lock=expected_lock)


def scene_summary(scene):
    summary = storage_scene.scene_summary(scene)
    for entry in scene.provenance.get("cad_instances", []):
        asset = read_asset(ROOT / entry["folder"])
        original = asset["links"][0]["name"]
        parts = {p["name"]: p for p in asset["parts"]}
        for link in asset["links"]:
            name = entry["id"] + link["name"][len(original) :]
            summary["assets"][name] = {
                **summary["assets"][entry["id"]],
                "representation": "CAD assembly · solid mass properties",
                "visual_triangles": sum(parts[p]["faces"] for p in link["parts"]),
                "mass_kg": link["mass_kg"],
                "material_dynamics": "Rigid · authored material / joint dynamics",
            }
    return summary


def available():
    try:
        config = read_release()
        result = json.loads((ROOT / config["qualification"] / "qualification.json").read_text())
        if (
            result.get("passed") is not True
            or result["release_sha256"] != hashlib.sha256(RELEASE.read_bytes()).hexdigest()
            or set(result["implementation_sha256"]) != set(IMPLEMENTATION)
        ):
            return False
        for name, sha in result["implementation_sha256"].items():
            if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != sha:
                return False
        for entry in config["instances"]:
            folder = ROOT / entry["folder"]
            read_asset(folder)
            if (
                hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
                != result["asset_manifests_sha256"][entry["folder"]]
            ):
                return False
        return (
            result.get("storage_clearance_passed") is True
            and result.get("supported_assets_passed") is True
            and len(result["rows"]) == 3
        )
    except (OSError, ValueError, KeyError):
        return False


def validate_live_layout(room, layout):
    if layout == LAYOUT:
        if room != "bedroom" or not available():
            raise ValueError("The checked current bedroom furniture is unavailable")
    else:
        storage_scene.validate_live_layout(room, layout)


class Bedroom(DomesticRoom):
    def __init__(self, seed, *, release=None):
        scene = resolve_room("bedroom", layout=LAYOUT, release=release)
        super().__init__("bedroom", seed, detail_processor=lambda xml: process_xml(xml, release)[0])
        assert self.identity == hashlib.sha256(scene.xml.encode()).hexdigest()
        self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
        for name, view in scene.provenance["layout_definition"]["cameras"].items():
            self.spec["views"][name] = (
                self.spec["views"][name][0],
                view["target_m"],
                *self.spec["views"][name][2:],
            )
        for fixture in scene.provenance["cad_fixtures"]:
            self.fixtures[fixture["id"]] = {**self.fixtures.get(fixture["id"], {}), **fixture}

    def move_fixture(self, key, opened):
        super().move_fixture(key, opened)
        if key in self.fixtures and self.fixtures[key].get("joint"):
            fraction = self.fraction(key)
            reached = fraction > 0.90 if opened else fraction < 0.04
            if not reached:
                self.message = f"Stopped at {fraction:.0%} open. Clear the opening and try again."

    def state(self):
        return {**super().state(), "recording": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("interact", "render"), required=True)
    parser.add_argument("--seed", type=int, default=5101)
    parser.add_argument("--layout", choices=(LAYOUT,), default=LAYOUT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--release", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    room = Bedroom(args.seed, release=args.release)
    try:
        if args.mode == "interact":
            for line in sys.stdin:
                try:
                    reply = room.command(json.loads(line))
                except (ValueError, KeyError, TypeError) as error:
                    reply = dict(error=str(error))
                print(json.dumps(reply, allow_nan=False), flush=True)
        else:
            from PIL import Image

            if args.output is None:
                parser.error("--output is required")
            args.output.mkdir(parents=True, exist_ok=False)
            for view in room.spec["views"]:
                room.view, room.orbit = view, None
                Image.fromarray(room.image()).save(args.output / (view + ".png"))
            (args.output / "summary.json").write_text(
                json.dumps(
                    dict(
                        passed=True,
                        model_sha256=room.identity,
                        views=list(room.spec["views"]),
                        recording=False,
                    ),
                    indent=2,
                )
                + "\n"
            )
    finally:
        room.close()


if __name__ == "__main__":
    main()
