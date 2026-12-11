"""Actuated jaw fixture for native cloth contact, hold and release checks.

The controller only changes joint references. No cloth vertices are pinned,
welded, repositioned or attached to the fixture. This is not a robot policy.
"""

import time
from xml.etree import ElementTree as ET

from .cloth_scene import ClothScene


class ClothGripScene(ClothScene):
    mode = "cloth-grip"

    def __init__(self):
        self.phase, self.plan, self.phase_tick = "idle", [], 0
        self.reference_height = None
        super().__init__()

    def initialize(self, xml):
        root = ET.fromstring(xml)
        world, actuators = root.find("worldbody"), root.find("actuator")
        body = ET.SubElement(world, "body", name="jaw_fixture", pos=".055 -.40 .89")
        for name, axis, limit in (
            ("jaw_lift", "0 0 1", "0 .45"),
            ("jaw_retract", "1 0 0", "0 .55"),
            ("jaw_approach", "0 1 0", "0 .24"),
        ):
            ET.SubElement(
                body, "joint", name=name, type="slide", axis=axis, range=limit, damping="2"
            )
            ET.SubElement(
                actuators,
                "position",
                joint=name,
                kp="2000",
                kv="40",
                ctrlrange=limit,
                forcerange="-15 15",
            )
        ET.SubElement(
            body,
            "geom",
            name="jaw_palm",
            type="box",
            pos="0 -.06 0",
            size=".04 .01 .01",
            mass=".12",
            rgba=".25 .28 .29 1",
        )
        for sign in (-1, 1):
            finger = ET.SubElement(body, "body", name=f"finger_{sign}", pos=f"{sign * 0.035} 0 0")
            name = f"finger_drive_{sign}"
            ET.SubElement(
                finger,
                "joint",
                name=name,
                type="slide",
                axis=f"{-sign} 0 0",
                range="0 .035",
                damping="1",
            )
            ET.SubElement(
                finger,
                "geom",
                name=f"finger_pad_{sign}",
                type="box",
                pos="0 -.015 0",
                size=".005 .045 .025",
                mass=".03",
                friction=".9 .01 .001",
                rgba=".16 .19 .2 1",
                solref=".004 1",
                solimp=".99 .999 .0001",
            )
            ET.SubElement(
                actuators,
                "position",
                joint=name,
                kp="800",
                kv="5",
                ctrlrange="0 .035",
                forcerange="-15 15",
            )
        super().initialize(ET.tostring(root, encoding="unicode"))
        self.finger_ids = {self.model.geom(f"finger_pad_{sign}").id for sign in (-1, 1)}
        self.hand_ids = self.finger_ids | {self.model.geom("jaw_palm").id}

    def queue(self, plan):
        self.plan = list(plan)
        self.phase, _, _ = self.plan[0]
        self.phase_tick = 0
        self.phase_start = self.data.ctrl[1:].copy()

    def command(self, value):
        if value == {"action": "grip"}:
            if self.phase != "idle":
                raise ValueError("Reset the cloth fixture before starting another grip.")
            self.queue(
                [
                    ("settling", 120, [0, 0, 0, 0, 0]),
                    ("approaching", 80, [0, 0, 0.22, 0, 0]),
                    ("closing", 60, [0, 0, 0.22, 0.03, 0.03]),
                    ("withdrawing", 200, [0, 0.45, 0.22, 0.03, 0.03]),
                    ("lifting", 150, [0.4, 0.45, 0.22, 0.03, 0.03]),
                    ("holding", 50, [0.4, 0.45, 0.22, 0.03, 0.03]),
                    ("held", None, [0.4, 0.45, 0.22, 0.03, 0.03]),
                ]
            )
            return self.frame()
        if value == {"action": "release"}:
            lift, withdraw, approach = self.data.ctrl[1:4]
            self.queue(
                [
                    ("opening", 30, [lift, withdraw, approach, 0, 0]),
                    ("releasing", 120, [lift, withdraw, 0, 0, 0]),
                    ("released", None, [lift, withdraw, 0, 0, 0]),
                ]
            )
            return self.frame()
        if value == {"action": "reset"}:
            self.phase, self.plan, self.phase_tick = "idle", [], 0
            self.reference_height = None
        elif "target" in value:
            raise ValueError("Use the cloth fixture's grip and release controls.")
        return super().command(value)

    def advance(self, n):
        if type(n) is not int or not 1 <= n <= 10:
            raise ValueError("Choose one to ten native steps.")
        started = time.monotonic()
        for _ in range(n):
            if self.plan:
                _, ticks, target = self.plan[0]
                self.phase_tick += 1
                weight = 1 if ticks is None else min(1, self.phase_tick / ticks)
                self.data.ctrl[1:] = (
                    self.phase_start + (self.np.asarray(target) - self.phase_start) * weight
                )
            super().advance(1)
            if self.plan and ticks is not None and self.phase_tick >= ticks:
                if self.phase == "settling":
                    self.reference_height = float(self.data.flexvert_xpos[:, 2].mean())
                self.queue(self.plan[1:])
        self.step_seconds = (time.monotonic() - started) / n

    def grip_state(self):
        touched, supports = set(), set()
        for contact in self.data.contact:
            if any(i >= 0 for i in contact.flex) and contact.dist < 0.0005:
                for geom in contact.geom:
                    if geom in self.finger_ids:
                        touched.add(int(geom))
                    if geom >= 0 and geom not in self.hand_ids:
                        supports.add(self.model.geom(int(geom)).name)
        height = float(self.data.flexvert_xpos[:, 2].mean())
        lift = height - self.reference_height if self.reference_height is not None else 0
        return dict(
            phase=self.phase,
            opposing_pad_contacts=len(touched),
            external_supports=sorted(supports),
            unsupported=not supports,
            lift_m=lift,
            mean_height_m=height,
            held=len(touched) == 2 and not supports and lift > 0.1,
        )

    def frame(self):
        result = super().frame()
        result["grip"] = self.grip_state()
        result["metrics"]["fixture_position"] = float(self.data.joint("jaw_lift").qpos[0])
        return result
