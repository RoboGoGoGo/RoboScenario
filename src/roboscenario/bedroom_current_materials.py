"""Qualification gate for the current CAD bedroom's native material upgrade."""

import copy
import hashlib
import json
from pathlib import Path

from . import furniture_room

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/bedroom-material-current.json"


def installed():
    return RELEASE.is_file()


def receipt():
    config = json.loads(RELEASE.read_text())
    if config.get("schema") != "roboscenario-bedroom-material-release-v1":
        raise ValueError("Choose a checked bedroom material release")
    for name in ("materials", "fixtures", "view", "browser", "inventory", "portable", "switches"):
        path = Path(config["evidence"][name]["path"])
        if path.is_absolute() or not (ROOT / path).resolve().is_relative_to(ROOT):
            raise ValueError("Bedroom evidence must stay inside the checkout")
        raw = (ROOT / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != config["evidence"][name]["sha256"]:
            raise ValueError("Bedroom qualification evidence changed: " + name)
        result = json.loads(raw)
        if result.get("passed") is not True:
            raise ValueError("Bedroom qualification is incomplete: " + name)
        expected = (
            config["scene_sha256"] if name == "portable" else config["candidate_scene_sha256"]
        )
        identities = (
            [row["initial"]["scene_identity"]["sha256"] for row in result["rows"]]
            if name == "materials"
            else [result.get("scene_identity", {}).get("sha256", result.get("scene_sha256"))]
        )
        if not identities or any(identity != expected for identity in identities):
            raise ValueError("Bedroom evidence names a different scene: " + name)
        for source, sha in result.get("implementation_sha256", {}).items():
            if hashlib.sha256(Path(__file__).with_name(source).read_bytes()).hexdigest() != sha:
                raise ValueError("Bedroom implementation changed: " + source)
        for source, sha in result.get("renderer_implementation_sha256", {}).items():
            if hashlib.sha256(Path(__file__).with_name(source).read_bytes()).hexdigest() != sha:
                raise ValueError("Bedroom renderer changed: " + source)
        if name == "fixtures" and len(result.get("rows", [])) != 36:
            raise ValueError("Bedroom qualification needs twelve joints across three seeds")
        if name == "materials" and len(result.get("rows", [])) != 3:
            raise ValueError("Bedroom qualification needs three material trials")
        if name == "inventory" and len(result.get("rows", [])) != 17:
            raise ValueError("Bedroom qualification needs every rigid prop")
        if name == "switches" and len(result.get("switches", [])) != 2:
            raise ValueError("Bedroom qualification needs both native light switches")
    for source, sha in config["integration_sha256"].items():
        if hashlib.sha256(Path(__file__).with_name(source).read_bytes()).hexdigest() != sha:
            raise ValueError("Bedroom integration changed: " + source)
    return config


def promotion_scene():
    """Assign current registry names without changing a native model byte."""
    from robogogogo_sdk.scenarios import component_reference

    from .bedroom_textiles import resolve_candidate
    from .material_appearance import TERRY_ROOT

    scene = resolve_candidate()
    baseline = scene.lock()["scene_sha256"]
    previous = scene.definitions[0]["id"]
    current = "roboscenario/rooms/bedroom/current"
    for definition in scene.definitions:
        if not definition["id"].startswith(previous):
            raise ValueError("Unexpected bedroom component namespace")
        definition["id"] = current + definition["id"][len(previous) :]
    scene.definitions[0]["name"] = "Current CAD bedroom with native linen and charging lead"
    surface = json.loads((TERRY_ROOT / "manifest.json").read_text())
    maps, surface_resources = {}, {}
    for name in ("manifest.json", *surface["maps"].values()):
        path = TERRY_ROOT / name
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if name != "manifest.json" and sha != surface["source_maps"][name]["sha256"]:
            raise ValueError("Bedroom textile source surface changed: " + name)
        relative = "resources/" + sha + path.suffix.lower()
        scene.paths[relative] = path
        scene.resources[relative] = dict(sha256=sha, bytes=path.stat().st_size)
        surface_resources[relative] = scene.resources[relative]
        maps[name] = relative
    linen = next(d for d in scene.definitions if d["id"].endswith("/assets/wardrobe-linen"))
    linen["resources"].update(surface_resources)
    linen["data"]["visual"]["source"] = dict(
        source=surface["source"],
        source_url=surface["source_url"],
        license=surface["license"],
        authors=surface["authors"],
        surface_manifest=maps["manifest.json"],
        maps={key: maps[name] for key, name in surface["maps"].items()},
        maps_resampled=False,
        physical_material_calibrated=False,
    )
    scene.definitions[0]["resources"] = copy.deepcopy(scene.resources)
    scene.definitions[0]["data"]["native"]["assets"] = [
        component_reference(definition) for definition in scene.definitions[1:]
    ]
    scene.provenance.update(
        qualified_candidate_scene_sha256=baseline,
        scope="CAD bedroom with native manual linen and phone/rod handling, twelve force-driven storage joints and browser controls. Other fabrics remain rigid. No inherited robot material-grasp or material calibration qualification.",
    )
    return scene


def resolve_room(*, expected_lock=None):
    config = receipt()
    scene = promotion_scene()
    if (
        scene.lock()["scene_sha256"] != config["scene_sha256"]
        or hashlib.sha256(scene.xml.encode()).hexdigest() != config["native_model_sha256"]
        or scene.provenance["qualified_candidate_scene_sha256"] != config["candidate_scene_sha256"]
    ):
        raise ValueError("Current bedroom differs from its qualified native scene")
    return scene.verify(expected_lock=expected_lock)


def available():
    try:
        resolve_room()
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def resolve_domestic(room="living-room", **kwargs):
    if room == "bedroom" and installed():
        if (
            kwargs.get("layout") != furniture_room.LAYOUT
            or kwargs.get("toys", "authored") != "authored"
            or kwargs.get("source_pillows", False)
        ):
            raise ValueError("Choose the current bedroom asset profile")
        return resolve_room(expected_lock=kwargs.get("expected_lock"))
    return furniture_room.resolve_room(room, **kwargs)


def scene_summary(scene):
    result = furniture_room.scene_summary(scene)
    if "textiles" not in scene.profile:
        return result
    result["assets"]["wardrobe-linen"] = dict(
        representation="Native deformable cotton shell",
        visual_triangles=1152,
        mass_kg=0.04352,
        source="Authored shell · attributed blue terry surface",
        material_dynamics="Bending, constrained stretch, self-contact and sliding friction",
        robot_grasp_qualified=False,
    )
    result["assets"]["bedroom-phone"]["material_dynamics"] = (
        "Rigid handset and USB connector · native elastic charging rod"
    )
    return result
