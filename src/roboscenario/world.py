"""Bounded, serializable scene authoring in metres; all objects have native geometry."""

import copy
import math
import re
from dataclasses import dataclass, field

import numpy as np

from .assets import registry

COLORS = {
    "red": [0.85, 0.08, 0.12, 1],
    "blue": [0.12, 0.36, 0.85, 1],
    "green": [0.12, 0.65, 0.38, 1],
    "yellow": [0.95, 0.68, 0.12, 1],
    "gray": [0.4, 0.46, 0.53, 1],
    "purple": [0.58, 0.23, 0.8, 1],
}
ASSETS = {
    "block": {"name": "Block", "size": [0.025, 0.025, 0.025], "dynamic": True},
    "cylinder": {"name": "Cylinder", "size": [0.024, 0.024, 0.04], "dynamic": True},
    "sphere": {"name": "Sphere", "size": [0.025, 0.025, 0.025], "dynamic": True},
    "brick": {"name": "Long brick", "size": [0.055, 0.023, 0.023], "dynamic": True},
    "tray": {"name": "Sorting tray", "size": [0.077, 0.077, 0.044], "dynamic": False},
    "barrier": {"name": "Low barrier", "size": [0.065, 0.012, 0.05], "dynamic": False},
}

# Meshes and textures remain in the installed robosuite package; none are vendored.
for key, label, size, native in [
    ("milk", "Milk carton", [0.025, 0.025, 0.085], "MilkObject"),
    ("bread", "Bread", [0.03, 0.03, 0.045], "BreadObject"),
    ("cereal", "Cereal box", [0.04, 0.03, 0.1], "CerealObject"),
    ("can", "Can", [0.025, 0.025, 0.06], "CanObject"),
    ("bottle", "Bottle", [0.0254, 0.0254, 0.082], "BottleObject"),
]:
    ASSETS[key] = {"name": label, "size": size, "dynamic": True, "native": native, "textured": True}

ASSETS.update(registry())
TARGETS = {"block": {"name": "Red block", "provider": "procedural"}}
for key in ("ycb_strawberry", "ycb_lemon", "ycb_orange"):
    TARGETS[key] = ASSETS[key]


def default_world(dual=False):
    return {
        "schema": "roboscenario-world-v1",
        "room": "lab",
        "objects": [
            {"id": "blue_cylinder", "kind": "cylinder", "color": "blue", "position": [0.28, -0.25]},
            {"id": "green_block", "kind": "block", "color": "green", "position": [0.28, 0.25]},
            {"id": "yellow_brick", "kind": "brick", "color": "yellow", "position": [-0.26, 0.28]},
        ],
        "variation": 0.015,
    }


@dataclass(frozen=True)
class World:
    objects: tuple = field(default_factory=tuple)
    room: str = "lab"
    variation: float = 0.015
    schema: str = "roboscenario-world-v1"

    def __post_init__(self):
        if self.schema != "roboscenario-world-v1" or self.room not in ("lab", "warehouse"):
            raise ValueError("Choose a supported world schema and lab/warehouse room")
        if (
            type(self.variation) not in (int, float)
            or not math.isfinite(self.variation)
            or not 0 <= self.variation <= 0.025
        ):
            raise ValueError("World variation must be 0–0.025 metres")
        if len(self.objects) > 16:
            raise ValueError("A workcell supports at most 16 authored objects")
        names = set()
        for obj in self.objects:
            if not isinstance(obj, dict) or set(obj) - {"id", "kind", "color", "position", "mass"}:
                raise ValueError("Unsupported asset fields")
            name = obj.get("id", "")
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name)
                or name in names
            ):
                raise ValueError("Each asset needs a distinct lowercase identifier")
            names.add(name)
            if obj.get("kind") not in ASSETS or obj.get("color") not in COLORS:
                raise ValueError("Choose an asset and color from the palette")
            pos = obj.get("position")
            if (
                not isinstance(pos, (list, tuple))
                or len(pos) != 2
                or any(type(x) not in (int, float) or not math.isfinite(x) for x in pos)
            ):
                raise ValueError("Asset position must be two finite numbers in metres")
            ext = ASSETS[obj["kind"]]["size"]
            margin = self.variation if ASSETS[obj["kind"]]["dynamic"] else 0
            if any(abs(pos[i]) + ext[i] + margin > 0.39 for i in (0, 1)):
                raise ValueError(f"Asset {name} extends outside the work table")
            if all(abs(pos[i]) < (0.21, 0.24)[i] + ext[i] + margin for i in (0, 1)):
                raise ValueError(
                    f"Asset {name} overlaps the reserved task workspace; place it near a table edge"
                )
            mass = obj.get("mass", 0.08)
            if type(mass) not in (int, float) or not math.isfinite(mass) or not 0.01 <= mass <= 1:
                raise ValueError("Asset mass must be 0.01–1 kg")
        for i, a in enumerate(self.objects):
            for b in self.objects[i + 1 :]:
                ea, eb = ASSETS[a["kind"]]["size"], ASSETS[b["kind"]]["size"]
                margin = sum(self.variation if ASSETS[o["kind"]]["dynamic"] else 0 for o in (a, b))
                if all(
                    abs(a["position"][k] - b["position"][k]) < ea[k] + eb[k] + margin + 0.01
                    for k in (0, 1)
                ):
                    raise ValueError(
                        f"Assets {a['id']} and {b['id']} overlap, including variation margins"
                    )

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError("World must be an object")
        value = copy.deepcopy(value)
        if not isinstance(value.get("objects", []), list):
            raise ValueError("World objects must be a list")
        value["objects"] = tuple(value.get("objects", []))
        try:
            return cls(**value)
        except TypeError as error:
            raise ValueError("Unsupported world fields") from error

    def to_dict(self):
        return {
            "schema": self.schema,
            "room": self.room,
            "variation": self.variation,
            "objects": copy.deepcopy(list(self.objects)),
        }

    def sample(self, seed):
        rng = np.random.default_rng(np.random.SeedSequence([seed, 739]))
        values = copy.deepcopy(list(self.objects))
        for obj in values:
            margin = self.variation if ASSETS[obj["kind"]]["dynamic"] else 0
            obj["position"] = (
                np.asarray(obj["position"]) + rng.uniform(-margin, margin, 2)
            ).tolist()
            obj.setdefault("mass", 0.08)
        return values


def world_presets():
    """Inspectable native prop layouts; applying one changes only the user's draft."""
    choices = {
        "produce": (
            "Produce bench",
            "lab",
            [
                ("ycb_apple", [0.3, -0.28]),
                ("ycb_orange", [0.3, 0.26]),
                ("ycb_strawberry", [-0.3, 0.28]),
            ],
        ),
        "pantry": (
            "Pantry packing",
            "warehouse",
            [
                ("ycb_sugar_box", [0.3, 0.27]),
                ("ycb_tomato_soup_can", [0.3, -0.28]),
                ("ycb_pudding_box", [-0.3, 0]),
            ],
        ),
    }
    result = {}
    for key, (name, room, props) in choices.items():
        world = {
            "schema": "roboscenario-world-v1",
            "room": room,
            "variation": 0.015,
            "objects": [
                {
                    "id": f"prop_{i}",
                    "kind": kind,
                    "color": ("blue", "green", "yellow")[i],
                    "mass": ASSETS[kind]["default_mass"],
                    "position": xy,
                }
                for i, (kind, xy) in enumerate(props)
            ],
        }
        result[key] = {"name": name, "world": World.from_dict(world).to_dict()}
    return result
