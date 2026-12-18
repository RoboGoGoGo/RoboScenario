"""Read-only playback of local VLA exports in the task workspace."""

import base64
import re
import struct
import zlib
from pathlib import Path

import numpy as np

from . import panda_rollout, vla
from .panda_physics import STEPS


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


def _policies(root, doc, digest):
    """Show only complete runs linked to this exact dataset and matched starts."""
    for name in _available(root):
        try:
            run = panda_rollout._manifest(root / name, doc, digest)
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            # A run for another recording, or a broken local archive, cannot
            # prevent inspection of a valid training dataset.
            continue
        episodes = {}
        for key, row in run["episodes"].items():
            if row["status"] == "error":
                continue
            source = doc["episodes"][key]
            episodes[key] = {
                **{
                    k: source[k]
                    for k in ("case", "layout_split", "goal", "instruction", "start", "split")
                },
                **({"mesh": source["mesh"]} if "mesh" in source else {}),
                "training": False,
                "control": False,
                "measurements": row["measurements"],
                "status": row["status"],
            }
        yield (
            name,
            {
                "summary": panda_rollout.summary(run),
                "views": run["views"],
                "replan_every": run["replan_every"],
                "checkpoint_sha256": run["checkpoint_sha256"],
                "episodes": episodes,
            },
        )


def _policy_trace(root, name, key, doc, digest):
    if name not in _available(root):
        raise ValueError("Unknown policy run")
    run = panda_rollout._manifest(root / name, doc, digest)
    row = run["episodes"].get(key)
    if row is None or row["status"] == "error":
        raise ValueError("Missing policy trace")
    trace = vla._archive(root / name, "traces", key, row["sha256"])
    size, n = doc["size"], len(doc["cameras"])
    if (
        trace["rgb"].shape != (STEPS + 1, n, size, size, 3)
        or trace["rgb"].dtype != np.uint8
        or trace["time"].shape != (STEPS + 1,)
        or trace["action"].shape != (STEPS, 4)
        or trace["tcp"].shape != (STEPS + 1, 3)
        or trace["camera_to_world_cv"].shape != (STEPS + 1, n, 4, 4)
    ):
        raise ValueError("Invalid policy trace")
    return trace


def review(workspace, path):
    """Resolve dataset names and episode IDs via the local catalog only."""
    root = Path(workspace) / "vla"
    names = _available(root)
    if path == "/api/vla":
        return names
    parts = path.removeprefix("/api/vla/").split("/")
    policy = len(parts) == 4 and parts[1] == "policy"
    if (not policy and len(parts) not in (1, 2)) or parts[0] not in names:
        raise ValueError("Unknown recording")
    folder = root / parts[0]
    policies = Path(workspace) / "policies"
    doc, digest = vla._manifest(folder)
    if len(parts) == 1:
        return {
            "summary": vla.summary(doc),
            "task": doc["schedule"].get("task", "transfer"),
            "hz": doc["contract"]["control_hz"],
            "reserved": doc["schedule"]["reserved_goal"],
            "cameras": doc["cameras"],
            "policies": dict(_policies(policies, doc, digest)),
            "episodes": {
                key: {**row, "training": vla._eligible(row)} for key, row in doc["episodes"].items()
            },
        }
    key = parts[-1]
    if policy:
        trace = aux = _policy_trace(policies, parts[2], key, doc, digest)
        visibility = None
    else:
        row = doc["episodes"][key]
        trace = vla._trajectory(folder, key, row, doc["size"], len(doc["cameras"]))
        aux = vla._archive(folder, "evaluation", key, row["evaluation_sha256"])
        visibility = _visibility(doc, key, aux["instance"])
    return {
        "visibility": visibility,
        "time": trace["time"].tolist(),
        "action": trace["action"].tolist(),
        "tcp": trace["tcp"].tolist(),
        "camera_to_world_cv": aux["camera_to_world_cv"].tolist(),
        "images": [[_png(image) for image in pair] for pair in trace["rgb"]],
    }
