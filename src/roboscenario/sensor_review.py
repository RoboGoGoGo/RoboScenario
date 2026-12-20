"""Read-only, frame-at-a-time review of local RoboScenario sensor captures."""

import base64
import io
import json
import math
import re
import zlib
from hashlib import sha256
from pathlib import Path
from threading import Lock
from zipfile import BadZipFile, ZipFile

import numpy as np

_FORMATS = {"roboscenario.sensors/1", "roboscenario.sensors/2"}
_ERRORS = (ValueError, KeyError, OSError, TypeError, IndexError, OverflowError, RecursionError)
_MAX_FRAME = 256 << 20


def _directories(parent):
    if parent.is_dir() and not parent.is_symlink():
        for child in parent.iterdir():
            if not child.is_symlink() and child.is_dir() and not child.name.startswith("."):
                yield child


def _recording(root, folder):
    manifest = folder / "manifest.json"
    if not manifest.is_file() or manifest.is_symlink() or manifest.stat().st_size > 64 << 20:
        return None
    raw = manifest.read_bytes()
    doc = json.loads(raw)
    if not isinstance(doc, dict) or doc.get("format") not in _FORMATS:
        return None
    name = folder.relative_to(root).as_posix()
    key = sha256(name.encode() + b"\0" + raw).hexdigest()
    rows, references = [], []
    for index, trial in enumerate(doc["trials"]):
        times, entries = [], []
        for frame in trial["frames"]:
            tick, seconds = frame["tick"], frame["time_s"]
            digest = frame["observation_sha256"]
            if (
                type(tick) is not int
                or tick < 0
                or frame["file"] != f"{index:03}/{tick:06}.npz"
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or not math.isfinite(seconds)
                or seconds < 0
                or (times and seconds <= times[-1])
            ):
                raise ValueError("Invalid observation index")
            entries.append((frame["file"], digest))
            times.append(seconds)
        if not times or type(trial["outcome"]["passed"]) is not bool:
            raise ValueError("Missing trial data")
        rows.append(
            dict(
                robot=str(trial["robot"]),
                instruction=str(trial["instruction"]),
                passed=trial["outcome"]["passed"],
                failure=str(trial["outcome"].get("failure") or ""),
                times=times,
                sensors=[str(k) for k in trial["frames"][0]["sensors"]],
            )
        )
        references.append((entries, trial["mounts"]))
    if rows:
        return dict(id=key, name=name, trials=rows), references


def _pixels(data):
    # Typed bytes preserve the RGB values and axial depth, including missing pixels.
    return base64.b64encode(zlib.compress(data.tobytes(), 1)).decode("ascii")


def _decode(raw, mounts):
    cameras, scans, signals = {}, {}, {}
    with ZipFile(io.BytesIO(raw)) as archive:
        if sum(e.file_size for e in archive.infolist()) > _MAX_FRAME:
            raise ValueError("Oversized observation")
    with np.load(io.BytesIO(raw), allow_pickle=False) as arrays:
        for key in arrays.files:
            if key == "previous_action":
                continue
            x = arrays[key]
            if key.endswith(("_rgb", "_depth_m")):
                rgb = key.endswith("_rgb")
                name = key.removesuffix("_rgb" if rgb else "_depth_m")
                h, w = x.shape[:2]
                if (
                    x.shape != ((h, w, 3) if rgb else (h, w))
                    or min(h, w) < 1
                    or max(h, w) > 4096
                    or (x.dtype != np.uint8 if rgb else x.dtype.kind != "f")
                ):
                    raise ValueError("Invalid camera array")
                view = cameras.setdefault(name, dict(width=w, height=h))
                if (w, h) != (view["width"], view["height"]):
                    raise ValueError("Inconsistent camera dimensions")
                view["rgb" if rgb else "depth"] = _pixels(x if rgb else x.astype("<f4", copy=False))
            elif key.endswith("_range_m"):
                name = key.removesuffix("_range_m")
                mount = mounts[name]
                angles = mount.get("elevations_deg", [0.0])
                rings = np.atleast_2d(x)
                if rings.shape != (len(angles), mount["beams"]) or not 1 <= rings.size <= 2**21:
                    raise ValueError("Invalid scan shape")
                scans[name] = dict(
                    angles=angles,
                    maximum=mount["max_range_m"],
                    ranges=[[float(v) if np.isfinite(v) else None for v in ring] for ring in rings],
                )
            elif key in ("q", "v") or key.endswith(
                ("_specific_force_m_s2", "_gyro_rad_s", "_force_n", "_normal_n")
            ):
                if x.ndim != 1 or x.size > 4096 or not np.isfinite(x).all():
                    raise ValueError("Invalid sensor vector")
                signals[key] = x.tolist()
    if not (cameras or scans or signals):
        raise ValueError("Missing sensor channels")
    return dict(cameras=cameras, scans=scans, signals=signals)


class SensorReview:
    """Only catalogued captures can be requested. No paths come from the browser."""

    def __init__(self, workspace, checkout=None):
        workspace = Path(workspace).resolve()
        self.root = workspace / "sensors"
        if checkout is not None and workspace == Path(checkout).resolve() / "runs/workspace":
            self.root = workspace.parent
        self._index = {}
        self._lock = Lock()

    def catalog(self):
        with self._lock:
            index, items = {}, []
            for parent in _directories(self.root):
                for folder in (parent, *_directories(parent)):
                    try:
                        record = _recording(self.root, folder)
                    except _ERRORS:
                        continue
                    if record:
                        summary, refs = record
                        index[summary["id"]] = (folder, refs)
                        items.append(summary)
            self._index = index
        return sorted(items, key=lambda item: item["name"])

    def frame(self, key, trial, index):
        if min(trial, index) < 0:
            raise ValueError("Invalid frame")
        folder, refs = self._index[key]
        entries, mounts = refs[trial]
        name, digest = entries[index]
        path = folder / "observations" / name
        if path.resolve() != path or not path.is_file() or path.stat().st_size > _MAX_FRAME:
            raise ValueError("Invalid observation location")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Observation checksum mismatch")
        return _decode(raw, mounts)

    def request(self, path):
        if path == "/api/sensors":
            return self.catalog()
        match = re.fullmatch(r"/api/sensors/([a-f0-9]{64})/([0-9]{1,9})/([0-9]{1,9})", path)
        if match:
            key, trial, index = match.groups()
            try:
                return self.frame(key, int(trial), int(index))
            except (*_ERRORS, BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
                raise ValueError("Recording unavailable or inconsistent") from exc
        raise ValueError("Unknown recording")
