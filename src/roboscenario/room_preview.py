"""Serve saved room views independently of native model construction."""

import json
import logging
import re
import threading
from functools import wraps
from pathlib import Path


def saved_view(checkout, room, view):
    if not checkout or room not in ("living-room", "bedroom", "laundry"):
        return None
    if not re.fullmatch(r"[a-z0-9_-]+", view):
        return None
    name = "living" if room == "living-room" else room
    release = Path(__file__).parent / "assets/room_detail" / f"{name}-pbr-current.json"
    try:
        identity = json.loads(release.read_text())["manual_native_model_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", identity):
            return None
        prefix = "laundry-assets" if room == "laundry" else room
        folder = checkout / "runs" / f"{prefix}-preview-{identity[:16]}"
        receipt = folder / "summary.json"
        path = folder / f"{view}.png"
        if folder.is_symlink() or receipt.is_symlink() or path.is_symlink():
            return None
        summary = json.loads(receipt.read_text())
        if not isinstance(summary, dict) or summary.get("model_sha256") != identity:
            return None
        if room != "laundry" and summary.get("passed") is not True:
            return None
        return path if path.is_file() else None
    except (KeyError, TypeError, OSError, ValueError):
        return None


def show_overview(document, checkout, room):
    if not saved_view(checkout, room, "overview"):
        return document
    document = document.replace('<p id="empty"', '<p id="empty" hidden', 1)
    return re.sub(
        r'(<img id="frame"[^>]*?) hidden>',
        rf'\1 src="/api/{room}/saved/overview" fetchpriority="high">',
        document,
        count=1,
    )


def cache_description(live, checkout, room):
    """Keep one verified default description per app. Explicit queries still validate."""

    def decorate(build):
        if not live.server_rendered or not checkout:
            return build
        lock = threading.Lock()
        description = None

        @wraps(build)
        def read(*args, **kwargs):
            nonlocal description
            if (
                args
                or kwargs.get("layout") is not None
                or kwargs.get("assets", "authored") != "authored"
            ):
                return build(*args, **kwargs)
            with lock:
                if description is None:
                    data = build()
                    for view in data["views"]:
                        if view.get("preview") and saved_view(checkout, room, view["id"]):
                            view["preview"] = f"/api/{room}/saved/{view['id']}"
                    description = data
                return description

        live.prepare_description = read
        return read

    return decorate


def warm_descriptions(rooms, stopped):
    for room in rooms:
        if stopped.is_set():
            break
        try:
            room.prepare_description()
        except Exception:
            logging.getLogger(__name__).exception("Room preview preparation failed")
