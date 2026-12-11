"""Local browser presentation and artifacts for the authored kitchen."""

import json
import os
from pathlib import Path

from .kitchen import digest
from .kitchen_parts import PARTS

VIEW_LABELS = {
    "room-overview": "Room overview",
    "entry-view": "From the entry",
    "prep-detail": "Prep island",
    "pantry-detail": "Pantry counter",
    "cook-detail": "Cookware",
    "wash-detail": "Sink and wash-up",
    "fridge-open": "Inside the fridge",
    "cupboard-open": "Inside the cupboard",
}

ZONE_LABELS = {
    "beverage": "Coffee station",
    "cook_landing": "Cookware counter",
    "fridge_lower_shelf": "Fridge · lower shelf",
    "fridge_upper_shelf": "Fridge · upper shelf",
    "cupboard_lower_shelf": "Cupboard · lower shelf",
    "cupboard_upper_shelf": "Cupboard · upper shelf",
}


def kitchen_manifest(checkout):
    if checkout is None:
        return None
    path = checkout / "examples/kitchen-cedar-and-sage.json"
    return json.loads(path.read_text()) if path.is_file() else None


def native_room_runner(checkout, script):
    if checkout is None:
        return None
    launcher = checkout / "scripts" / script
    root = Path(
        os.environ.get(
            "ROBOSCENARIO_NATIVE_WORKBENCH", str(checkout.parent / "robogogogo/runs/workbench")
        )
    )
    python = Path(
        os.environ.get("ROBOSCENARIO_NATIVE_PYTHON", str(root / ".venv-robocasa/bin/python"))
    )
    return (
        launcher if launcher.is_file() and python.is_file() and os.access(python, os.X_OK) else None
    )


def kitchen_runner(checkout):
    return native_room_runner(checkout, "open-stocked-kitchen.sh")


def showcase(checkout, manifest):
    if not manifest or checkout is None:
        return None
    identity = digest(manifest)
    for name in (f"kitchen-showcase-{identity[:16]}", "kitchen-showcase"):
        path = checkout / "runs" / name
        receipt = path / "summary.json"
        if not receipt.is_file() or receipt.is_symlink():
            continue
        try:
            value = json.loads(receipt.read_text())
        except (ValueError, OSError):
            continue
        rendered = value.get("rendering", {}).get("status", "complete")
        if value.get("manifest_sha256") == identity and rendered == "complete":
            return path
    return None


def preview_file(folder, manifest, name):
    if folder is None or not manifest or name not in manifest["views"]:
        raise KeyError("Camera view not found")
    path = folder / f"{name}.png"
    if not path.is_file() or path.is_symlink():
        raise KeyError("Camera view not found")
    return path


def scene_payload(jobs):
    manifest = kitchen_manifest(jobs.checkout)
    if manifest is None:
        return {"available": False}
    room = manifest["room"]
    preview = showcase(jobs.checkout, manifest)
    views = []
    for name in manifest["views"]:
        try:
            preview_file(preview, manifest, name)
            source = f"/api/kitchen/previews/{name}"
        except KeyError:
            source = None
        views.append(
            {
                "id": name,
                "label": VIEW_LABELS.get(name, name),
                "image": source,
                "stations": manifest["views"][name].get("stations", []),
            }
        )
    return {
        "available": True,
        "runtime_ready": kitchen_runner(jobs.checkout) is not None,
        "interactive_parts": [
            {"id": key, "name": part.title, "kind": "door" if part.mode == "hinge" else "drawer"}
            for key, part in PARTS.items()
        ],
        "room": room["name"],
        "dimensions_m": room["authored_envelope"]["size_m"],
        "objects": manifest["objects"],
        "stations": room["prep_stations"],
        "storage": manifest.get("storage", {}),
        "zone_labels": ZONE_LABELS,
        "seeds": manifest["seeds"],
        "views": views,
        "latest": jobs.latest_kitchen(digest(manifest)),
        "showcase_summary": json.loads((preview / "summary.json").read_text()) if preview else None,
    }
