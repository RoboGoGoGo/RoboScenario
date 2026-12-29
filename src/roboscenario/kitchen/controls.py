"""Countertop controls driven by measured finger forces and joint motion."""

from math import cos, pi, sin
from random import Random

import roboassets as ra
from roboassets.model import Joint

from ..tasks import CONTROLS
from .finishes import BLUE, DARK, RED, STEEL, WHITE
from .handle import HandleStation
from .layout import worktop
from .station import Station, _adjust


def rotary(name):
    shelf = name == "carousel"
    radius = 0.134 if shelf else 0.073
    height = 0.051 if shelf else 0.044
    angle = pi / 2 if shelf else pi / 6
    center = (0, 0, height + 0.034)
    key = "dial"
    joint = Joint(
        key, (0, 0, -1), angle + 0.1, center, pivot=(0, 0, 0), damping=0.035, resistance=0.019
    )
    parts = [
        ra.Part("base", (0, 0, 0.015), (radius, 0.03), DARK),
        ra.Part(
            "turntable",
            (0, 0, (height + 0.032) / 2),
            (radius - 0.006, radius - 0.006, height - 0.032),
            STEEL,
            key,
            mass=0.18,
            visible=False,
        ),
        ra.Part(
            "surface",
            (0, 0, (height + 0.032) / 2),
            (radius - 0.005, height - 0.032),
            WHITE,
            key,
            collision=False,
        ),
        ra.Part("dial_pull", center, (0.046, 0.048, 0.068), BLUE, key, mass=0.065, bevel=0.006),
        ra.Part(
            "pointer",
            (0, -0.014, center[2] + 0.035),
            (0.004, 0.015, 0.002),
            WHITE,
            key,
            collision=False,
        ),
        ra.Part(
            "target",
            (-sin(angle) * (radius - 0.011), -cos(angle) * (radius - 0.011), height + 0.003),
            (0.012, 0.012, 0.005),
            RED,
            collision=False,
        ),
    ]
    if shelf:
        for i, color in enumerate((BLUE, RED, WHITE, STEEL)):
            x, y = 0.091 * cos(i * pi / 2), 0.091 * sin(i * pi / 2)
            parts.extend(
                (
                    ra.Part(
                        "jar_" + str(i),
                        (x, y, height + 0.034),
                        (0.028, 0.068),
                        color,
                        key,
                        collision=False,
                    ),
                    ra.Part(
                        "cap_" + str(i),
                        (x, y, height + 0.071),
                        (0.029, 0.008),
                        DARK,
                        key,
                        collision=False,
                    ),
                )
            )
    else:
        for i in range(12):
            x, y = -sin(i * pi / 6) * 0.053, -cos(i * pi / 6) * 0.053
            parts.append(
                ra.Part(
                    "minute_" + str(i),
                    (x, y, height + 0.001),
                    (0.002, 0.002),
                    DARK,
                    collision=False,
                )
            )
    return ra.Asset(name, parts, (joint,)), angle


def pushbutton(name):
    height = {"scale": 0.03, "kettle": 0.126}.get(name, 0.038)
    size = 0.012
    handle = (0, 0, height + 0.014)
    joint = Joint("button", (0, 0, -1), size, handle, damping=3.0, resistance=0.7)
    parts = [
        ra.Part(
            "button_pull",
            handle,
            (0.063, 0.039, 0.023),
            RED if name == "kettle" else BLUE,
            "button",
            mass=0.024,
            bevel=0.004,
        ),
        ra.Part("switch_base", (0, 0, height / 2), (0.108, 0.081, height), DARK, bevel=0.009),
    ]
    if name == "scale":
        parts.extend(
            [
                ra.Part("platform", (0, -0.123, 0.014), (0.184, 0.176, 0.028), STEEL, bevel=0.008),
                ra.Part("weight", (0, -0.123, 0.061), (0.046, 0.066), WHITE),
                ra.Part("display", (0, -0.055, 0.031), (0.076, 0.026, 0.005), DARK),
            ]
        )
    elif name == "kettle":
        parts.extend(
            [
                ra.Part("body", (0, -0.023, 0.065), (0.081, 0.13), STEEL, collision=False),
                ra.Part("lid", (0, -0.023, 0.13), (0.067, 0.008), DARK, collision=False),
                ra.Part("spout", (0.081, -0.023, 0.103), (0.06, 0.043, 0.036), STEEL, bevel=0.008),
                ra.Part("grip", (-0.113, -0.023, 0.073), (0.018, 0.028, 0.11), DARK, bevel=0.006),
                *(
                    ra.Part(
                        f"bridge_{i}", (-0.093, -0.023, z), (0.055, 0.026, 0.016), DARK, bevel=0.004
                    )
                    for i, z in enumerate((0.025, 0.12))
                ),
            ]
        )
    elif name == "light_switch":
        parts.append(
            ra.Part(
                "bulb", (0, 0, handle[2] + 0.012), (0.009, 0.002), WHITE, "button", collision=False
            )
        )
    else:
        for i in range(3):
            a = i * 2 * pi / 3
            parts.append(
                ra.Part(
                    f"blade_{i}",
                    (0.009 * cos(a), 0.009 * sin(a), handle[2] + 0.012),
                    (0.005, 0.002),
                    WHITE,
                    "button",
                    collision=False,
                )
            )
    return ra.Asset(name, parts, (joint,)), size


class ControlStation(HandleStation):
    def output(self, travel):
        """Map measured detents to controller outputs. No thermal or flow model."""
        engaged = travel >= self.goal * 0.95
        if self.action == "set_timer":
            return {"timer_seconds": round(3600 * travel / (2 * pi))}
        if self.action == "turn_carousel":
            return {"bay_index": round(travel / (pi / 2))}
        if self.action == "zero_scale":
            # The calibration weight is fixed to the platform during this task.
            return {"scale_reading_g": 0 if engaged else 250}
        channel = {
            "release_kettle": "lid_unlatched",
            "range_light": "light_enabled",
            "start_fan": "fan_enabled",
        }[self.action]
        return {channel: engaged}

    teacher = Station.teacher
    opening = 0.0
    closing = False

    def __init__(self, seed, room, target, design, *, cooking=True):
        self.seed, self.room, self.design = seed, room, design
        self.action = target.asset
        self.instruction = CONTROLS[self.action][1] + "."
        places = worktop(design, seed, ())
        if cooking:
            places = ra.cooking_setup(places)
        mug = next(p for p in places if p.name == "cortado_mug")
        base = next(p for p in places if p.name == "mobile_panda")
        self._mount(base)
        x = Random(seed).uniform(-0.158, -0.118)
        center = mug.center + base.root[:3, 0] * (x + 0.16)
        self.rotary = target.key in ("timer", "carousel")
        asset, self.goal = (rotary if self.rotary else pushbutton)(target.key)
        bank = ra.Place("control_" + target.key, asset, center, base.yaw)
        self.places = tuple(bank if p is mug else p for p in places)
        joint = asset.joints[0]
        self.component = bank, joint
        self.support = bank.name
        self.item = f"{bank.name}.{joint.name}"
        self.items = (self.item,)
        self.handle = self.initial_handle = (bank.root @ [*joint.handle, 1])[:3]
        grip = _adjust(
            self.arm.rig,
            self.arm.rig.poses["lift" if target.key == "kettle" else "grasp"],
            x + 0.16,
        )

        def pose(z, angle=0.0):
            q = grip.copy()
            q["torso"] += self.handle[2] + z - self.arm.points(q)["left_contact"][2]
            q["joint7"] += angle
            q["finger_joint1"] = -0.023 if not self.rotary else 0.0
            q["finger_joint2"] = -q["finger_joint1"]
            return self.arm.coordinates(q)

        self.start = pose(0.048)
        if self.rotary:
            self.grip_n = 5.0
            self.moves = [
                (pose(0), 125, False),
                (pose(0), 75, True),
                (pose(0, self.goal), 275, True),
                (pose(0, self.goal), 50, True),
                (pose(0, self.goal), 75, False),
                (pose(0.067, self.goal), 100, False),
            ]
        else:
            self.moves = [
                (pose(0.025), 75, False),
                (pose(0.011), 125, False),
                (pose(0.011), 50, False),
                (pose(0.048), 100, False),
            ]
        self.steps = sum(n for _, n, _ in self.moves)
        self._connect(())
