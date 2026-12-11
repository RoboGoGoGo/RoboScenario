"""Room-scale suite authoring on the installed RoboCasa fixture and task catalog.

This is an authoring provider, not a replacement physics engine or a benchmark
submission. Compilation never constructs a simulator. Execution uses Core's
standard native policy boundary and recorder.
"""

import argparse
import hashlib
import json
import math
import re
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from math import isfinite
from pathlib import Path

SCHEMA = "roboscenario-kitchen-suite-v1"
PLAN = "roboscenario-kitchen-plan-v1"
CAMERAS = ("robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand")
ROBOT_CAMERAS = {
    "PandaOmron": CAMERAS,
    "GR1FloatingBody": (*CAMERAS[:2], "robot0_eye_in_right_hand"),
}
SENSOR_VIEWS = {"three-rgb": (0, 1, 2), "external-rgb": (0, 1), "wrist-rgb": (2,), "proprio": ()}
SLUG = re.compile(r"[a-z][a-z0-9_-]{0,63}")
TASK = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,127}")


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fields(value, required, optional=()):
    if (
        not isinstance(value, dict)
        or not set(required) <= value.keys()
        or (value.keys() - set(required) - set(optional))
    ):
        raise ValueError(
            f"Expected fields {', '.join(required)} and optional {', '.join(optional)}"
        )


def integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")
    return value


def sequence(values, name, *, maximum):
    if not isinstance(values, list) or not 1 <= len(values) <= maximum:
        raise ValueError(f"{name} needs between 1 and {maximum} items")
    return values


def tokens(values, name, pattern, maximum):
    values = sequence(values, name, maximum=maximum)
    if any(not isinstance(v, str) or not pattern.fullmatch(v) for v in values):
        raise ValueError(f"Invalid {name} name")
    if len(set(values)) != len(values):
        raise ValueError(f"Duplicate {name} names")
    return tuple(values)


def vector(value, length, bounds, *, allow_none=False):
    if not isinstance(value, list) or len(value) != length:
        raise ValueError(f"Expected a {length}-component list")
    low, high = bounds
    for number in value:
        if allow_none and number is None:
            continue
        if type(number) not in (float, int) or not low <= number <= high or not isfinite(number):
            raise ValueError(f"Coordinates must be finite numbers in [{low}, {high}]")
    return value.copy()


@dataclass(frozen=True)
class FixtureEdit:
    name: str
    position_m: tuple | None = None
    placement_xy: tuple | None = None

    @classmethod
    def from_dict(cls, value):
        fields(value, ("fixture",), ("position_m", "placement_xy"))
        name = value["fixture"]
        if not isinstance(name, str) or not SLUG.fullmatch(name):
            raise ValueError("Fixture edits need a layout-local fixture name")
        if ("position_m" in value) == ("placement_xy" in value):
            raise ValueError("Choose exactly one position edit for a fixture")
        if "position_m" in value:
            return cls(name, position_m=tuple(vector(value["position_m"], 3, (-20, 20))))
        return cls(
            name, placement_xy=tuple(vector(value["placement_xy"], 2, (-1, 1), allow_none=True))
        )

    def to_dict(self):
        if self.position_m is not None:
            return {"fixture": self.name, "position_m": list(self.position_m)}
        return {"fixture": self.name, "placement_xy": list(self.placement_xy)}


@dataclass(frozen=True)
class GroupTransform:
    group: str
    translation_m: tuple[float, float]
    yaw_deg: float

    @classmethod
    def from_dict(cls, value):
        fields(value, ("group", "translation_m", "yaw_deg"))
        group = value["group"]
        if not isinstance(group, str) or not SLUG.fullmatch(group) or group == "room":
            raise ValueError("Select a furniture group, not the enclosing room shell")
        return cls(
            group,
            tuple(vector(value["translation_m"], 2, (-8, 8))),
            vector([value["yaw_deg"]], 1, (-180, 180))[0],
        )

    def to_dict(self):
        return {
            "group": self.group,
            "translation_m": list(self.translation_m),
            "yaw_deg": self.yaw_deg,
        }


@dataclass(frozen=True)
class GroupImport:
    source_layout: int
    source_group: str
    name: str
    position_m: tuple[float, float]
    yaw_deg: float

    @classmethod
    def from_dict(cls, value):
        fields(value, ("source_layout", "source_group", "name", "position_m", "yaw_deg"))
        names = value["source_group"], value["name"]
        if any(not isinstance(k, str) or not SLUG.fullmatch(k) or k == "room" for k in names):
            raise ValueError("Import a named furniture group, not the enclosing room shell")
        return cls(
            integer(value["source_layout"], 1, 60, "source layout"),
            *names,
            tuple(vector(value["position_m"], 2, (-20, 20))),
            vector([value["yaw_deg"]], 1, (-180, 180))[0],
        )

    def to_dict(self):
        return {
            "source_layout": self.source_layout,
            "source_group": self.source_group,
            "name": self.name,
            "position_m": list(self.position_m),
            "yaw_deg": self.yaw_deg,
        }


@dataclass(frozen=True)
class PrepStation:
    """Dimensioned worktop with an optional adjacent articulated drawer bank."""

    name: str
    position_m: tuple[float, float]
    yaw_deg: float
    size_m: tuple[float, float, float]
    worktop_m: float
    drawer_width_m: float = 0.0
    appliance: str | None = None
    wall_cabinets: int = 0
    appliance_position_xy: tuple[float, float] | None = None
    microwave_size_m: tuple[float, float, float] | None = None
    microwave_shelf_gap_m: float | None = None

    @classmethod
    def from_dict(cls, value):
        fields(value, ("name", "position_m", "yaw_deg", "size_m", "worktop_m"),
               ("drawer_width_m", "appliance", "wall_cabinets", "appliance_position_xy", "microwave_size_m",
                "microwave_shelf_gap_m"))
        name = value["name"]
        if not isinstance(name, str) or not SLUG.fullmatch(name) or name == "room":
            raise ValueError("A prep station needs a room-local furniture name")
        size = tuple(vector(value["size_m"], 3, (0.4, 3.0)))
        if not 0.45 <= size[1] <= 1.15 or not 0.72 <= size[2] <= 1.15:
            raise ValueError("Use a plausible worktop depth and height")
        drawers = vector([value.get("drawer_width_m", 0.0)], 1, (0.0, 0.9))[0]
        if drawers and (drawers < 0.33 or drawers + 0.52 > size[0]):
            raise ValueError("Leave at least 0.52 m for the worktop next to the drawer bank")
        appliance = value.get("appliance")
        if appliance is not None and (
            not isinstance(appliance, str) or appliance not in ("microwave", "coffee_machine", "sink", "stovetop")
            or size[0] - drawers < 1.08 or size[1] < 0.58
        ):
            raise ValueError("A service station appliance needs a supported fixture and sufficient worktop")
        wall_cabinets = integer(value.get("wall_cabinets", 0), 0, 3, "wall cabinet count")
        if wall_cabinets and size[0] / wall_cabinets < 0.52:
            raise ValueError("Allow at least 0.52 m per upper cabinet")
        position = value.get("appliance_position_xy")
        if position is not None:
            if appliance not in ("microwave", "coffee_machine"):
                raise ValueError("The placement offset applies to appliances on the worktop")
            position = tuple(vector(position, 2, (-1.0, 1.0)))
        microwave_size = value.get("microwave_size_m")
        if microwave_size is not None:
            microwave_size = tuple(vector(microwave_size, 3, (0.20, 0.90)))
            if (appliance != "microwave" or microwave_size[0] > size[0] - drawers - .04
                    or microwave_size[1] > size[1] - .03 or microwave_size[2] > .52):
                raise ValueError("The microwave must fit on its authored counter")
        shelf_gap = value.get("microwave_shelf_gap_m")
        if shelf_gap is not None:
            shelf_gap = vector([shelf_gap], 1, (0.26, 0.56))[0]
            if appliance != "microwave" or microwave_size is None or drawers or wall_cabinets:
                raise ValueError("A microwave shelf uses a dimensioned microwave in place of the upper cabinets")
        return cls(name, tuple(vector(value["position_m"], 2, (-20, 20))),
                   vector([value["yaw_deg"]], 1, (-180, 180))[0], size,
                   vector([value["worktop_m"]], 1, (0.02, 0.09))[0], drawers, appliance, wall_cabinets,
                   position, microwave_size, shelf_gap)

    def to_dict(self):
        return {"name": self.name, "position_m": list(self.position_m), "yaw_deg": self.yaw_deg,
                "size_m": list(self.size_m), "worktop_m": self.worktop_m,
                "drawer_width_m": self.drawer_width_m,
                **({"appliance": self.appliance} if self.appliance else {}),
                **({"wall_cabinets": self.wall_cabinets} if self.wall_cabinets else {}),
                **({"appliance_position_xy": list(self.appliance_position_xy)}
                   if self.appliance_position_xy is not None else {}),
                **({"microwave_size_m": list(self.microwave_size_m)} if self.microwave_size_m else {}),
                **({"microwave_shelf_gap_m": self.microwave_shelf_gap_m}
                   if self.microwave_shelf_gap_m is not None else {})}

    def native_group(self):
        width, depth, height = self.size_m
        drawers = self.drawer_width_m
        fixtures = [{"name": "worktop", "type": "counter", "hollow": [False, False],
                     "pos": [-drawers / 2, 0, height / 2],
                     "size": [width - drawers, depth, height],
                     "top_thickness": self.worktop_m, "overhang": 0.025}]
        if drawers:
            stack_height = height - self.worktop_m
            fixtures += [
                {"name": "drawers", "type": "stack", "levels": ["drawer"] * 3,
                 "percentages": [0.42, 0.34, 0.24],
                 "pos": [(width - drawers) / 2, 0.01, stack_height / 2],
                 "size": [drawers - 0.012, depth - 0.055, stack_height]},
                {"name": "drawer_top", "type": "box",
                 "pos": [(width - drawers) / 2, 0, height - self.worktop_m / 2],
                 "size": [drawers - 0.006, depth, self.worktop_m]},
            ]
        if self.appliance in ("sink", "stovetop"):
            fixtures[0].update({
                "interior_obj": self.appliance, "obj_x_percent": 0.48, "obj_y_percent": 0.50,
            })
            fixtures.insert(0, {"name": self.appliance, "type": self.appliance})
        elif self.microwave_shelf_gap_m is not None:
            mw, md, _ = self.microwave_size_m
            shelf_w, shelf_d = min(width, mw + 0.15), min(depth, md + 0.10)
            shelf_z = height + self.microwave_shelf_gap_m
            fixtures.append({"name": "microwave_shelf", "type": "box",
                             "pos": [0, (depth - shelf_d) / 2, shelf_z],
                             "size": [shelf_w, shelf_d, 0.045]})
            for k, side in enumerate((-1.0, 1.0), 1):
                fixtures.append({"name": f"microwave_bracket_{k}", "type": "box",
                                 "pos": [side * (shelf_w / 2 - 0.08), depth / 2 - 0.07, shelf_z - 0.12],
                                 "size": [0.055, 0.14, 0.20]})
            fixtures.append({"name": "microwave", "type": "microwave", "size": list(self.microwave_size_m),
                             "align_to": "microwave_shelf", "side": "top", "alignment": "center",
                             "offset": [0.0, 0.0, 0.003]})
        elif self.appliance:
            fixtures.append({
                "name": self.appliance, "type": self.appliance,
                **({"size": list(self.microwave_size_m or (0.58, 0.43, None))}
                   if self.appliance == "microwave" else {}),
                "placement": {
                    "fixture": f"worktop_{self.name}",
                    "size": [min(0.98, width - drawers - 0.04), min(
                        depth - 0.03, max(0.56, self.microwave_size_m[1] + .14) if self.microwave_size_m else 0.56
                    )],
                    "pos": list(self.appliance_position_xy or (0.0, 0.5)), "rotation": [0.0, 0.0],
                },
            })
        if self.wall_cabinets:
            interval = width / self.wall_cabinets
            for i in range(self.wall_cabinets):
                fixtures.append({
                    "name": f"upper_cabinet_{i + 1}", "type": "hinge_cabinet",
                    "pos": [-width / 2 + (i + 0.5) * interval, depth / 2 - 0.20, height + 0.89],
                    "size": [min(interval - 0.035, 0.83), 0.38, 0.68],
                })
        return {"group_origin": [0, 0], "group_pos": list(self.position_m),
                "group_z_rot": math.radians(self.yaw_deg), "fixtures": fixtures}


@dataclass(frozen=True)
class ColdStorage:
    """A dimensioned, floor-standing native refrigerator with physical doors."""

    name: str
    kind: str
    position_m: tuple[float, float]
    yaw_deg: float
    size_m: tuple[float, float, float]

    @classmethod
    def from_dict(cls, value):
        fields(value, ("name", "kind", "position_m", "yaw_deg", "size_m"))
        name, kind = value["name"], value["kind"]
        if not isinstance(name, str) or not SLUG.fullmatch(name) or name == "room":
            raise ValueError("Cold storage needs a room-local furniture-group name")
        if kind not in ("bottom_freezer", "french_door", "side_by_side"):
            raise ValueError("Choose a supported native refrigerator door layout")
        size = tuple(vector(value["size_m"], 3, (0.55, 2.40)))
        if not (size[0] <= 1.22 and size[1] <= 1.05 and size[2] >= 1.48):
            raise ValueError("Cold storage needs plausible cabinet-scale dimensions")
        return cls(name, kind, tuple(vector(value["position_m"], 2, (-20, 20))),
                   vector([value["yaw_deg"]], 1, (-180, 180))[0], size)

    def to_dict(self):
        return {"name": self.name, "kind": self.kind, "position_m": list(self.position_m),
                "yaw_deg": self.yaw_deg, "size_m": list(self.size_m)}

    def native_group(self):
        return {"group_origin": [0, 0], "group_pos": list(self.position_m),
                "group_z_rot": math.radians(self.yaw_deg), "fixtures": [
                    {"name": "fridge", "type": f"fridge_{self.kind}",
                     "pos": [0, 0, self.size_m[2] / 2], "size": list(self.size_m)},
                ]}


def import_groups(layout, imports, source_groups):
    """Graft actual fixture descriptions with fresh native group namespaces."""
    result = deepcopy(layout)
    for spec in imports:
        if spec.name in result:
            raise ValueError(f"Furniture group {spec.name!r} already exists")
        key = spec.source_layout, spec.source_group
        if key not in source_groups:
            raise ValueError(f"Missing donor furniture group {key!r}")
        group = deepcopy(source_groups[key])
        fixtures = [row for sub in group.values() if isinstance(sub, list)
                    for row in sub if isinstance(row, dict)]
        if not fixtures or any(row.get("type") in ("wall", "floor") for row in fixtures):
            raise ValueError(f"Donor {key!r} must be a furniture block with no room-shell geometry")
        # The native builder attaches name-based references within the new namespace.
        group["group_origin"] = group.get("group_origin", [0.0, 0.0])
        group["group_pos"] = list(spec.position_m)
        group["group_z_rot"] = math.radians(spec.yaw_deg)
        result[spec.name] = group
    return result


def transform_groups(layout, transforms):
    """Keep appliance, cabinet, and alignment references within each native group."""
    result = deepcopy(layout)
    for edit in transforms:
        if edit.group not in result or not isinstance(result[edit.group], dict):
            raise ValueError(f"Unknown furniture group {edit.group!r}")
        group = result[edit.group]
        if not {"group_origin", "group_pos", "group_z_rot"} <= group.keys():
            raise ValueError(f"Furniture group {edit.group!r} has no native transform frame")
        start = group["group_pos"]
        if len(start) != 2:
            raise ValueError("Expected native group XY position")
        group["group_pos"] = [x + dx for x, dx in zip(start, edit.translation_m, strict=True)]
        group["group_z_rot"] += math.radians(edit.yaw_deg)
    return result


@dataclass(frozen=True)
class WindowOpening:
    side: str
    center_from_corner_m: float
    width_m: float
    height_m: float
    sill_m: float

    @classmethod
    def from_dict(cls, value):
        fields(value, ("side", "center_from_corner_m", "width_m", "height_m", "sill_m"))
        side = value["side"]
        if side not in ("rear", "left", "right"):
            raise ValueError("Choose a side or rear wall for the window")
        return cls(side, vector([value["center_from_corner_m"]], 1, (0.1, 10.0))[0],
                   vector([value["width_m"]], 1, (0.55, 2.75))[0],
                   vector([value["height_m"]], 1, (0.42, 1.60))[0],
                   vector([value["sill_m"]], 1, (0.72, 1.80))[0])

    def to_dict(self):
        return {"side": self.side, "center_from_corner_m": self.center_from_corner_m,
                "width_m": self.width_m, "height_m": self.height_m, "sill_m": self.sill_m}


@dataclass(frozen=True)
class RoomEnvelope:
    """Original dimensioned walls, floor, and entry built by the native fixture system."""

    size_m: tuple[float, float, float]
    entry_width_m: float
    windows: tuple[WindowOpening, ...] = ()

    @classmethod
    def from_dict(cls, value):
        fields(value, ("size_m", "entry_width_m"), ("windows",))
        size = sequence(value["size_m"], "room dimensions", maximum=3)
        if len(size) != 3:
            raise ValueError("Room dimensions need width, depth, and height")
        entry = value["entry_width_m"]
        if any(type(x) not in (int, float) or not isfinite(x) for x in (*size, entry)):
            raise ValueError("Original shell dimensions must be finite numbers")
        width, depth, height = [float(x) for x in size]
        if (
                not (3.5 <= width <= 10.0 and 3.5 <= depth <= 10.0 and 2.4 <= height <= 3.7)
                or not 0.95 <= entry <= min(2.5, width - 1.5)):
            raise ValueError("Original shell needs room-scale dimensions and a usable front entry")
        rows = value.get("windows", [])
        if not isinstance(rows, list) or len(rows) > 3:
            raise ValueError("Specify at most one opening on each side or rear wall")
        windows = tuple(WindowOpening.from_dict(item) for item in rows)
        if len({item.side for item in windows}) != len(windows):
            raise ValueError("Each window needs its own wall")
        for item in windows:
            limit = width if item.side == "rear" else depth
            if (item.center_from_corner_m - item.width_m / 2 < 0.16
                    or item.center_from_corner_m + item.width_m / 2 > limit - 0.16
                    or item.sill_m + item.height_m > height - 0.16):
                raise ValueError("Window must leave solid wall at both edges and above the opening")
        return cls((width, depth, height), float(entry), windows)

    def to_dict(self):
        return {"size_m": list(self.size_m), "entry_width_m": self.entry_width_m,
                **({"windows": [window.to_dict() for window in self.windows]} if self.windows else {})}

    def native_layout(self):
        width, depth, height = self.size_m
        half_entry = self.entry_width_m / 2
        wall_height = height / 2
        inner, outer = width / 2 - half_entry, width / 2 + half_entry
        parts = (
            ("rear", "back", width / 2, wall_height, [width / 2, 0.0, wall_height]),
            ("left", "left", depth / 2, wall_height, [0.0, -depth / 2, wall_height]),
            ("right", "right", depth / 2, wall_height, [width, -depth / 2, wall_height]),
            ("entry_left", "front", inner / 2, wall_height, [inner / 2, -depth, wall_height]),
            ("entry_right", "front", inner / 2, wall_height, [outer + inner / 2, -depth, wall_height]),
            ("entry_header", "front", half_entry, (height - 2.15) / 2,
             [width / 2, -depth, (height + 2.15) / 2]),
        )
        windows = {row.side: row for row in self.windows}
        all_parts, frames = [], []
        for key, side, length, tall, position in parts:
            if key not in windows:
                all_parts.append((key, side, length, tall, position))
                continue
            opening = windows[key]
            center, width_m, height_m, bottom = (
                opening.center_from_corner_m, opening.width_m, opening.height_m, opening.sill_m
            )
            first, last, top = center - width_m / 2, center + width_m / 2, bottom + height_m
            segments = (("before", 0., first, 0., height), ("after", last, 2 * length, 0., height),
                        ("sill", first, last, 0., bottom), ("header", first, last, top, height))
            for part, lo, hi, z0, z1 in segments:
                along, z = (lo + hi) / 2, (z0 + z1) / 2
                xyz = [along, 0., z] if key == "rear" else [position[0], -along, z]
                all_parts.append((f"{key}_window_{part}", side, (hi - lo) / 2, (z1 - z0) / 2, xyz))
            z = bottom + height_m / 2
            frames.append({"name": f"window_{key}", "type": "window", "size": [width_m, 0.04, height_m],
                           "pos": [center, None, z] if key == "rear" else [None, -center, z],
                           "attach_to": f"wall_{key}_window_sill"})
        walls = []
        for key, side, length, tall, position in all_parts:
            geom = {"name": f"wall_{key}", "type": "wall", "wall_side": side, "pos": position}
            walls += [{**geom, "size": [length, tall, 0.02]},
                      {**geom, "name": f"wall_{key}_backing", "backing": True,
                       "size": [length, tall, 0.10]}]
        floor = {"name": "floor_room", "type": "floor", "pos": [width / 2, -depth / 2, 0.0]}
        return {"room": {"walls": walls, "floor": [
            {**floor, "size": [width / 2, depth / 2, 0.02]},
            {**floor, "name": "floor_room_backing", "backing": True,
             "size": [width / 2, depth / 2, 0.10]},
        ], **({"windows": frames} if frames else {})}}


@dataclass(frozen=True)
class Room:
    name: str
    layout: int
    style: int
    edits: tuple[FixtureEdit, ...]
    transforms: tuple[GroupTransform, ...] = ()
    imports: tuple[GroupImport, ...] = ()
    stations: tuple[PrepStation, ...] = ()
    mug_preset: str | None = None
    envelope: RoomEnvelope | None = None
    mug_target_station: str | None = None
    mug_source_station: str | None = None
    tray_preset: str | None = None
    cold_storage: tuple[ColdStorage, ...] = ()
    transfer_distractors: int = 0
    breadbox_preset: str | None = None
    appearance_preset: str | None = None
    pantry_preset: str | None = None
    pantry_printed: bool = False
    dressing_finish: str | None = None
    drawer_pull: tuple[str,float,float] | None = None

    @classmethod
    def from_dict(cls, value):
        fields(value, ("name", "layout", "style"),
               ("fixture_edits", "group_transforms", "group_imports", "prep_stations",
                "mug_preset", "authored_envelope", "mug_target_station", "mug_source_station", "tray_preset",
                "cold_storage", "transfer_distractors", "breadbox_preset", "appearance_preset", "pantry_preset",
                "pantry_printed", "dressing_finish", "drawer_pull"))
        name = value["name"]
        if not isinstance(name, str) or not SLUG.fullmatch(name):
            raise ValueError("Room names are lowercase identifiers")
        raw = value.get("fixture_edits", [])
        if not isinstance(raw, list) or len(raw) > 100:
            raise ValueError("Use up to 100 explicit fixture edits per room")
        edits = tuple(FixtureEdit.from_dict(edit) for edit in raw)
        if len({edit.name for edit in edits}) != len(edits):
            raise ValueError("Each edited fixture must occur once per room")
        transforms = value.get("group_transforms", [])
        if not isinstance(transforms, list) or len(transforms) > 40:
            raise ValueError("Use up to 40 explicit furniture group transforms per room")
        transforms = tuple(GroupTransform.from_dict(edit) for edit in transforms)
        if len({edit.group for edit in transforms}) != len(transforms):
            raise ValueError("Each furniture group can be transformed once per room")
        imports = value.get("group_imports", [])
        if not isinstance(imports, list) or len(imports) > 20:
            raise ValueError("Use up to 20 explicit furniture imports per room")
        imports = tuple(GroupImport.from_dict(item) for item in imports)
        if len({item.name for item in imports}) != len(imports):
            raise ValueError("Each imported furniture group needs its own room-local name")
        stations = value.get("prep_stations", [])
        if not isinstance(stations, list) or len(stations) > 20:
            raise ValueError("Use up to 20 explicit prep stations per room")
        stations = tuple(PrepStation.from_dict(station) for station in stations)
        if len({station.name for station in stations}) != len(stations):
            raise ValueError("Each prep station needs its own room-local name")
        storage_rows = value.get("cold_storage", [])
        if not isinstance(storage_rows, list) or len(storage_rows) > 8:
            raise ValueError("Use up to eight explicit cold storage modules per room")
        storage = tuple(ColdStorage.from_dict(item) for item in storage_rows)
        authored_names = [group.name for group in (*stations, *storage, *imports)]
        if len(set(authored_names)) != len(authored_names):
            raise ValueError("Authored and imported groups require distinct room-local names")
        mug = value.get("mug_preset")
        if mug is not None:
            from .kitchen_cookware import WORKSHOP_MUGS

            if not isinstance(mug, str) or mug not in WORKSHOP_MUGS:
                raise ValueError("Choose an original handled vessel preset for the mug task")
        tray = value.get("tray_preset")
        if tray is not None:
            from .kitchen_serveware import serving_trays

            if not isinstance(tray, str) or tray not in {asset.name for asset in serving_trays()}:
                raise ValueError("Choose an original serving tray preset for the tray task")
        breadbox = value.get("breadbox_preset")
        if breadbox is not None:
            from .kitchen_breadboxes import breadboxes

            if not isinstance(breadbox, str) or breadbox not in {asset.name for asset in breadboxes()}:
                raise ValueError("Choose an original breadbox preset for the articulated countertop task")
        appearance = value.get("appearance_preset")
        if appearance is not None:
            from .kitchen_styles import PALETTES

            if (not isinstance(appearance, str) or appearance not in PALETTES
                    or "authored_envelope" not in value or not any(station.drawer_width_m for station in stations)):
                raise ValueError("Original palettes need an authored room, a drawer station, and a palette name")
        pantry = value.get("pantry_preset")
        printed = value.get("pantry_printed", False)
        if type(printed) is not bool or (printed and pantry is None):
            raise ValueError("Printed finishes need a valid pantry package")
        if pantry is not None:
            from .kitchen_pantry import pantry_packages

            if not isinstance(pantry, str) or pantry not in pantry_packages():
                raise ValueError("Choose an original pantry package preset")
        dressing = value.get("dressing_finish")
        if dressing is not None:
            from robogogogo.workbench.robocasa_dressing import FINISHES

            if not isinstance(dressing,str) or dressing not in FINISHES or not stations or "authored_envelope" not in value:
                raise ValueError("Room dressing needs a named finish and dimensioned authored worktops")
        pull = value.get("drawer_pull")
        if pull is not None:
            from robogogogo.workbench.robocasa_hardware import pull_profile

            banks = [station for station in stations if station.drawer_width_m]
            if not isinstance(pull,dict) or set(pull)!={"form","span_m","standoff_m"} or len(banks)!=1:
                raise ValueError("Original drawer pulls need one dimensioned native drawer bank")
            pull = (pull["form"],pull["span_m"],pull["standoff_m"])
            pull_profile(*pull)
            if pull[1]+.10>banks[0].drawer_width_m:
                raise ValueError("The original drawer pull needs mounting clearance on both sides")
        target_station = value.get("mug_target_station")
        if target_station is not None and (
            not isinstance(target_station, str) or target_station not in {station.name for station in stations}
        ):
            raise ValueError("Mug target must name a declared prep station")
        source_station = value.get("mug_source_station")
        if source_station is not None and (
            not isinstance(source_station, str)
            or source_station not in {station.name for station in stations}
            or source_station == target_station
        ):
            raise ValueError("Mug source must name a declared prep station distinct from the target")
        return cls(
            name,
            integer(value["layout"], 1, 60, "layout"),
            integer(value["style"], 1, 60, "style"),
            edits,
            transforms,
            imports,
            stations,
            mug,
            RoomEnvelope.from_dict(value["authored_envelope"]) if "authored_envelope" in value else None,
            target_station,
            source_station,
            tray,
            storage,
            integer(value.get("transfer_distractors", 0), 0, 4, "transfer distractor count"),
            breadbox,
            appearance,
            pantry,
            printed,
            dressing,
            pull,
        )

    def to_dict(self):
        return {
            "name": self.name,
            "layout": self.layout,
            "style": self.style,
            "fixture_edits": [edit.to_dict() for edit in self.edits],
            **(
                {"group_transforms": [edit.to_dict() for edit in self.transforms]}
                if self.transforms
                else {}
            ),
            **({"group_imports": [spec.to_dict() for spec in self.imports]} if self.imports else {}),
            **({"prep_stations": [s.to_dict() for s in self.stations]} if self.stations else {}),
            **({"mug_preset": self.mug_preset} if self.mug_preset else {}),
            **({"authored_envelope": self.envelope.to_dict()} if self.envelope else {}),
            **({"mug_target_station": self.mug_target_station} if self.mug_target_station else {}),
            **({"mug_source_station": self.mug_source_station} if self.mug_source_station else {}),
            **({"tray_preset": self.tray_preset} if self.tray_preset else {}),
            **({"cold_storage": [group.to_dict() for group in self.cold_storage]} if self.cold_storage else {}),
            **({"transfer_distractors": self.transfer_distractors} if self.transfer_distractors else {}),
            **({"breadbox_preset": self.breadbox_preset} if self.breadbox_preset else {}),
            **({"appearance_preset": self.appearance_preset} if self.appearance_preset else {}),
            **({"pantry_preset": self.pantry_preset} if self.pantry_preset else {}),
            **({"pantry_printed": True} if self.pantry_printed else {}),
            **({"dressing_finish":self.dressing_finish} if self.dressing_finish else {}),
            **({"drawer_pull":dict(zip(("form","span_m","standoff_m"),self.drawer_pull,strict=True))}
               if self.drawer_pull else {}),
        }

    def authored_geometry_key(self):
        return digest({
            key: value for key, value in self.to_dict().items()
            if key not in ("name", "layout", "style", "mug_preset", "mug_target_station", "mug_source_station",
                           "breadbox_preset", "appearance_preset", "pantry_preset", "pantry_printed", "dressing_finish")
        })


@dataclass(frozen=True)
class Suite:
    tasks: tuple[str, ...]
    training: tuple[Room, ...]
    evaluation: tuple[Room, ...]
    seeds: tuple[int, ...]
    camera_size: int
    robots: tuple[str, ...] = ("PandaOmron",)
    sensors: tuple[str, ...] = ("three-rgb",)
    holdout_objects: bool = False
    randomize_cameras: bool = False
    cotraining_cameras: bool = False
    external_camera_fov_deg: float | None = None

    @classmethod
    def from_dict(cls, value):
        fields(
            value,
            ("schema", "tasks", "training_rooms", "evaluation_rooms", "seeds"),
            ("camera_size", "robots", "sensor_profiles", "holdout_objects", "randomize_cameras",
             "cotraining_cameras", "external_camera_fov_deg"),
        )
        if value["schema"] != SCHEMA:
            raise ValueError(f"Unknown kitchen suite schema, expected {SCHEMA}")
        tasks = tokens(value["tasks"], "task", TASK, 1000)
        a, b = [
            tuple(Room.from_dict(r) for r in sequence(value[k], k, maximum=2500))
            for k in ("training_rooms", "evaluation_rooms")
        ]
        if len({r.name for r in a + b}) != len(a + b):
            raise ValueError("Room names are unique across the suite")
        if {r.layout for r in a} & {r.layout for r in b}:
            raise ValueError("Training and evaluation must use disjoint floor plans")
        if {r.authored_geometry_key() for r in a if r.envelope} & {
            r.authored_geometry_key() for r in b if r.envelope
        }:
            raise ValueError("Original room geometry must not cross the training and evaluation split")
        for rooms in (a, b):
            identities = {
                (
                    r.layout,
                    r.style,
                    digest(
                        {
                            "fixture_edits": [e.to_dict() for e in r.edits],
                            "group_transforms": [e.to_dict() for e in r.transforms],
                            "group_imports": [e.to_dict() for e in r.imports],
                            "prep_stations": [s.to_dict() for s in r.stations],
                            **({"mug_preset": r.mug_preset} if r.mug_preset else {}),
                            **({"authored_envelope": r.envelope.to_dict()} if r.envelope else {}),
                            **({"mug_target_station": r.mug_target_station} if r.mug_target_station else {}),
                            **({"mug_source_station": r.mug_source_station} if r.mug_source_station else {}),
                            **({"appearance_preset": r.appearance_preset} if r.appearance_preset else {}),
                            **({"pantry_preset": r.pantry_preset} if r.pantry_preset else {}),
                            **({"pantry_printed": True} if r.pantry_printed else {}),
                            **({"dressing_finish":r.dressing_finish} if r.dressing_finish else {}),
                            **({"drawer_pull":list(r.drawer_pull)} if r.drawer_pull else {}),
                        }
                    ),
                )
                for r in rooms
            }
            if len(identities) != len(rooms):
                raise ValueError("Do not count identical room definitions as separate rooms")
        seeds = tuple(
            integer(s, 0, 2**32 - 1, "seed")
            for s in sequence(value["seeds"], "seeds", maximum=1000)
        )
        if len(set(seeds)) != len(seeds):
            raise ValueError("Episode seeds must be distinct")
        robots = tokens(value.get("robots", ["PandaOmron"]), "robot", TASK, len(ROBOT_CAMERAS))
        if set(robots) - ROBOT_CAMERAS.keys():
            raise ValueError(f"Declare a native body binding from {tuple(ROBOT_CAMERAS)}")
        sensors = tokens(value.get("sensor_profiles", ["three-rgb"]), "sensor profile", SLUG,
                         len(SENSOR_VIEWS))
        if set(sensors) - SENSOR_VIEWS.keys():
            raise ValueError(f"Declare a native sensor profile from {tuple(SENSOR_VIEWS)}")
        holdout, camera_noise, cotraining = (
            value.get(key, False)
            for key in ("holdout_objects", "randomize_cameras", "cotraining_cameras")
        )
        if any(type(flag) is not bool for flag in (holdout, camera_noise, cotraining)):
            raise ValueError("Object and camera settings must be booleans")
        external_fov = value.get("external_camera_fov_deg")
        if external_fov is not None and (
            type(external_fov) not in (int, float) or not isfinite(external_fov)
            or not 35 <= external_fov <= 110
        ):
            raise ValueError("External camera field of view must be 35–110 degrees")
        return cls(
            tasks,
            a,
            b,
            seeds,
            integer(value.get("camera_size", 128), 32, 512, "camera size"),
            robots,
            sensors,
            holdout,
            camera_noise,
            cotraining,
            None if external_fov is None else float(external_fov),
        )

    def to_dict(self):
        return {
            "schema": SCHEMA,
            "tasks": list(self.tasks),
            "seeds": list(self.seeds),
            "training_rooms": [room.to_dict() for room in self.training],
            "evaluation_rooms": [room.to_dict() for room in self.evaluation],
            "camera_size": self.camera_size,
            **({"robots": list(self.robots)} if self.robots != ("PandaOmron",) else {}),
            **({"sensor_profiles": list(self.sensors)} if self.sensors != ("three-rgb",) else {}),
            **({"holdout_objects": True} if self.holdout_objects else {}),
            **({"randomize_cameras": True} if self.randomize_cameras else {}),
            **({"cotraining_cameras": True} if self.cotraining_cameras else {}),
            **({"external_camera_fov_deg": self.external_camera_fov_deg}
               if self.external_camera_fov_deg is not None else {}),
        }


def fixture_overrides(room, layout):
    """Build checked overrides for native KitchenArena without modifying vendor YAML."""
    overrides = {}
    fixtures = [
        row
        for group in layout.values()
        for members in group.values()
        if isinstance(members, list)
        for row in members
        if isinstance(row, dict)
    ]
    for edit in room.edits:
        matching = [row for row in fixtures if row.get("name") == edit.name]
        if len(matching) != 1:
            raise ValueError(f"{room.name} fixture {edit.name!r} matched {len(matching)} rows")
        fixture = matching[0]
        if edit.position_m is not None:
            if "pos" not in fixture or "placement" in fixture or "align_to" in fixture:
                raise ValueError(f"{edit.name} does not have an independent absolute pose")
            overrides[edit.name] = {"pos": list(edit.position_m)}
        else:
            if not isinstance(fixture.get("placement"), dict):
                raise ValueError(f"{edit.name} has no native surface placement rule")
            placement = deepcopy(fixture["placement"])
            placement["pos"] = list(edit.placement_xy)
            overrides[edit.name] = {"placement": placement}
    return overrides


class NativeCatalog:
    """Resolve the catalog from installed code and record the actual blueprint bytes."""

    def __init__(self):
        from importlib.metadata import version

        import robocasa
        import yaml
        from robocasa.models.scenes.scene_registry import get_layout_path, get_style_path
        from robocasa.utils import dataset_registry
        from robosuite.environments.base import REGISTERED_ENVS

        from .kitchen_tasks import HORIZONS, provide

        self.path = Path(robocasa.__file__).parent
        self.version = version("robocasa")
        self.yaml = yaml
        self.layout_path, self.style_path = get_layout_path, get_style_path
        self._layout_sources = {}
        self._style_hashes = {}
        self.registry = dataset_registry
        data = {**dataset_registry.ATOMIC_TASK_DATASETS, **dataset_registry.COMPOSITE_TASK_DATASETS}
        self.tasks = {
            name: (int(meta["horizon"]), REGISTERED_ENVS[name])
            for name, meta in data.items()
            if name in REGISTERED_ENVS and meta.get("horizon")
        }
        self.authored_tasks = {name: (HORIZONS[name], task) for name, task in provide().items()}
        self.tasks.update(self.authored_tasks)

    def _layout_source(self, identifier):
        if identifier not in self._layout_sources:
            raw = Path(self.layout_path(identifier)).read_bytes()
            self._layout_sources[identifier] = (self.yaml.safe_load(raw), hashlib.sha256(raw).hexdigest())
        return self._layout_sources[identifier]

    def resolve_room(self, room):
        if room.envelope:
            source = room.envelope.native_layout()
            layout_sha256 = digest(source)
        else:
            source, layout_sha256 = self._layout_source(room.layout)
        if room.style not in self._style_hashes:
            self._style_hashes[room.style] = file_hash(self.style_path(room.style))
        declared = {}
        sources = {}
        for spec in room.imports:
            donor, donor_hash = self._layout_source(spec.source_layout)
            if spec.source_group in donor:
                sources[spec.source_layout, spec.source_group] = donor[spec.source_group]
            declared[spec.name] = {**spec.to_dict(), "layout_sha256": donor_hash}
        authored = import_groups(source, room.imports, sources) if room.imports else dict(source)
        for station in (*room.stations, *room.cold_storage):
            if station.name in authored:
                raise ValueError(f"Furniture group {station.name!r} already exists")
            authored[station.name] = station.native_group()
        if room.transforms:
            authored = transform_groups(authored, room.transforms)
        record = {
            "layout_sha256": layout_sha256,
            "style_sha256": self._style_hashes[room.style],
            "overrides": fixture_overrides(room, authored),
        }
        if room.envelope:
            record["authored_envelope_sha256"] = digest(room.envelope.to_dict())
            record["layout_origin"] = "authored_envelope"
        if declared:
            record["imported_furniture"] = declared
        if room.transforms or room.imports or room.stations or room.cold_storage or room.envelope:
            record["room_blueprint"] = {
                "source_layout": room.layout,
                "layout": authored,
                "sha256": digest(authored),
            }
            if room.appearance_preset:
                from .kitchen_styles import palette_record

                appearance = palette_record(room.appearance_preset)
                record["room_blueprint"].update(appearance=appearance, appearance_sha256=digest(appearance))
            if room.dressing_finish:
                dressing = {"finish":room.dressing_finish,"station_names":[station.name for station in room.stations]}
                record["room_blueprint"].update(dressing=dressing,dressing_sha256=digest(dressing))
            if room.drawer_pull:
                bank = next(station for station in room.stations if station.drawer_width_m)
                form,span,reach = room.drawer_pull
                hardware = {"drawers":[{"fixture":f"drawers_{bank.name}_{i}","form":form,"span_m":span,"standoff_m":reach}
                                       for i in (1,2,3)]}
                record["room_blueprint"].update(drawer_hardware=hardware,drawer_hardware_sha256=digest(hardware))
        return record

    def supports(self, task, room):
        _, cls = self.tasks[task]
        return room.layout not in cls.EXCLUDE_LAYOUTS and room.style not in cls.EXCLUDE_STYLES


def compile_suite(suite, native):
    from .kitchen_tasks import (
        STATION_BREADBOX_TASK,
        STATION_CLOSE_TASK,
        STATION_DRAWER_MICROWAVE_TASK,
        STATION_MUG_TASK,
        STATION_OPEN_TASK,
        STATION_PANTRY_CLOSE_TASK,
        STATION_PANTRY_TASK,
        STATION_TRANSFER_CLOSE_TASK,
        STATION_TRAY_TASK,
    )

    missing = set(suite.tasks) - native.tasks.keys()
    if missing:
        raise ValueError(f"No registered native task with horizon for {', '.join(sorted(missing))}")
    pantry_tasks = {STATION_PANTRY_TASK,STATION_PANTRY_CLOSE_TASK}
    if (pantry_tasks.intersection(suite.tasks) and suite.holdout_objects
            and {r.pantry_preset for r in suite.training if r.pantry_preset}
            & {r.pantry_preset for r in suite.evaluation if r.pantry_preset}):
        raise ValueError("The pantry object holdout may not reuse an original package across splits")
    rooms = {r.name: native.resolve_room(r) for r in suite.training + suite.evaluation}
    groups, excluded = [], []
    for split, split_rooms in (("training", suite.training), ("evaluation", suite.evaluation)):
        for task, room, robot, sensor in product(suite.tasks, split_rooms, suite.robots, suite.sensors):
            key = f"{split}-{room.name}-{task}"
            if suite.robots != ("PandaOmron",):
                key = f"{key}-{robot}"
            if suite.sensors != ("three-rgb",):
                key = f"{key}-{sensor}"
            if not native.supports(task, room):
                excluded.append({"id": key, "reason": "Native task excludes layout or style"})
                continue
            specific = {}
            if task in (STATION_CLOSE_TASK, STATION_OPEN_TASK, STATION_DRAWER_MICROWAVE_TASK):
                drawers = [station for station in room.stations if station.drawer_width_m]
                if len(drawers) != 1:
                    excluded.append({"id": key, "reason": "Provide one prep station with drawers"})
                    continue
                specific["drawer_id"] = f"drawers_{drawers[0].name}_3"
                if task == STATION_DRAWER_MICROWAVE_TASK:
                    installed = [station for station in room.stations if station.appliance == "microwave"]
                    if len(installed) != 1:
                        excluded.append({"id": key, "reason": "Provide one native microwave workstation"})
                        continue
                    specific["microwave_id"] = f"microwave_{installed[0].name}"
            elif task in (STATION_MUG_TASK, STATION_TRANSFER_CLOSE_TASK):
                counter = room.mug_target_station or (room.stations[0].name if len(room.stations) == 1 else None)
                if counter is None or counter == room.mug_source_station:
                    excluded.append({"id": key, "reason": "Choose a mug target from the declared prep stations"})
                    continue
                specific["prep_counter_id"] = f"worktop_{counter}"
                if room.mug_source_station:
                    specific["source_counter_id"] = f"worktop_{room.mug_source_station}"
                if room.mug_preset:
                    specific["mug_preset"] = room.mug_preset
                if task == STATION_TRANSFER_CLOSE_TASK:
                    bank = next(station for station in room.stations if station.name == counter)
                    if not bank.drawer_width_m:
                        excluded.append({"id": key, "reason": "The transfer worktop needs a native drawer bank"})
                        continue
                    specific["drawer_id"] = f"drawers_{bank.name}_3"
            elif task in (STATION_TRAY_TASK, STATION_BREADBOX_TASK, *pantry_tasks):
                key_for_asset = {STATION_TRAY_TASK: "tray_preset", STATION_BREADBOX_TASK: "breadbox_preset",
                                 STATION_PANTRY_TASK: "pantry_preset",STATION_PANTRY_CLOSE_TASK:"pantry_preset"}[task]
                asset = getattr(room, key_for_asset)
                if not asset or not {"prep_station", "source_bench"} <= {
                    station.name for station in room.stations
                }:
                    excluded.append({"id": key, "reason": f"Provide {key_for_asset}, prep station, and source bench"})
                    continue
                specific.update(prep_counter_id="worktop_prep_station", source_counter_id="worktop_source_bench",
                                **{key_for_asset: asset})
                if task in pantry_tasks and room.pantry_printed:
                    specific["pantry_printed"] = True
                if task == STATION_PANTRY_CLOSE_TASK:
                    bank = next(station for station in room.stations if station.name == "prep_station")
                    if not bank.drawer_width_m:
                        excluded.append({"id": key, "reason": "The package worktop needs a native drawer bank"})
                        continue
                    specific["drawer_id"] = "drawers_prep_station_3"
            if task in (STATION_MUG_TASK, STATION_TRAY_TASK, STATION_PANTRY_TASK,
                        STATION_TRANSFER_CLOSE_TASK, STATION_PANTRY_CLOSE_TASK) and room.transfer_distractors:
                specific["transfer_distractors"] = room.transfer_distractors
            config = {
                "backend": "robocasa",
                "task": task,
                "instruction": task,
                "robots": [robot],
                "control_hz": 20,
                "max_steps": native.tasks[task][0],
                "cameras": [ROBOT_CAMERAS[robot][index] for index in SENSOR_VIEWS[sensor]],
                "camera_size": [suite.camera_size] * 2,
                "kwargs": {
                    **specific,
                    "layout_and_style_ids": [[room.layout, room.style]],
                    "update_fxtr_cfg_dict": rooms[room.name]["overrides"],
                    "obj_instance_split": "target" if suite.holdout_objects and split == "evaluation" else "pretrain",
                    "state_mode": "proprio",
                    **({"randomize_cameras": True} if suite.randomize_cameras else {}),
                    **({"use_cotraining_cameras": True} if suite.cotraining_cameras else {}),
                    **({"camera_vertical_fov_deg": {
                        ROBOT_CAMERAS[robot][index]: suite.external_camera_fov_deg
                        for index in SENSOR_VIEWS[sensor] if index < 2
                    }} if suite.external_camera_fov_deg is not None and
                        any(index < 2 for index in SENSOR_VIEWS[sensor]) else {}),
                    **(
                        {"room_blueprint": rooms[room.name]["room_blueprint"]}
                        if "room_blueprint" in rooms[room.name]
                        else {}
                    ),
                },
            }
            groups.append({"id": key, "split": split, "room": room.name,
                           "sensor_profile": sensor, "config": config})
    missing = set(product(("training", "evaluation"), suite.tasks, suite.robots, suite.sensors)) - {
        (g["split"], g["config"]["task"], g["config"]["robots"][0], g["sensor_profile"])
        for g in groups
    }
    if missing:
        raise ValueError(f"Tasks need at least one compatible room per split: {sorted(missing)}")
    dressing_source = {}
    if any(room.dressing_finish for room in suite.training+suite.evaluation):
        from robogogogo.workbench import robocasa_dressing

        dressing_source["dressing_source_sha256"] = file_hash(Path(robocasa_dressing.__file__))
    if any(room.drawer_pull for room in suite.training+suite.evaluation):
        from robogogogo.workbench import robocasa_hardware

        dressing_source["drawer_hardware_source_sha256"] = file_hash(Path(robocasa_hardware.__file__))
    return {
        "schema": PLAN,
        "provider": "RoboScenario rooms on native RoboCasa",
        "compiler_sha256": file_hash(__file__),
        **dressing_source,
        "robocasa_version": native.version,
        "authored_task_source_sha256": file_hash(Path(__file__).with_name("kitchen_tasks.py")),
        **({"cookware_source_sha256": file_hash(Path(__file__).with_name("kitchen_cookware.py"))}
           if STATION_MUG_TASK in suite.tasks or STATION_TRANSFER_CLOSE_TASK in suite.tasks else {}),
        **({"serveware_source_sha256": file_hash(Path(__file__).with_name("kitchen_serveware.py"))}
           if STATION_TRAY_TASK in suite.tasks else {}),
        **({"breadbox_source_sha256": file_hash(Path(__file__).with_name("kitchen_breadboxes.py"))}
           if STATION_BREADBOX_TASK in suite.tasks else {}),
        **({"pantry_source_sha256": file_hash(Path(__file__).with_name("kitchen_pantry.py"))}
           if pantry_tasks.intersection(suite.tasks) else {}),
        **({"pantry_print_source_sha256": file_hash(Path(__file__).with_name("kitchen_pantry_labels.py"))}
           if pantry_tasks.intersection(suite.tasks) and any(r.pantry_printed for r in suite.training+suite.evaluation)
           else {}),
        "registry_sha256": file_hash(native.registry.__file__),
        "suite": suite.to_dict(),
        "rooms": rooms,
        "groups": groups,
        "excluded": excluded,
        "episodes": len(groups) * len(suite.seeds),
    }


def write_json(path, payload):
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, indent=2, allow_nan=False) + "\n")


def run_compiled(plan, output, *, split, policy="zero", steps=None, policy_command=None):
    """Use the same native renderer, success checks, and recorder as RoboGoGoGo."""
    from robogogogo.workbench.contracts import TaskConfig
    from robogogogo.workbench.episodes import Episode
    from robogogogo.workbench.runner import run_suite

    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "plan.json", plan)
    rows = []
    for group in plan["groups"]:
        if split != "all" and group["split"] != split:
            continue
        config = TaskConfig.from_dict(group["config"])
        directory = output / group["id"]
        actual_steps = min(config.max_steps, steps) if steps else None
        run = run_suite(
            [config],
            plan["suite"]["seeds"],
            directory,
            policy=policy,
            policy_command=policy_command,
            max_steps=actual_steps,
        )
        for row in run["episodes"]:
            archive = row["episode"]
            receipt = None
            if row["error"] is None and archive:
                path = directory / Path(archive).name
                episode = Episode(path)
                receipt = {
                    "archive": str(path.relative_to(output)),
                    "sha256": file_hash(path),
                    "steps": episode.steps,
                }
                native = episode.spec.task_metadata
                if [native.get("layout_id"), native.get("style_id")] != config.kwargs[
                    "layout_and_style_ids"
                ][0]:
                    raise RuntimeError(f"{group['id']} did not execute its declared room")
                if (
                    "room_blueprint" in config.kwargs
                    and native.get("room_blueprint_sha256")
                    != config.kwargs["room_blueprint"]["sha256"]
                ):
                    raise RuntimeError(f"{group['id']} did not load its composed room blueprint")
            rows.append(
                {
                    **row,
                    "group": group["id"],
                    "room": group["room"],
                    "split": group["split"],
                    "archive_receipt": receipt,
                }
            )
    summary = {
        "schema": "roboscenario-kitchen-run-v1",
        "plan_sha256": digest(plan),
        "policy": "process" if policy_command else policy,
        "horizon_cap": steps,
        "scope": "Native task outcomes, not an official RoboCasa leaderboard run",
        "episodes": rows,
        "recordings": sum(bool(r["archive_receipt"]) for r in rows),
        "errors": sum(r["error"] is not None or not r["archive_receipt"] for r in rows),
        "successes": sum(r["success"] is True and r["error"] is None for r in rows),
    }
    write_json(output / "summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("catalog", help="List installed native tasks and their horizons")
    plan = sub.add_parser("plan", help="Compile a room and task suite without running physics")
    plan.add_argument("suite", type=Path)
    plan.add_argument("--output", type=Path, required=True)
    run = sub.add_parser("run", help="Evaluate a locked suite and retain native episode archives")
    run.add_argument("plan", type=Path)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--split", choices=("training", "evaluation", "all"), default="all")
    run.add_argument("--policy", choices=("zero", "random", "motion"), default="zero")
    run.add_argument("--policy-command", nargs=argparse.REMAINDER)
    run.add_argument("--steps", type=int, help="Optional shorter smoke-test cap")
    args = parser.parse_args(argv)
    native = NativeCatalog()
    if args.operation == "catalog":
        print(json.dumps({k: v[0] for k, v in sorted(native.tasks.items())}, indent=2))
        return 0
    if args.operation == "plan":
        compiled = compile_suite(Suite.from_dict(json.loads(args.suite.read_text())), native)
        write_json(args.output, compiled)
        print(
            f"Locked {compiled['episodes']} native episodes and {len(compiled['excluded'])} exclusions"
        )
        return 0
    if args.steps is not None:
        integer(args.steps, 1, 100_000, "step cap")
    compiled = json.loads(args.plan.read_text())
    if compiled != compile_suite(Suite.from_dict(compiled["suite"]), native):
        raise ValueError("The plan no longer matches the installed provider or blueprints")
    summary = run_compiled(
        compiled,
        args.output,
        split=args.split,
        policy=args.policy,
        steps=args.steps,
        policy_command=args.policy_command,
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "episodes"}, indent=2))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
