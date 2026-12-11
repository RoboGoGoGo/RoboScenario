"""Current utility-room asset composition, independent of archived task models."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from .cad_contacts import attach_assembly, read_asset
from .household_scene import scene_summary as base_summary
from .laundry_assets import STOCK
from .laundry_detail import SOURCE_BASKET, SOURCE_BOTTLES
from .room_detail import ROOT as ASSETS
from .room_layout import laundry_scene_xml
from .scene_bundle import compile_native_scene, verify_manifest

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/laundry-current.json"
IMPLEMENTATION = (
    "laundry_current.py",
    "laundry_runtime.py",
    "cad_contacts.py",
    "cad_assembly.py",
    "laundry.py",
    "laundry_hands.py",
    "laundry_cloth.py",
    "laundry_textile_hands.py",
    "laundry_furniture.py",
    "kitchen_hands.py",
    "laundry_model.py",
    "laundry_assets.py",
    "laundry_detail.py",
    "laundry_furnishings.py",
    "room_layout.py",
    "material_appearance.py",
    "deformable_asset_components.py",
)


def read_release(path=None):
    config = json.loads(Path(path or RELEASE).read_text())
    if config.get("schema") != "roboscenario-laundry-release-v1":
        raise ValueError("Choose a checked current laundry release")
    for entry in [*config["appliances"], *config.get("furniture", [])]:
        folder = Path(entry["folder"])
        if (
            folder.is_absolute()
            or ".." in folder.parts
            or not (ROOT / folder).resolve().is_relative_to(ROOT)
        ):
            raise ValueError("Appliance sources must stay within the checkout")
    return config


def compose(config):
    root = ET.fromstring(laundry_scene_xml("rover"))
    world = root.find("worldbody")
    fixtures = []
    for entry in config["appliances"]:
        old = world.find("body[@name='" + entry["id"] + "']")
        if old is None:
            raise ValueError("Missing appliance placement")
        world.remove(old)
        attached = attach_assembly(
            root, ROOT / entry["folder"], name=entry["id"], position=entry["position_m"]
        )
        for before, after in entry["joint_aliases"].items():
            joint = root.find(".//joint[@name='" + before + "']")
            joint.set("name", after)
        for before, after in entry["body_aliases"].items():
            root.find(".//body[@name='" + before + "']").set("name", after)
        joint = root.find(".//joint[@name='" + entry["id"] + "_drum']")
        joint.set("limited", "false")
        actuators = root.find("actuator")
        if actuators is None:
            actuators = ET.SubElement(root, "actuator")
        ET.SubElement(
            actuators,
            "motor",
            name=entry["id"] + "_drum_motor",
            joint=entry["id"] + "_drum",
            gear="1",
            ctrllimited="true",
            ctrlrange="-3 3",
            forcelimited="true",
            forcerange="-3 3",
        )
        for fixture in attached:
            fixture["view"] = "transfer"
        fixtures.extend(attached)
    option = root.find("option")
    option.set("timestep", ".001")
    option.set("integrator", "discrete")
    option.set("iterations", "150")
    option.set("jacobian", "sparse")
    from .laundry_cloth import install
    from .laundry_furniture import install as furniture

    fixtures.extend(furniture(root, config, ROOT))
    install(root, config)
    return ET.tostring(root, encoding="unicode"), fixtures


def resolve_room(*, release=None):
    config = read_release(release)
    xml, fixtures = compose(config)
    info = {row[0]: dict(name=row[1], kind=row[3]) for row in STOCK}
    sources, resources = [], []
    for entry in [*config["appliances"], *config.get("furniture", [])]:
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
            name=entry["id"].title(),
            kind="articulated-appliance",
            source=source,
            license=asset["license"],
        )
        sources.append(source)
        resources.extend([folder / "manifest.json", *(folder / name for name in asset["files"])])
    for body, slug, *_ in (SOURCE_BASKET, *SOURCE_BOTTLES):
        folder = ASSETS / slug
        asset = verify_manifest(folder)
        info[body]["source"] = dict(
            source=asset.get("source"),
            asset=asset["asset"],
            visual_triangles=sum(p.get("faces", 0) for p in asset["parts"]),
            geometry_decimated=asset.get("geometry_decimated"),
            license=asset.get("license"),
            file_resources={
                name: "resources/" + sha + Path(name).suffix.lower()
                for name, sha in asset["files"].items()
            },
        )
        info[body]["license"] = asset.get("license")
        resources.extend([folder / "manifest.json", *(folder / name for name in asset["files"])])
    provenance = dict(
        sources=sources,
        cad_fixtures=fixtures,
        release=config,
        release_sha256=hashlib.sha256(Path(release or RELEASE).read_bytes()).hexdigest(),
        implementation_sha256={
            name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in IMPLEMENTATION
        },
        scope="Bounded native door and drum controls, door interlock, rigid contact and a native towel shell with manual hem forces. Passive textile contact approximates stiction; material properties are authored. No robot textile grasp, water, heating or wash-performance qualification.",
        recording=False,
    )
    scene = compile_native_scene(
        xml,
        identity="roboscenario/rooms/laundry/current",
        name="Linen & Clay",
        profile=dict(
            room="laundry",
            layout="rover",
            cad_assets=[source["asset"] for source in sources],
            native_backend=config["native_backend"],
        ),
        provenance=provenance,
        asset_info=info,
        extra_resources=resources,
    )
    from .deformable_asset_components import complete_deformable_assets

    complete_deformable_assets(scene)
    return scene


def scene_summary(scene):
    summary = base_summary(scene)
    for entry in [
        *scene.provenance["release"]["appliances"],
        *scene.provenance["release"].get("furniture", []),
    ]:
        asset = read_asset(ROOT / entry["folder"])
        original = asset["links"][0]["name"]
        parts = {p["name"]: p for p in asset["parts"]}
        for link in asset["links"]:
            name = entry["id"] + link["name"][len(original) :]
            alias = entry["body_aliases"].get(name, name)
            summary["assets"][alias] = {
                **summary["assets"][entry["id"]],
                "representation": "CAD assembly · independent native links",
                "visual_triangles": sum(parts[p]["faces"] for p in link["parts"]),
                "mass_kg": link["mass_kg"],
                "material_dynamics": "Rigid · native motor / hinge dynamics",
            }
    for entry in scene.provenance["release"].get("cloth", []):
        summary["assets"][entry["id"]] = dict(
            representation="Native deformable textile shell",
            visual_triangles=2 * (entry.get("grid", 25) - 1) ** 2,
            mass_kg=entry["mass_kg"],
            source="Authored shell · attributed terry surface",
            material_dynamics="Bending, constrained stretch, self-contact and regularized sliding friction",
            robot_grasp_qualified=False,
        )
    for name in ("washer", "dryer"):
        summary["assets"][name + "-drum"] = dict(summary["assets"][name + "_drum"])
    for public, native in dict(
        storage="wall_storage",
        folding="folding_unit",
        sink="utility_sink",
        **{
            "sink-door": "sink_cabinet_door",
            "drawer-top": "drawer_top",
            "drawer-middle": "drawer_middle",
            "drawer-bottom": "drawer_bottom",
        },
    ).items():
        if native in summary["assets"]:
            summary["assets"][public] = dict(summary["assets"][native])
    return summary


def available():
    try:
        config = read_release()
        result = json.loads((ROOT / config["qualification"] / "qualification.json").read_text())
        if (
            result.get("passed") is not True
            or result["release_sha256"] != hashlib.sha256(RELEASE.read_bytes()).hexdigest()
        ):
            return False
        for name, sha in result["implementation_sha256"].items():
            if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != sha:
                return False
        for entry in [*config["appliances"], *config.get("furniture", [])]:
            folder = ROOT / entry["folder"]
            read_asset(folder)
            if (
                hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
                != result["asset_manifests_sha256"][entry["folder"]]
            ):
                return False
        return (
            result.get("door_interlock_passed") is True
            and result.get("native_drum_contact_passed") is True
            and (not config.get("cloth") or result.get("native_textile_handling_passed") is True)
            and len(result["rows"]) == 3
            and result.get("scene_sha256") == resolve_room().lock()["scene_sha256"]
        )
    except (OSError, ValueError, KeyError):
        return False
