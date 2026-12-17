"""Read-only playback of local VLA exports in the task workspace."""

import base64
import re
import struct
import zlib
from pathlib import Path

import numpy as np

from . import vla


def _png(rgb):
    """Send recorded RGB bytes losslessly without an imaging dependency."""

    def chunk(tag, payload):
        data = tag + payload
        return struct.pack(">I", len(payload)) + data + struct.pack(">I", zlib.crc32(data))

    h, w, _ = rgb.shape
    rows = np.zeros((h, 1 + w * 3), dtype=np.uint8)
    rows[:, 1:] = rgb.reshape(h, -1)
    image = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows.tobytes(), 2))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(image).decode("ascii")


def _available(root):
    if not root.is_dir() or root.is_symlink():
        return []
    return sorted(
        (
            d.name
            for d in root.iterdir()
            if re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]*", d.name)
            and not d.is_symlink()
            and (d / "manifest.json").is_file()
            and not (d / "manifest.json").is_symlink()
        ),
        reverse=True,
    )


def _visibility(doc, key, ids, minimum=8):
    """The camera comparison is separate from learner RGB and never combines views."""
    masks = vla._visibility(doc, key, ids, minimum)
    if masks is None:
        return None
    name = doc["schedule"].get("task", "package")
    if name == "transfer":
        name = "package"
    return {
        "object": name,
        "minimum": minimum,
        "seen": masks[name + "_and_fingers"][:, :-1].tolist(),
    }


def review(workspace, path):
    """Resolve dataset names and episode IDs via the local catalog only."""
    root = Path(workspace) / "vla"
    names = _available(root)
    if path == "/api/vla":
        return names
    parts = path.removeprefix("/api/vla/").split("/")
    if len(parts) not in (1, 2) or parts[0] not in names:
        raise ValueError("Unknown recording")
    folder = root / parts[0]
    doc = vla.manifest(folder)
    if len(parts) == 1:
        return {
            "summary": vla.summary(doc),
            "task": doc["schedule"].get("task", "transfer"),
            "hz": doc["contract"]["control_hz"],
            "reserved": doc["schedule"]["reserved_goal"],
            "cameras": doc["cameras"],
            "episodes": {
                key: {**row, "training": vla._eligible(row)} for key, row in doc["episodes"].items()
            },
        }
    key = parts[1]
    row = doc["episodes"][key]
    trace = vla._trajectory(folder, key, row, doc["size"], len(doc["cameras"]))
    aux = vla._archive(folder, "evaluation", key, row["evaluation_sha256"])
    return {
        "visibility": _visibility(doc, key, aux["instance"]),
        "time": trace["time"].tolist(),
        "action": trace["action"].tolist(),
        "tcp": trace["tcp"].tolist(),
        "camera_to_world_cv": aux["camera_to_world_cv"].tolist(),
        "images": [[_png(image) for image in pair] for pair in trace["rgb"]],
    }
