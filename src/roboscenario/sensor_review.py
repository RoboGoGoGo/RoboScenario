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
            entries.append((frame["file"], digest, frame.get("evaluation_sha256")))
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
        demos = {}
        for track in sorted(_directories(folder / "demo")):
            try:
                demo_id, items = _demo(track, key, sha256(raw).hexdigest(), doc)
            except _ERRORS:
                continue
            demos[demo_id] = (track, items)
            for i, (info, _) in items.items():
                rows[i].setdefault("demos", []).append(info)
        return dict(id=key, name=name, trials=rows), references, demos


def _demo(track, key, digest, doc):
    path = track / "manifest.json"
    if path.is_symlink() or path.stat().st_size > 64 << 20:
        raise ValueError("Invalid demo manifest")
    raw = path.read_bytes()
    data = json.loads(raw)
    if (
        not isinstance(data, dict)
        or data["format"] != "roboscenario.demo/1"
        or data["capture_sha256"] != digest
    ):
        raise ValueError("Unmatched demo")
    encoding = data.get("encoding", "png")
    if encoding not in ("png", "jpg"):
        raise ValueError("Unknown demo encoding")
    token = sha256(key.encode() + track.name.encode() + raw).hexdigest()
    items = {}
    if not isinstance(data["trials"], dict):
        raise ValueError("Invalid demo trials")
    for index, recording in data["trials"].items():
        i = int(index)
        if i < 0 or str(i) != index:
            raise ValueError("Invalid demo index")
        trial = doc["trials"][i]
        policy = trial["frames"]
        hz = trial["control_hz"]
        cameras = recording["cameras"]
        recorded = {k for k, v in policy[0]["sensors"].items() if "calibration" in v}
        external = recording.get("external", False)
        inspection = recording.get("inspection", [])
        if inspection and (
            recorded not in ({"front", "wrist"}, {"onboard", "wrist"})
            or inspection != [k for k in cameras if k not in recorded]
            or list(cameras) != ["room", "onboard", "front", "wrist"]
        ):
            raise ValueError("Invalid kitchen demo")
        if (
            not isinstance(cameras, dict)
            or not cameras
            or type(external) is not bool
            or (external and (recorded or set(cameras) != {"overview"}))
            or not isinstance(inspection, list)
            or (not external and set(cameras) - recorded - set(inspection))
        ):
            raise ValueError("Unknown demo view")
        first = next(iter(cameras.values()))
        w, h = first["width"], first["height"]
        if any(type(n) is not int or not 1 <= n <= 4096 for n in (w, h)) or any(
            (c["width"], c["height"]) != (w, h) for c in cameras.values()
        ):
            raise ValueError("Invalid demo resolution")
        positions = {}
        refs = []
        for frame in recording["frames"]:
            tick, hashes = frame["tick"], frame["sha256"]
            if (
                type(tick) is not int
                or tick < 0
                or tick > policy[-1]["tick"]
                or (refs and tick <= refs[-1][0])
                or not isinstance(hashes, list)
                or len(hashes) != len(cameras)
                or any(not re.fullmatch("[0-9a-f]{64}", v) for v in hashes)
            ):
                raise ValueError("Invalid demo frame")
            positions[tick] = len(refs)
            refs.append((tick, hashes))
        if type(hz) is not int or hz <= 0 or any(f["tick"] / hz != f["time_s"] for f in policy):
            raise ValueError("Inconsistent clock")
        info = dict(
            id=token,
            name=track.name,
            views=list(cameras),
            encoding=encoding,
            inspection=inspection,
            external=external,
            width=w,
            height=h,
            times=[t / hz for t in positions],
            matched=[positions[f["tick"]] for f in policy],
        )
        items[i] = (info, refs)
    return token, items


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

    def __init__(self, workspace, checkout=None, *, collection=None):
        workspace = Path(workspace).resolve()
        self.episodes = (collection or workspace) / "episodes"
        self.root = workspace / "sensors"
        if checkout is not None and workspace == Path(checkout).resolve() / "runs/workspace":
            self.root = workspace.parent
        self._index = {}
        self._demos = {}
        self._lock = Lock()

    def _episode(self, folder):
        if (
            self.episodes.is_symlink()
            or folder.parent != self.episodes
            or not re.fullmatch("[a-f0-9]{32}", folder.name)
        ):
            raise ValueError("Unknown scene trial")
        return _recording(self.episodes.parent, folder)

    def register(self, folder):
        with self._lock:
            summary, refs, tracks = self._episode(folder)
            self._index[summary["id"]] = (folder, refs)
            self._demos.update(tracks)
            return summary

    def catalog(self):
        with self._lock:
            index, items, demos = {}, [], {}
            for parent in _directories(self.root):
                for folder in (parent, *_directories(parent)):
                    try:
                        record = _recording(self.root, folder)
                    except _ERRORS:
                        continue
                    if record:
                        summary, refs, tracks = record
                        demos.update(tracks)
                        index[summary["id"]] = (folder, refs)
                        items.append(summary)
            for folder in _directories(self.episodes):
                try:
                    summary, refs, tracks = self._episode(folder)
                except _ERRORS:
                    continue
                demos.update(tracks)
                index[summary["id"]] = (folder, refs)
                items.append(summary)
            self._index = index
            self._demos = demos
        return sorted(items, key=lambda item: item["name"])

    def frame(self, key, trial, index):
        if min(trial, index) < 0:
            raise ValueError("Invalid frame")
        folder, refs = self._index[key]
        entries, mounts = refs[trial]
        name, digest, labels = entries[index]
        path = folder / "observations" / name
        if path.resolve() != path or not path.is_file() or path.stat().st_size > _MAX_FRAME:
            raise ValueError("Invalid observation location")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Observation checksum mismatch")
        frame = _decode(raw, mounts)
        if frame["cameras"] and labels:
            path = folder / "evaluation" / name
            if path.resolve() != path or not path.is_file() or path.stat().st_size > _MAX_FRAME:
                raise ValueError("Missing evaluation file")
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != labels:
                raise ValueError("Evaluation checksum mismatch")
            with ZipFile(io.BytesIO(raw)) as archive:
                if sum(e.file_size for e in archive.infolist()) > _MAX_FRAME:
                    raise ValueError("Oversized evaluation")
            with np.load(io.BytesIO(raw), allow_pickle=False) as arrays:
                for camera, view in frame["cameras"].items():
                    ids = arrays[camera + "_instance"]
                    if ids.shape != (view["height"], view["width"]) or ids.dtype.kind not in "iu":
                        raise ValueError("Invalid instance map")
                    view["instance"] = _pixels(ids.astype("<u4", copy=False))
        return frame

    def request(self, path):
        if path == "/api/sensors":
            return self.catalog()
        image = re.fullmatch(
            r"/api/sensors/([a-f0-9]{64})/(\d{1,9})/(\d{1,9})/(\d{1,9})\.(png|jpg)", path
        )
        if image:
            token, trial, index, view, encoding = image.groups()
            try:
                folder, items = self._demos[token]
                info, refs = items[int(trial)]
                if info["encoding"] != encoding:
                    raise ValueError("Unexpected image encoding")
                tick, hashes = refs[int(index)]
                digest = hashes[int(view)]
                frame = folder / f"{int(trial):03}" / f"{tick:06}-{int(view)}.{encoding}"
                if (
                    frame.resolve() != frame
                    or not frame.is_file()
                    or frame.stat().st_size > 64 << 20
                ):
                    raise ValueError("Invalid image location")
                raw = frame.read_bytes()
                signature = b"\xff\xd8" if encoding == "jpg" else b"\x89PNG\r\n\x1a\n"
                if sha256(raw).hexdigest() != digest or not raw.startswith(signature):
                    raise ValueError("Changed image")
                return raw
            except _ERRORS as exc:
                raise ValueError("Demo image unavailable") from exc
        match = re.fullmatch(r"/api/sensors/([a-f0-9]{64})/([0-9]{1,9})/([0-9]{1,9})", path)
        if match:
            key, trial, index = match.groups()
            try:
                return self.frame(key, int(trial), int(index))
            except (*_ERRORS, BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
                raise ValueError("Recording unavailable or inconsistent") from exc
        raise ValueError("Unknown recording")
