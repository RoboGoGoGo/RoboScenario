"""Declarative bounded robot programs: objects, goals, skills and seeded variations."""

import copy
import math
import re
from dataclasses import dataclass

import numpy as np

from .world import ASSETS, COLORS

RECIPE = "workcell-program-v1"
SCHEMA = "roboscenario-program-v1"
OBJECTS = ("block", "cylinder", "brick", "ycb_strawberry", "ycb_lemon", "ycb_orange")
SKILLS = {
    "reach": {
        "name": "Reach above",
        "goal": False,
        "timeout": 140,
        "description": "Reach a selected object's approach pose with the hand open.",
    },
    "pick": {
        "name": "Pick up",
        "goal": False,
        "timeout": 260,
        "description": "Establish a physical grasp and lift the selected object.",
    },
    "place": {
        "name": "Place into",
        "goal": True,
        "timeout": 300,
        "description": "Transport the held object, release inside a destination and retreat.",
    },
    "push": {
        "name": "Push to",
        "goal": True,
        "timeout": 500,
        "description": "Push an object along the table into a flat goal region and retreat.",
    },
}
VARIATION_LIMITS = {
    "position": 0.03,
    "mass": 0.3,
    "friction": 0.3,
    "lighting": 0.3,
    "camera": 0.025,
}


def default_program():
    return {
        "schema": SCHEMA,
        "objects": [
            {
                "id": "red_block",
                "kind": "block",
                "color": "red",
                "position": [-0.10, -0.14],
                "mass": 0.06,
                "friction": 1.0,
            },
            {
                "id": "green_block",
                "kind": "block",
                "color": "green",
                "position": [-0.08, 0.14],
                "mass": 0.06,
                "friction": 1.0,
            },
        ],
        "goals": [
            {"id": "blue_tray", "kind": "tray", "color": "blue", "position": [0.14, -0.14]},
            {"id": "green_zone", "kind": "region", "color": "green", "position": [0.14, 0.14]},
        ],
        "steps": [
            {"skill": "pick", "object": "red_block"},
            {"skill": "place", "object": "red_block", "goal": "blue_tray"},
            {"skill": "push", "object": "green_block", "goal": "green_zone"},
        ],
        "variation": {
            "position": 0.01,
            "mass": 0.1,
            "friction": 0.1,
            "lighting": 0.12,
            "camera": 0.005,
        },
    }


def _number(value, low, high, label):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be finite and in [{low}, {high}]")


def _position(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Program positions need two coordinates in metres")
    for coordinate in value:
        _number(coordinate, -0.32, 0.32, "Position")


@dataclass(frozen=True)
class Program:
    value: dict

    def __post_init__(self):
        value = copy.deepcopy(self.value)
        if (
            not isinstance(value, dict)
            or set(value) - {"schema", "objects", "goals", "steps", "variation", "room"}
            or value.get("schema") != SCHEMA
        ):
            raise ValueError("Expected roboscenario-program-v1 with objects, goals and steps")
        if value.setdefault("room", "lab") not in ("lab", "warehouse"):
            raise ValueError("Choose a lab or warehouse workcell")
        for key, minimum, maximum in (("objects", 1, 8), ("goals", 0, 6), ("steps", 1, 8)):
            if not isinstance(value.get(key), list) or not minimum <= len(value[key]) <= maximum:
                raise ValueError(f"Program needs {minimum}–{maximum} {key}")
        variation = value.setdefault("variation", {})
        if not isinstance(variation, dict) or set(variation) - VARIATION_LIMITS.keys():
            raise ValueError("Unsupported program variation")
        for key, maximum in VARIATION_LIMITS.items():
            _number(variation.setdefault(key, 0), 0, maximum, key + " variation")
        names, objects, goals, boxes = set(), {}, {}, []
        for key in ("objects", "goals"):
            for row in value[key]:
                if not isinstance(row, dict) or set(row) - {
                    "id",
                    "kind",
                    "color",
                    "position",
                    "mass",
                    "friction",
                }:
                    raise ValueError("Unsupported program object/goal fields")
                name = row.get("id")
                if (
                    not isinstance(name, str)
                    or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name)
                    or name in names
                ):
                    raise ValueError("Objects and goals need unique lowercase identifiers")
                names.add(name)
                if row.get("color") not in COLORS:
                    raise ValueError("Select a supported color")
                _position(row.get("position"))
                if key == "objects":
                    if row.get("kind") not in OBJECTS:
                        raise ValueError("Select a supported manipulable object")
                    _number(row.setdefault("mass", 0.06), 0.01, 0.7, "Object mass")
                    _number(row.setdefault("friction", 1.0), 0.1, 2, "Object friction")
                    margin = variation["position"]
                    size = np.array(ASSETS[row["kind"]]["size"][:2])
                    objects[name] = row
                else:
                    if (
                        row.get("kind") not in ("tray", "region")
                        or {"mass", "friction"} & row.keys()
                    ):
                        raise ValueError("Goals are fixed trays or flat regions")
                    margin, size = 0, np.array([0.077, 0.077])
                    goals[name] = row
                if any(
                    abs(row["position"][i]) + size[i] + margin > (0.27, 0.28)[i] for i in (0, 1)
                ):
                    raise ValueError(f"{name} extends outside the supported table bounds")
                for other, xy, ext in boxes:
                    if np.all(
                        np.abs(np.asarray(row["position"]) - xy) < size + margin + ext + 0.012
                    ):
                        raise ValueError(f"{name} overlaps {other}, including layout variation")
                boxes.append((name, np.array(row["position"]), size + margin))
        for rows in (value["objects"], value["goals"]):
            descriptors = [
                (row["kind"], "scan" if row["kind"].startswith("ycb_") else row["color"])
                for row in rows
            ]
            if len(set(descriptors)) != len(descriptors):
                raise ValueError(
                    "Use distinct kind/color pairs so instructions identify each task item"
                )
        held, last_goals = None, {}
        for row in value["steps"]:
            if not isinstance(row, dict) or set(row) - {
                "skill",
                "object",
                "goal",
                "attempts",
                "timeout",
            }:
                raise ValueError("Unsupported skill fields")
            skill, target = row.get("skill"), row.get("object")
            if skill not in SKILLS or target not in objects:
                raise ValueError("Each step needs a supported skill and a declared object")
            for key, low, high in (("attempts", 1, 3), ("timeout", 30, 600)):
                default = 2 if key == "attempts" else SKILLS[skill]["timeout"]
                count = row.setdefault(key, default)
                if type(count) is not int or not low <= count <= high:
                    raise ValueError(f"Skill {key} must be an integer in [{low}, {high}]")
            if SKILLS[skill]["goal"]:
                if row.get("goal") not in goals:
                    raise ValueError("Place/push steps need a declared destination")
            elif "goal" in row:
                raise ValueError("Reach/pick steps do not take a destination")
            if skill == "pick":
                if held:
                    raise ValueError("Place the held object before picking another")
                held = target
            elif skill == "place":
                if held != target:
                    raise ValueError("A place step must follow a pick of the same object")
                held = None
                last_goals[target] = row["goal"]
            else:
                if held:
                    raise ValueError("Place the held object before reaching or pushing")
                if skill == "push":
                    if (
                        objects[target]["kind"] not in ("block", "brick", "cylinder")
                        or goals[row["goal"]]["kind"] != "region"
                    ):
                        raise ValueError("Push supports procedural objects and flat goal regions")
                    if target in last_goals and goals[last_goals[target]]["kind"] == "tray":
                        raise ValueError("Pick an object out of a tray before pushing it")
                    last_goals[target] = row["goal"]
        object.__setattr__(self, "value", value)
        self.destinations  # Reject unfillable destinations before physics or downloads.
        self._check_push_paths()

    @property
    def destinations(self):
        """Deterministic nonoverlapping slots for up to four objects in a goal."""
        objects = {row["id"]: row for row in self.value["objects"]}
        result = {}
        for goal in self.value["goals"]:
            names = list(
                dict.fromkeys(
                    row["object"] for row in self.value["steps"] if row.get("goal") == goal["id"]
                )
            )
            if not names:
                continue
            if len(names) > 4:
                raise ValueError("A destination supports at most four task objects")
            size = np.max([ASSETS[objects[name]["kind"]]["size"][:2] for name in names], axis=0)
            room = 0.071 - size - 0.008
            if np.any(room < 0):
                raise ValueError("Object does not fit its destination")
            if len(names) == 1:
                offsets = [np.zeros(2)]
            elif len(names) == 2:
                axis = int(np.argmax(room))
                if 2 * room[axis] <= 2 * size[axis] + 0.012:
                    raise ValueError("Destination cannot fit these objects; add another goal")
                offset = np.zeros(2)
                offset[axis] = room[axis]
                offsets = [-offset, offset]
            else:
                if np.any(2 * room <= 2 * size + 0.012):
                    raise ValueError("Destination cannot fit these objects; add another goal")
                offsets = [room * np.array(sign) for sign in ((-1, -1), (1, 1), (-1, 1), (1, -1))]
            for name, offset in zip(names, offsets, strict=False):
                result[goal["id"] + ":" + name] = (np.asarray(goal["position"]) + offset).tolist()
        return result

    def _check_push_paths(self):
        positions = {row["id"]: np.array(row["position"]) for row in self.value["objects"]}
        sizes = {
            row["id"]: np.array(ASSETS[row["kind"]]["size"][:2]) for row in self.value["objects"]
        }
        walls = {
            row["id"]: np.array(row["position"])
            for row in self.value["goals"]
            if row["kind"] == "tray"
        }
        margin = 2 * self.value["variation"]["position"] + 0.012
        for step in self.value["steps"]:
            if "goal" not in step:
                continue
            target = np.array(self.destinations[step["goal"] + ":" + step["object"]])
            if step["skill"] == "push":
                start = positions[step["object"]]
                delta = target - start
                if np.linalg.norm(delta) < 0.08:
                    raise ValueError("Push destination must be at least 8 cm from its source")
                for name, xy in {**positions, **walls}.items():
                    if name == step["object"]:
                        continue
                    t = np.clip(np.dot(xy - start, delta) / np.dot(delta, delta), 0, 1)
                    extent = sizes[name] if name in sizes else np.array([0.077, 0.077])
                    if (
                        np.linalg.norm(xy - start - t * delta)
                        < np.linalg.norm(sizes[step["object"]]) + np.linalg.norm(extent) + margin
                    ):
                        raise ValueError(
                            f"Push path intersects {name}; move it or choose another sequence"
                        )
            positions[step["object"]] = target

    def check_world(self, world):
        """Decoration is physical too: reject initial overlaps with task geometry."""
        for prop in world.objects:
            extent = np.array(ASSETS[prop["kind"]]["size"][:2])
            for row in self.value["objects"] + self.value["goals"]:
                task_extent = (
                    np.array(ASSETS[row["kind"]]["size"][:2])
                    if row in self.value["objects"]
                    else np.array([0.077, 0.077])
                )
                if np.all(
                    np.abs(np.array(prop["position"]) - row["position"])
                    < extent
                    + task_extent
                    + world.variation
                    + self.value["variation"]["position"]
                    + 0.012
                ):
                    raise ValueError(f"World prop {prop['id']} overlaps program item {row['id']}")

    def to_dict(self):
        return copy.deepcopy(self.value)

    def sample(self, seed):
        value = self.to_dict()
        rng = np.random.default_rng(np.random.SeedSequence([seed, 28917]))
        limits = value["variation"]
        for row in value["objects"]:
            row["position"] = (
                np.asarray(row["position"])
                + rng.uniform(-limits["position"], limits["position"], 2)
            ).tolist()
            for key in ("mass", "friction"):
                row[key] *= float(rng.uniform(1 - limits[key], 1 + limits[key]))
        value["placement_slots"] = self.destinations
        value["sampled_visuals"] = {
            "light_scale": float(rng.uniform(1 - limits["lighting"], 1 + limits["lighting"])),
            "camera_offset": rng.uniform(-limits["camera"], limits["camera"], 3).tolist(),
        }
        return value

    @property
    def instruction(self):
        objects = {row["id"]: row for row in self.value["objects"]}
        goals = {row["id"]: row for row in self.value["goals"]}

        def label(row):
            if row["kind"].startswith("ycb_"):
                return ASSETS[row["kind"]]["name"].replace("YCB · ", "").lower()
            return row["color"] + " " + ("zone" if row["kind"] == "region" else row["kind"])

        words = []
        for step in self.value["steps"]:
            skill = step["skill"]
            if skill == "place":
                words.append("place in " + label(goals[step["goal"]]))
            elif skill == "push":
                words.append(
                    "push " + label(objects[step["object"]]) + " to " + label(goals[step["goal"]])
                )
            else:
                words.append(
                    ("reach above " if skill == "reach" else "pick ")
                    + label(objects[step["object"]])
                )
        return "; ".join(words).capitalize() + "."

    @property
    def asset_locks(self):
        return {
            row["kind"]: ASSETS[row["kind"]]["archive_sha256"]
            for row in self.value["objects"]
            if ASSETS[row["kind"]].get("provider") == "ycb"
        }


def program_presets():
    mixed = default_program()
    sort = default_program()
    sort["objects"][1].update(id="green_cylinder", kind="cylinder")
    sort["goals"][1].update(id="yellow_tray", kind="tray", color="yellow")
    sort["steps"] = [
        {"skill": "pick", "object": "red_block"},
        {"skill": "place", "object": "red_block", "goal": "blue_tray"},
        {"skill": "pick", "object": "green_cylinder"},
        {"skill": "place", "object": "green_cylinder", "goal": "yellow_tray"},
    ]
    shared = default_program()
    shared["goals"] = [{"id": "blue_tray", "kind": "tray", "color": "blue", "position": [0.14, 0]}]
    shared["steps"] = [
        {"skill": "pick", "object": "red_block"},
        {"skill": "place", "object": "red_block", "goal": "blue_tray"},
        {"skill": "pick", "object": "green_block"},
        {"skill": "place", "object": "green_block", "goal": "blue_tray"},
    ]
    push = default_program()
    push["goals"][0].update(kind="region", id="blue_zone")
    push["steps"] = [
        {"skill": "push", "object": "red_block", "goal": "blue_zone"},
        {"skill": "push", "object": "green_block", "goal": "green_zone"},
    ]
    return {
        "sort-and-push": {"name": "Sort and push", "program": mixed},
        "two-object-sort": {"name": "Sort different shapes", "program": sort},
        "shared-tray": {"name": "Pack a shared tray", "program": shared},
        "push-two": {"name": "Push to two regions", "program": push},
    }
