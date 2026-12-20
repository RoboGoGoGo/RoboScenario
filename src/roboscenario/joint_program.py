"""Replay named joint commands on a saved assembly, with no task-specific sensor code."""

from dataclasses import replace

import numpy as np
from roboassets.robots import Robot, load_robot
from roboassets.solids import body_frame
from robophysics.mounted_sensors import probe_loads

from .asset_room import from_environment

FORMAT = "roboscenario.joint-program/1"


class JointProgram:
    """One resettable fixed-base joint tree. Track solver state or prescribed positions."""

    def __init__(self, doc, archive):
        if archive is None:
            raise ValueError("A joint program requires its layout archive")
        self.room = from_environment(doc["layout"], archive=archive)
        self.places = self.room.places
        self.base = next((p for p in self.places if p.name == doc["instance"]), None)
        if self.base is None:
            raise ValueError("Missing joint program placement")
        self.hz = doc["control_hz"]
        if type(self.hz) is not int or self.hz <= 0:
            raise ValueError("Expected positive integer control_hz")
        self.action = doc["action"]
        others = [p for p in self.places if p is not self.base]
        self.focus = [p.name for p in others if p.asset.movable or p.asset.joints]
        tree = Robot.from_description(self.base.asset, doc["tree"]) if "tree" in doc else None
        self.session = None
        self.world = None
        if self.action == "joint_effort":
            self.session = self.room.mount_arm(
                self.base.name, dt=1 / self.hz, link_contacts=True, rig=tree
            )
            self.world = self.session.world
            self.contact_parts = self.session.contact_parts
            self.rig = self.session.arm.rig
            self.joints = list(self.session.arm.physics.joint_names)
            self.stationary = [p for p in others if p.name not in self.focus]
            self.inverse = {
                p.name: np.linalg.inv(body_frame(p.asset)[0]) for p in others if p.asset.movable
            }
        elif self.action == "joint_position":
            model = tree or load_robot(self.base.asset.name)
            if replace(model.asset, sensors=self.base.asset.sensors) != self.base.asset:
                raise ValueError("Placed assembly differs from reference joint geometry")
            self.rig = replace(model, asset=self.base.asset)
            self.joints = [joint.name for joint in model.joints]
            self.stationary = others
        else:
            raise ValueError("Expected joint_effort or joint_position")
        self.axes = {j.name: j for j in self.rig.joints}

    def visuals(self):
        return self.room.visuals(label_resolution=0)

    def execute(self, attempt):
        name = attempt["joint"]
        target = attempt["target"]
        tolerance = attempt["tolerance"]
        commands = attempt["commands"]
        if (
            name not in self.axes
            or type(target) not in (int, float)
            or not self.axes[name].lower <= target <= self.axes[name].upper
            or type(tolerance) not in (int, float)
            or not 0 < tolerance < np.inf
            or not isinstance(commands, list)
            or not commands
        ):
            raise ValueError("Invalid joint target or empty commands")
        if self.session:
            self.states = [self.world.reset()]
            self.loads = np.zeros((len(commands) + 1, len(self.contact_parts), 4))
        else:
            self.states = [
                {"arm.q": np.zeros(len(self.joints)), "arm.v": np.zeros(len(self.joints))}
            ]
        actions = []
        for i, cmd in enumerate(commands, 1):
            if (
                not isinstance(cmd, dict)
                or cmd.keys() - self.axes.keys()
                or any(type(x) not in (int, float) or not np.isfinite(x) for x in cmd.values())
            ):
                raise ValueError("Expected finite commands for named joints")
            values = np.array([cmd.get(j, 0) for j in self.joints], dtype=float)
            if self.session:
                state = self.session.step(cmd)
                self.loads[i] = probe_loads(self.world)
            else:
                self.rig.transforms(cmd)
                state = {"arm.q": values, "arm.v": (values - self.states[-1]["arm.q"]) * self.hz}
            self.states.append(state)
            actions.append(values)
        error = abs(float(self.states[-1]["arm.q"][self.joints.index(name)]) - target)
        unit = "rad" if self.axes[name].kind == "revolute" else "m"
        row = {
            "instruction": f"Move {name} to {target} {unit} within {tolerance} {unit}.",
            "controller": "supplied",
        }
        return self, row, np.stack(actions), {"passed": error <= tolerance, "joint_error": error}

    def pose(self, tick, view):
        self.state = self.states[tick]
        q = self.state["arm.q"]
        self.roots = {}
        if self.session:
            for name, local in self.inverse.items():
                body = np.eye(4)
                body[:3, 3] = self.state[self.world.key(name + ".body", "position")]
                body[:3, :3] = self.state[self.world.key(name + ".body", "rotation")]
                self.roots[name] = body @ local
            if view is not None:
                view.update(self.world, self.state)
            bounded = np.clip(q, *self.session.arm.physics.limits.T)
        else:
            bounded = q
        positions = dict(zip(self.joints, bounded, strict=True))
        if view is not None:
            view.set_robot(self.base.name, self.rig, positions)
        return self.base.root, positions, {"q": q, "v": self.state["arm.v"]}
