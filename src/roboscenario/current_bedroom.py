"""Current bedroom assets; archived CAD dresser-only models remain reproducible."""

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from . import cad_room
from .cad_assembly import attach_assembly, read_asset
from .domestic import DomesticRoom
from .scene_bundle import compile_native_scene

LAYOUT = cad_room.LAYOUT
ROOT = Path(__file__).resolve().parents[2]
WARDROBE = ROOT / "runs/asset-candidates/cad-wardrobe-v2"
CHECK = ROOT / "runs/current-bedroom-wardrobe-native-v1"
IMPLEMENTATION = ("current_bedroom.py", "cad_room.py", "cad_assembly.py")


def install_wardrobe(xml):
    root = ET.fromstring(xml)
    world = root.find("worldbody")
    previous = world.find("body[@name='wardrobe']")
    if previous is None:
        raise ValueError("The current bedroom needs a wardrobe placement")
    position = list(map(float, previous.get("pos").split()))
    world.remove(previous)
    fixtures = attach_assembly(root, WARDROBE, name="wardrobe", position=position)
    for fixture in fixtures:
        fixture["view"] = "wardrobe"
        if fixture["joint"]:
            fixture["manual_drive"] = dict(kp=90.0, kd=18.0, force=12.0, speed=0.5)
    return ET.tostring(root, encoding="unicode"), fixtures


def process_xml(xml):
    xml, _ = cad_room.process_xml(xml)
    return install_wardrobe(xml)[0]


def resolve_room(
    room="living-room", *, toys="authored", source_pillows=False, layout=None, expected_lock=None
):
    base = cad_room.resolve_room(room, toys=toys, source_pillows=source_pillows, layout=layout)
    if layout != LAYOUT:
        return base.verify(expected_lock=expected_lock)
    asset = read_asset(WARDROBE)
    xml, fixtures = install_wardrobe(base.xml)
    info = {
        d["id"].split("/assets/", 1)[1]: dict(
            name=d["name"],
            kind=d["data"]["kind"],
            license=d["data"]["license"],
            source=d["data"]["visual"].get("source"),
        )
        for d in base.definitions[1:]
    }
    source = dict(
        asset=asset["asset"],
        source="Parametric CAD · build123d / OpenCascade",
        license=asset["license"],
        manifest_sha256=hashlib.sha256((WARDROBE / "manifest.json").read_bytes()).hexdigest(),
        visual_triangles=sum(p["faces"] for p in asset["parts"]),
        geometry_decimated=False,
        physical_scope=asset["physics_scope"],
        file_resources={
            name: "resources/" + sha + Path(name).suffix.lower()
            for name, sha in asset["files"].items()
        },
    )
    info["wardrobe"] = dict(
        name="Framed oak and sage wardrobe",
        kind="articulated-furniture",
        source=source,
        license="Apache-2.0 AND CC-BY-4.0",
    )
    provenance = copy.deepcopy(base.provenance)
    provenance["sources"].append(source)
    provenance["cad_fixtures"].extend(fixtures)
    provenance["cad_mass_properties"].update(
        {
            link["name"]: {
                key: link[key] for key in ("mass_kg", "center_of_mass_m", "inertia_kg_m2")
            }
            for link in asset["links"]
        }
    )
    for name in IMPLEMENTATION:
        provenance["implementation_sha256"][name] = hashlib.sha256(
            Path(__file__).with_name(name).read_bytes()
        ).hexdigest()
    provenance["scope"] = (
        "CAD dresser and wardrobe; solid-derived mass properties at authored densities. Fixed carcasses, ideal guides/hinges, authored friction. Manual forces; textiles are rigid. No robot furniture manipulation qualification."
    )
    scene = compile_native_scene(
        xml,
        identity="roboscenario/rooms/bedroom/current",
        name="Willow & Linen",
        profile={**base.profile, "cad_assets": [base.profile["cad_asset"], asset["asset"]]},
        provenance=provenance,
        asset_info=info,
        extra_resources=[
            *base.paths.values(),
            WARDROBE / "manifest.json",
            *(WARDROBE / name for name in asset["files"]),
        ],
    )
    return scene.verify(expected_lock=expected_lock)


def scene_summary(scene):
    summary = cad_room.scene_summary(scene)
    if "cad-wardrobe" in scene.profile.get("cad_assets", []):
        asset = read_asset(WARDROBE)
        parts = {p["name"]: p for p in asset["parts"]}
        for link in asset["links"]:
            summary["assets"][link["name"]] = {
                **summary["assets"]["wardrobe"],
                "representation": "CAD assembly · solid mass properties",
                "visual_triangles": sum(parts[name]["faces"] for name in link["parts"]),
                "mass_kg": link["mass_kg"],
                "material_dynamics": "Rigid · authored density / hinge friction",
            }
    return summary


def available():
    try:
        read_asset(WARDROBE)
        read_asset(cad_room.FOLDER)
        result = json.loads((CHECK / "qualification.json").read_text())
        if result.get("passed") is not True or set(result["implementation_sha256"]) != set(
            IMPLEMENTATION
        ):
            return False
        for folder in (WARDROBE, cad_room.FOLDER):
            if (
                result["asset_manifests_sha256"][folder.name]
                != hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
            ):
                return False
        for name, sha in result["implementation_sha256"].items():
            if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != sha:
                return False
        return (
            result.get("door_sweep_passed") is True
            and result.get("loaded_shelves_passed") is True
            and len(result["rows"]) == 3
        )
    except (OSError, ValueError, KeyError):
        return False


def validate_live_layout(room, layout):
    if layout == LAYOUT:
        if room != "bedroom" or not available():
            raise ValueError("The checked current bedroom assets are unavailable")
    else:
        cad_room.validate_live_layout(room, layout)


class Bedroom(cad_room.CADBedroom):
    def __init__(self, seed):
        scene = resolve_room("bedroom", layout=LAYOUT)
        DomesticRoom.__init__(self, "bedroom", seed, detail_processor=process_xml)
        assert self.identity == hashlib.sha256(scene.xml.encode()).hexdigest()
        self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
        views = dict(self.spec["views"])
        for name, view in scene.provenance["layout_definition"]["cameras"].items():
            views[name] = (views[name][0], view["target_m"], *views[name][2:])
        self.spec["views"] = views
        for fixture in scene.provenance["cad_fixtures"]:
            self.fixtures[fixture["id"]].update(
                {key: value for key, value in fixture.items() if key != "name"}
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("interact", "render"), required=True)
    parser.add_argument("--seed", type=int, default=5101)
    parser.add_argument("--layout", choices=(LAYOUT,), default=LAYOUT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    room = Bedroom(args.seed)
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
                if view == "wardrobe":
                    for key in ("wardrobe-left", "wardrobe-right"):
                        room.move_fixture(key, True)
                Image.fromarray(room.image()).save(args.output / (view + ".png"))
                room.reset(args.seed)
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
