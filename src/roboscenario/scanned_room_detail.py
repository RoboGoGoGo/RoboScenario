"""Original scanned-toy room candidate for native rover qualification."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from .room_detail import detailed_room_xml, import_detail_assets

SCANNED_TOYS = (
    ("toy-car", "BABY_CAR", 1.0, "1 0 0 0"),
    ("toy-train", "CAR_CARRIER_TRAIN", 1.0, "1 0 0 0"),
    ("robot-toy", "BUILD_A_ROBOT", 1.0, "1 0 0 0"),
    ("teddy", "Lovable_Huggable_Cuddly_Boutique_Teddy_Bear_Beige", 1.0, "1 0 0 0"),
)
SCANNED_GRASP_TOYS = ("toy-car", "toy-train", "robot-toy")


def candidate_asset_root():
    return Path(__file__).resolve().parents[2] / "runs/asset-candidates/scanned-room-toys-source-v2"


def scanned_toy_profile_available():
    """Offer this local candidate only after its separate rover contact check."""
    receipt = (
        candidate_asset_root().parents[1] / "scanned-toy-rover-rigid-contact-v3/qualification.json"
    )
    try:
        qualification = json.loads(receipt.read_text())
        if qualification.get("passed") is not True:
            return False
        for relative in (
            "scanned-toy-force-hold-v5/qualification.json",
            "scanned-wooden-robot-rover-route-contact-v1/qualification.json",
        ):
            if (
                json.loads((candidate_asset_root().parents[1] / relative).read_text()).get("passed")
                is not True
            ):
                return False
        for _, slug, _, _ in SCANNED_TOYS:
            folder = candidate_asset_root() / slug
            content = (folder / "manifest.json").read_bytes()
            if hashlib.sha256(content).hexdigest() != qualification["asset_manifest_sha256"][slug]:
                return False
            manifest = json.loads(content)
            if manifest.get("texture_size") != [4096, 4096]:
                return False
            if not all((folder / name).is_file() for name in manifest["files"]):
                return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def verify_scanned_toy_assets():
    """Check full source mesh/texture bytes before opening the local profile."""
    if not scanned_toy_profile_available():
        raise ValueError("Prepare and qualify the original scanned toy profile first.")
    for _, slug, _, _ in SCANNED_TOYS:
        folder = candidate_asset_root() / slug
        manifest = json.loads((folder / "manifest.json").read_text())
        for name, expected in manifest["files"].items():
            if Path(name).name != name:
                raise ValueError("Invalid scanned toy source path.")
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
                raise ValueError("Scanned source checksum changed: " + slug + "/" + name)


def soft_scan_profile_available():
    runs = candidate_asset_root().parents[1]
    try:
        receipt = json.loads(
            (runs / "scanned-soft-toy-local-compression-v2/qualification.json").read_text()
        )
        folder = runs / "asset-candidates/teddy-soft-regular-grid-v1"
        return (
            receipt.get("passed") is True
            and receipt.get("original_skin_visual_parity") is True
            and hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
            == receipt["physical_candidate_manifest_sha256"]
            and all((folder / name).is_file() for name in ("physics.npz", "skin.npz"))
        )
    except (OSError, ValueError, KeyError):
        return False


def local_soft_scan_profile_available():
    runs = candidate_asset_root().parents[1]
    try:
        receipt = json.loads(
            (runs / "scanned-soft-local-fine-cg-contact-v1/qualification.json").read_text()
        )
        folder = runs / "asset-candidates/teddy-soft-regular-grid-v1"
        return (
            receipt.get("passed") is True
            and receipt.get("native_solver") == "CG"
            and receipt.get("exact_initial_state_match") is True
            and receipt["local_elastic_drop_m"] > 0.0005
            and receipt["local_elastic_drop_m"] - receipt["far_elastic_drop_m"] > 0.0005
            and receipt["mean_shape_recovery_error_m"] < 0.001
            and abs(receipt["unloaded_local_elastic_drop_m"]) < 0.0005
            and hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
            == receipt["physical_candidate_manifest_sha256"]
            and all((folder / name).is_file() for name in ("physics.npz", "skin.npz"))
        )
    except (OSError, ValueError, KeyError):
        return False


def scanned_toy_room_xml(xml, *, asset_root=None, source_pillows=False):
    detailed = (
        detailed_room_xml(xml, source_pillows=True) if source_pillows else detailed_room_xml(xml)
    )
    root = ET.fromstring(detailed)
    for name, _, _, _ in SCANNED_TOYS:
        body = root.find(f".//body[@name='{name}']")
        if body is None:
            raise ValueError("The scanned room is missing toy: " + name)
        # The full source scans are rigid. Old procedural wheel bodies cannot
        # survive beneath them: that would mix two shapes and contact models.
        # Retain the old declared whole-object mass, including child wheels.
        mass = 0.0
        for part in body.iter("body"):
            inertia = part.find("inertial")
            mass += (
                float(inertia.get("mass"))
                if inertia is not None
                else sum(float(g.get("mass", "0")) for g in part.findall("geom"))
            )
        for child in list(body.findall("body")):
            body.remove(child)
        inertia = body.find("inertial")
        if mass <= 0:
            raise ValueError("Retain a positive declared whole-toy mass: " + name)
        if inertia is None:
            inertia = ET.SubElement(body, "inertial")
        inertia.set("mass", str(mass))
    import_detail_assets(root, SCANNED_TOYS, asset_root=asset_root or candidate_asset_root())
    compiler = root.find("compiler")
    if compiler is not None and compiler.get("inertiagrouprange") == "0 0":
        # Robosuite infers mass from contact group 0. Keep that compiler rule
        # and the robot's inertia unchanged while importing these new bodies.
        for name, _, _, _ in SCANNED_TOYS:
            for geom in root.find(f".//body[@name='{name}']").findall("geom"):
                if geom.get("group") == "3":
                    geom.set("group", "0")
    return ET.tostring(root, encoding="unicode")
