"""CAD dresser composition and its isolated native bedroom profile."""

import argparse
import copy
import hashlib
import json
import math
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from . import storage_scene
from .cad_assembly import attach_assembly, read_asset
from .domestic import DomesticRoom
from .domestic_model import build
from .room_detail import detailed_room_xml
from .room_layout import apply_layout
from .scene_bundle import compile_native_scene

LAYOUT = "rover-cad-dresser"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "runs/asset-candidates/cad-dresser-v3"
CHECK = ROOT / "runs/cad-bedroom-native-v1"


def process_xml(xml):
    root = ET.fromstring(xml)
    world = root.find("worldbody")
    old = world.find("body[@name='dresser']")
    if old is None:
        raise ValueError("The CAD dresser needs the bedroom dresser placement")
    position = list(map(float, old.get("pos").split()))
    world.remove(old)
    fixtures = attach_assembly(root, FOLDER, name="dresser", position=position)
    xml, _ = apply_layout(ET.tostring(root, encoding="unicode"), "bedroom", "rover")
    return xml, fixtures


def resolve_room(
    room="living-room", *, toys="authored", source_pillows=False, layout=None, expected_lock=None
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
        raise ValueError("Choose the authored bedroom CAD dresser profile")
    base = storage_scene.resolve_room("bedroom", layout="rover")
    asset = read_asset(FOLDER)
    xml, fixtures = process_xml(detailed_room_xml(build("bedroom")[0], "bedroom"))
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
        manifest_sha256=hashlib.sha256((FOLDER / "manifest.json").read_bytes()).hexdigest(),
        visual_triangles=sum(p["faces"] for p in asset["parts"]),
        geometry_decimated=False,
        physical_scope=asset["physics_scope"],
        file_resources={
            n: "resources/" + s + Path(n).suffix.lower() for n, s in asset["files"].items()
        },
    )
    info["dresser"] = dict(
        name="CAD oak dresser",
        kind="articulated-furniture",
        source=source,
        license="Apache-2.0 AND CC-BY-4.0",
    )
    provenance = copy.deepcopy(base.provenance)
    provenance["sources"].append(source)
    provenance["cad_fixtures"] = fixtures
    provenance["cad_mass_properties"] = {
        link["name"]: {k: link[k] for k in ["mass_kg", "center_of_mass_m", "inertia_kg_m2"]}
        for link in asset["links"]
    }
    for name in ["cad_room.py", "cad_assembly.py"]:
        provenance["implementation_sha256"][name] = hashlib.sha256(
            Path(__file__).with_name(name).read_bytes()
        ).hexdigest()
    provenance["scope"] = (
        "CAD solid mass properties from authored densities; fixed furniture with ideal prismatic guides. Manual interaction checks; no robot manipulation qualification."
    )
    scene = compile_native_scene(
        xml,
        identity="roboscenario/rooms/bedroom/rover-cad-dresser",
        name="Birch & Linen · CAD dresser",
        profile={**base.profile, "layout": LAYOUT, "cad_asset": asset["asset"]},
        provenance=provenance,
        asset_info=info,
        extra_resources=[
            *base.paths.values(),
            FOLDER / "manifest.json",
            *(FOLDER / n for n in asset["files"]),
        ],
    )
    scene.verify(expected_lock=expected_lock)
    return scene


def scene_summary(scene):
    summary = storage_scene.scene_summary(scene)
    if scene.profile.get("cad_asset"):
        asset = read_asset(FOLDER)
        parts = {p["name"]: p for p in asset["parts"]}
        for link in asset["links"]:
            summary["assets"][link["name"]] = {
                **summary["assets"]["dresser"],
                "visual_triangles": sum(parts[p]["faces"] for p in link["parts"]),
                "representation": "CAD assembly · solid mass properties",
                "mass_kg": link["mass_kg"],
                "material_dynamics": "Rigid · authored density / joint friction",
            }
    return summary


def available():
    try:
        asset = read_asset(FOLDER)
        result = json.loads((CHECK / "qualification.json").read_text())
        if (
            result.get("passed") is not True
            or result.get("asset_manifest_sha256")
            != hashlib.sha256((FOLDER / "manifest.json").read_bytes()).hexdigest()
        ):
            return False
        for name, sha in result["implementation_sha256"].items():
            if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != sha:
                return False
        return len(asset["links"]) == 4
    except (OSError, ValueError, KeyError):
        return False


def validate_live_layout(room, layout):
    if layout == LAYOUT:
        if room != "bedroom" or not available():
            raise ValueError("The checked local CAD bedroom profile is unavailable")
    else:
        storage_scene.validate_live_layout(room, layout)


def layout_choices(room):
    choices = storage_scene.layout_choices(room)
    if room == "bedroom" and available():
        choices.insert(1, dict(id=LAYOUT, name="CAD oak dresser"))
    return choices


class CADBedroom(DomesticRoom):
    def __init__(self, seed):
        scene = resolve_room("bedroom", layout=LAYOUT)
        super().__init__("bedroom", seed, detail_processor=lambda xml: process_xml(xml)[0])
        assert self.identity == hashlib.sha256(scene.xml.encode()).hexdigest()
        self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
        views = dict(self.spec["views"])
        for name, view in scene.provenance["layout_definition"]["cameras"].items():
            views[name] = (views[name][0], view["target_m"], *views[name][2:])
        self.spec["views"] = views
        for fixture in scene.provenance["cad_fixtures"]:
            if fixture["id"] in self.fixtures:
                self.fixtures[fixture["id"]].update(
                    {k: v for k, v in fixture.items() if k != "name"}
                )

    def move_fixture(self, key, opened):
        if key not in ("dresser-top", "dresser-middle", "dresser-bottom"):
            return super().move_fixture(key, opened)
        if self.hands.held:
            raise ValueError("Place or drop the held asset first")
        joint = self.model.joint(key + "_joint")
        q, dof = int(joint.qposadr[0]), int(joint.dofadr[0])
        target = float(joint.range[1]) * 0.97 if opened else 0.0
        setpoint = float(self.data.qpos[q])
        step = 0.08 * self.model.opt.timestep
        try:
            for _ in range(
                math.ceil((abs(target - setpoint) / 0.08 + 3) / self.model.opt.timestep)
            ):
                setpoint += float(self.np.clip(target - setpoint, -step, step))
                if abs(target - self.data.qpos[q]) < 0.0025 and abs(self.data.qvel[dof]) < 0.01:
                    break
                self.data.qfrc_applied[dof] = self.np.clip(
                    600 * (setpoint - self.data.qpos[q]) - 60 * self.data.qvel[dof], -60, 60
                )
                self.mj.mj_step(self.model, self.data)
        finally:
            self.data.qfrc_applied[dof] = 0
            self.mj.mj_forward(self.model, self.data)
        self.message = self.fixtures[key]["name"] + (" opened." if opened else " closed.")

    def state(self):
        return {**super().state(), "recording": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("interact", "render"), required=True)
    parser.add_argument("--seed", type=int, default=5101)
    parser.add_argument("--layout", choices=(LAYOUT,), default=LAYOUT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    room = CADBedroom(args.seed)
    try:
        if args.mode == "interact":
            for line in sys.stdin:
                try:
                    reply = room.command(json.loads(line))
                except (ValueError, KeyError, TypeError) as error:
                    reply = {"error": str(error)}
                print(json.dumps(reply, allow_nan=False), flush=True)
        else:
            from PIL import Image

            if args.output is None:
                parser.error("--output is required")
            args.output.mkdir(parents=True, exist_ok=False)
            for view in room.spec["views"]:
                room.view = view
                room.orbit = None
                if view == "dresser":
                    for name in ("dresser-top", "dresser-middle", "dresser-bottom"):
                        room.move_fixture(name, True)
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
