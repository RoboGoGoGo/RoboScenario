"""Read native RoboAssets placements and robot geometry without extracting visual files."""

import json
from collections import Counter
from hashlib import sha256
from math import pi
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import numpy as np
import roboassets as ra
from roboassets.flooring import FLOORS
from roboassets.model import frame
from roboassets.robot_rooms import APPROACHES, ROOMS
from roboassets.robots import DOCKS, ROBOT_MODELS, wheel_angles
from roboassets.solids import detailed

MOBILE_ROBOTS = {key: d for key, d in ROBOT_MODELS.items() if {"drive", "dock"} <= set(d.actions)}


def _read(archive, path, limit):
    matches = [entry for entry in archive.infolist() if entry.filename == path]
    if len(matches) != 1 or matches[0].file_size > limit:
        raise ValueError(f"Expected one size-limited {path} in the layout archive")
    return archive.read(matches[0])


def _index(archive):
    data = json.loads(_read(archive, "index.json", 8 << 20))
    if (
        not isinstance(data, dict)
        or data.get("units") != "metres, radians"
        or not str(data.get("coordinates", "")).startswith("Z up")
        or not isinstance(data.get("sets"), dict)
        or not all(key.isidentifier() for key in data["sets"])
    ):
        raise ValueError("Expected a Z-up RoboAssets index in metres and radians")
    return data["sets"]


def environment_names(archive=None):
    if archive is None:
        return tuple(dict.fromkeys((*ra.ENVIRONMENTS, *ROOMS)))
    try:
        with ZipFile(archive) as source:
            return tuple(_index(source))
    except BadZipFile as exc:
        raise ValueError("Invalid RoboAssets layout archive") from exc


def _robot_room(name, center, yaw):
    """Convert RoboAssets robot room records from mm and quarter turns into Places."""
    root = frame(center, yaw)
    designs = {**FLOORS, **DOCKS, **MOBILE_ROBOTS}
    counts = Counter()
    for key, x, y, z, turns in ROOMS[name]:
        asset = designs[key].build(key) if key in designs else ra.load(key)
        counts[key] += 1
        instance = key if counts[key] == 1 else f"{key}_{counts[key]}"
        xyz = (root @ np.array([x / 1000, y / 1000, z / 1000, 1]))[:3]
        yield ra.Place(
            instance, detailed(asset) if asset.movable else asset, xyz, yaw + turns * pi / 2
        )


def load_layout(name, *, archive=None, center=(0, 0, 0), yaw=0.0):
    """Load a shipped layout or the same Z-up placements from environments.zip."""
    if archive is None:
        if name in ra.ENVIRONMENTS:
            # Scenario layouts reproduce the authored demonstration, including
            # its robot and cargo. Earlier RoboAssets releases did this implicitly.
            options = {"robot": "preset"} if hasattr(ra, "robot_setups") else {}
            return ra.place_environment(name, center, yaw=yaw, **options)
        if name in ROOMS:
            return tuple(_robot_room(name, center, yaw))
        raise ValueError(f"Unknown RoboAssets environment {name!r}")
    root = frame(center, yaw)
    try:
        with ZipFile(archive) as source:
            rows = _index(source).get(name)
            if not isinstance(rows, list) or not rows:
                raise ValueError(f"No placements for environment {name!r}")
            paths = set(source.namelist())
            models = {}
            places = []
            names = set()
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                    raise ValueError("Expected a named placement")
                if row["name"] in names:
                    raise ValueError(f"Duplicate placement {row['name']!r}")
                names.add(row["name"])
                key = row["asset"]
                if not isinstance(key, str) or not key.isidentifier():
                    raise ValueError("Expected a native asset ID")
                # A placement can name a specific GGG definition of the same
                # catalog asset, e.g. cabinets with opposite hinge sides.
                definition = row.get("object", key)
                if not isinstance(definition, str) or not definition.isidentifier():
                    raise ValueError("Expected a native object ID")
                digest = row.get("sha256")
                if "sha256" in row and (
                    not isinstance(digest, str)
                    or len(digest) != 64
                    or any(c not in "0123456789abcdef" for c in digest)
                ):
                    raise ValueError("Invalid native asset digest")
                identity = key, definition, digest
                if identity not in models:
                    path = f"objects/{definition}.ggg"
                    if digest and path not in paths:
                        path = f"objects/{definition}/{digest}.ggg"
                    data = _read(source, path, 16 << 20)
                    if digest and sha256(data).hexdigest() != digest:
                        raise ValueError(f"Layout definition mismatch for {key}")
                    model = ra.ggg.loads(data)
                    if model.name != key:
                        raise ValueError(f"Layout references {key} but the asset is {model.name}")
                    models[identity] = model
                local = ra.Place(row["name"], models[identity], row["center"], row["yaw"])
                xyz = (root @ np.r_[local.center, 1])[:3]
                places.append(ra.Place(local.name, local.asset, xyz, yaw + local.yaw))
    except (BadZipFile, KeyError, TypeError, OverflowError) as exc:
        raise ValueError(f"Invalid RoboAssets layout {name!r}") from exc
    return tuple(places)


def _model(value, designs):
    if isinstance(value, ra.Asset):
        return value
    key = str(value)
    if key in designs:
        return designs[key].build(key)
    if key.endswith(".ggg"):
        return ra.ggg.loads(Path(value).read_bytes())
    raise ValueError(f"Expected a native .ggg file or one of {', '.join(designs)}")


def mobile_robot(value):
    """Accept a robot design ID, native GGG file or already assembled asset."""
    model = _model(value, MOBILE_ROBOTS)
    wheel_angles(model, 0.0)  # Validate the drive axle, including imported models.
    return model


def charging_station(value):
    model = _model(value, DOCKS)
    if (
        model.movable
        or model.joints
        or not {"positive", "negative"} <= {s.name for s in model.sites}
    ):
        raise ValueError("Expected a fixed dock with positive and negative terminals")
    return model


def approaches(room):
    """Resolve the authored mission participants by instance ID, including repeated docks."""
    by_name = {p.name: p for p in room.places}
    missions = APPROACHES.get(room.name)
    if missions is None:
        # A new unloaded lane needs no catalog registration. Never guess between
        # multiple charging stations, robots or cargo assignments.
        sites = {p.name: {s.name for s in p.asset.sites} for p in room.places}
        robots = [p for p in room.places if {"left_axle", "right_axle", "charge"} <= sites[p.name]]
        docks = [p for p in room.places if {"positive", "negative"} <= sites[p.name]]
        if len(robots) != 1 or len(docks) != 1:
            return
        missions = [(robots[0].name, docks[0].name, ())]
    for robot, dock, payload in missions:
        try:
            unit, station = by_name[robot], by_name[dock]
            items = tuple(by_name[item] for item in payload)
        except KeyError as exc:
            raise ValueError(f"Missing {exc} in RoboAssets room {room.name!r}") from exc
        mobile_robot(unit.asset)
        charging_station(station.asset)
        yield unit, station, items
