"""An explicit furnished-room variant using a separately checked source mechanism.

Base room profiles and their identities remain unchanged. The extra cabinet is
one existing-SDK asset component with its original visual parts and articulation.
Room interaction checks are separate from standalone mechanism checks.
"""

import copy
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from . import household_scene
from .scene_bundle import compile_native_scene, verify_manifest
from .storage_mechanism import attach_storage, numbers

LAYOUT = "rover-source-storage"
NAME = "source-cabinet"
SLUG = "painted_wooden_cabinet"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "runs/asset-candidates/storage-mechanisms-v2" / SLUG
MECHANISM_CHECK = ROOT / "runs/asset-candidates/painted-storage-mechanism-check-v1"
ROOM_CHECK = ROOT / "runs/living-room-source-storage-manual-v4"
VIEW = dict(position_m=[-0.6, -1.2, 2.2], target_m=[-2.8, -0.4, 0.65], fovy_deg=74)


def split_layout(room, layout):
    if layout == LAYOUT:
        if room != "living-room":
            raise ValueError("The source cabinet layout requires the living room")
        return "rover", True
    if layout not in (None, "rover"):
        raise ValueError("Choose a supported room layout")
    return layout, False


def verify_source():
    manifest = verify_manifest(FOLDER)
    receipt = json.loads((MECHANISM_CHECK / "qualification.json").read_text())
    if (
        receipt.get("passed") is not True
        or receipt.get("source_manifest_sha256")
        != hashlib.sha256((FOLDER / "manifest.json").read_bytes()).hexdigest()
    ):
        raise ValueError("The source storage mechanism does not match its native checks")
    implementation = Path(__file__).with_name("storage_mechanism.py")
    if (
        hashlib.sha256(implementation.read_bytes()).hexdigest()
        != receipt["files"]["storage_mechanism.py"]
    ):
        raise ValueError("Source storage instancing changed; repeat the mechanism checks")
    for filename in ("empty-mechanism.json", "loaded-drawers.json", "visual-parity.json"):
        content = (MECHANISM_CHECK / filename).read_bytes()
        if (
            hashlib.sha256(content).hexdigest() != receipt["files"][filename]
            or json.loads(content).get("passed") is not True
        ):
            raise ValueError("The source storage checks are incomplete or changed")
    return manifest


def _install(root):
    verify_source()
    fixtures = attach_storage(
        root,
        SLUG,
        name=NAME,
        position=[-3.0, -1.5, 0],
        yaw=90.0,
        view="storage",
        folder=FOLDER,
        contact_clearance=0.0015,
    )
    for fixture in fixtures:
        if fixture.get("joint"):
            slide = fixture["operation"] == "slide"
            fixture["manual_drive"] = dict(
                kp=800.0 if slide else 40.0,
                kd=50.0 if slide else 8.0,
                force=40.0 if slide else 8.0,
                speed=0.08 if slide else 0.6,
            )
    camera = root.find("./worldbody/camera[@name='storage']")
    if camera is not None:
        eye, target = np.array(VIEW["position_m"]), np.array(VIEW["target_m"])
        z = eye - target
        z /= np.linalg.norm(z)
        x = np.cross([0, 0, 1], z)
        x /= np.linalg.norm(x)
        camera.set("pos", numbers(eye))
        camera.set("xyaxes", numbers([*x, *np.cross(z, x)]))
        camera.set("fovy", str(VIEW["fovy_deg"]))
    return fixtures


def fixture_metadata():
    root = ET.fromstring('<mujoco><compiler angle="radian"/><asset/><worldbody/></mujoco>')
    return _install(root)


def process_room_xml(xml, profile):
    profile = dict(profile)
    storage = profile.pop("storage", None)
    result = household_scene.process_room_xml(xml, profile)
    if storage is None:
        return result
    if storage != SLUG or profile["room"] != "living-room" or profile.get("layout") != "rover":
        raise ValueError("Choose the explicit rover source-cabinet profile")
    root = ET.fromstring(result)
    _install(root)
    return ET.tostring(root, encoding="unicode")


def resolve_room(
    room="living-room", *, toys="authored", source_pillows=False, layout=None, expected_lock=None
):
    base_layout, extra = split_layout(room, layout)
    if not extra:
        return household_scene.resolve_room(
            room,
            toys=toys,
            source_pillows=source_pillows,
            layout=base_layout,
            expected_lock=expected_lock,
        )
    base = household_scene.resolve_room(
        room, toys=toys, source_pillows=source_pillows, layout=base_layout
    )
    root = ET.fromstring(base.xml)
    fixtures = _install(root)
    manifest = verify_source()
    source = dict(
        asset=manifest["asset"],
        source=manifest.get("source"),
        source_url=manifest.get("source_url"),
        license=manifest.get("license"),
        authors=manifest.get("authors"),
        manifest_sha256=hashlib.sha256((FOLDER / "manifest.json").read_bytes()).hexdigest(),
        geometry_decimated=manifest.get("geometry_decimated"),
        visual_triangles=sum(p["faces"] for p in manifest["parts"]),
        physical_scope="Authored rigid storage mechanism; manual native checks only; no robot manipulation qualification",
        file_resources={
            name: "resources/" + sha + Path(name).suffix.lower()
            for name, sha in manifest["files"].items()
        },
    )
    info = {}
    for definition in base.definitions[1:]:
        body = definition["id"].split("/assets/", 1)[1]
        visual = definition["data"]["visual"]
        info[body] = dict(
            name=definition["name"],
            kind=definition["data"]["kind"],
            source=visual.get("source"),
            license=definition["data"]["license"],
        )
    info[NAME] = dict(source=source, license=source["license"])
    provenance = copy.deepcopy(base.provenance)
    provenance["sources"].append(source)
    provenance["storage_fixtures"] = fixtures
    provenance["storage_placement"] = dict(
        position_m=[-3.0, -1.5, 0], yaw_deg=90.0, contact_clearance_m=0.0015
    )
    provenance["layout_definition"]["cameras"]["storage"] = copy.deepcopy(VIEW)
    for name in ("storage_scene.py", "storage_mechanism.py"):
        provenance["implementation_sha256"][name] = hashlib.sha256(
            Path(__file__).with_name(name).read_bytes()
        ).hexdigest()
    provenance["scope"] = (
        "Explicit larger room with checked source storage mechanism; native room and robot qualification are separate"
    )
    scene = compile_native_scene(
        ET.tostring(root, encoding="unicode"),
        identity="roboscenario/rooms/living-room/"
        + toys
        + "-source-cabinet"
        + ("-source-pillows" if source_pillows else ""),
        name="Oak & Ember · source cabinet",
        profile={**base.profile, "storage": SLUG},
        provenance=provenance,
        asset_info=info,
        extra_resources=[
            *base.paths.values(),
            FOLDER / "manifest.json",
            *(FOLDER / name for name in manifest["files"]),
        ],
    )
    scene.verify(expected_lock=expected_lock)
    return scene


def available():
    try:
        verify_source()
        receipt = json.loads((ROOM_CHECK / "qualification.json").read_text())
        if receipt.get("passed") is not True or receipt.get("layout") != LAYOUT:
            return False
        implementation = receipt["implementation_sha256"]
        if (
            not {"storage_scene.py", "storage_mechanism.py", "domestic.py", "storage_clearance.py"}
            <= implementation.keys()
        ):
            return False
        rows = [r for r in receipt["manual_rooms"] if r["room"] == "living-room"]
        covered = {
            (r["scene_identity"]["profile"]["toys"], r["seed"])
            for r in rows
            if r.get("all_props_supported")
            and r["scene_identity"]["profile"].get("storage") == SLUG
            and all(f["opened"] > 0.9 and f["closed"] < 0.05 for f in r["fixtures"])
        }
        if covered != {
            (toys, seed)
            for toys in ("authored", "scanned")
            for seed in household_scene.ROOMS["living-room"]["seeds"]
        }:
            return False
        if len(receipt.get("storage_clearance", [])) != 2 or not all(
            c.get("passed") is True for c in receipt["storage_clearance"]
        ):
            return False
        checks = receipt["checks"]
        if "loaded-drawers.json" not in checks:
            return False
        for name, sha in checks.items():
            path = ROOM_CHECK / name
            if (
                path.is_symlink()
                or hashlib.sha256(path.read_bytes()).hexdigest() != sha
                or json.loads(path.read_text()).get("passed") is not True
            ):
                return False
        for name in receipt["implementation_sha256"]:
            if (
                hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                != receipt["implementation_sha256"][name]
            ):
                return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def validate_live_layout(room, layout):
    _, extra = split_layout(room, layout)
    if extra and not available():
        raise ValueError("The checked local source-cabinet room profile is unavailable")


def layout_choices(room):
    choices = [
        dict(id="rover", name="Rover · spacious"),
        dict(id="original", name="Original layout"),
    ]
    if room == "living-room" and available():
        choices.insert(1, dict(id=LAYOUT, name="Rover · source cabinet"))
    return choices


def scene_summary(scene):
    summary = household_scene.scene_summary(scene)
    if scene.profile.get("storage"):
        manifest = verify_source()
        parts = {p["mesh"]: p for p in manifest["parts"]}
        for link in manifest["links"]:
            if link["joint"]:
                summary["assets"][NAME + "-" + link["id"]] = {
                    **summary["assets"][NAME],
                    "visual_triangles": parts[link["part"]]["faces"],
                    "representation": "Source mesh · articulated rigid contacts",
                }
    return summary
