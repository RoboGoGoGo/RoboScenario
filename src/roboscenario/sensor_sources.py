"""Restore verified motion at native control ticks without exposing scorer state to a learner."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import roboassets as ra
from roboassets.solids import body_frame
from robophysics.camera import Pinhole

from . import joint_program, mobile_trials, scara_trials
from .room_rgbd_capture import local_file, sha256


class Mobile:
    rig = None
    action = "wheel_radians"

    def __init__(self, lane, hz):
        self.lane = lane
        self.places = lane.room.places
        self.base = lane.robot
        self.hz = hz
        moving = {self.base.name, *(p.name for p in lane.cargo)}
        self.stationary = [p for p in lane.room.places if p.name not in moving]
        self.focus = [p.name for p in lane.cargo] or [lane.dock.name]
        self.world = lane.room.world()
        self.inverse = {p.name: np.linalg.inv(body_frame(p.asset)[0]) for p in lane.cargo}

    def visuals(self):
        return self.lane.room.visuals(label_resolution=0)

    def legacy_observer(self):
        r = self.base.root[:3, :3]
        center = self.base.center + r @ (0, self.lane.distance_m / 2, 0.55)
        return Pinhole(320, 200, center + r @ (2.42, -3.24, 1.65), center, fovy=43)

    def pose(self, tick, view):
        a = self.attempt
        delta = np.subtract(a["centers_m"][tick], self.base.center)
        root = self.base.root
        root[:3, 3] += delta
        state = self.world.observe()
        state[self.world.key(self.base.name + ".body", "position")] += delta
        self.roots = {}
        for p in self.lane.cargo:
            name = p.name + ".body"
            pos = self.world.key(name, "position")
            rot = self.world.key(name, "rotation")
            if "payload" in a:
                data = a["payload"]["items"][p.name]
                state[pos] = data["position_m"][tick] + delta
                state[rot] = np.asarray(data["rotation"][tick])
            else:
                state[pos] += delta
            body = np.eye(4)
            body[:3, 3], body[:3, :3] = state[pos], state[rot]
            self.roots[p.name] = body @ self.inverse[p.name]
        self.state = state
        if view is not None:
            view.update(self.world, state)
        return root, None, {}


class Relay:
    action = "joint_effort"
    drive = None

    def __init__(self, report, archive=None):
        from .scara import RelayBench

        bench = RelayBench()
        self.bench = bench
        self.contact_parts = bench.contact_parts
        self.places = [bench.table, bench.arm.base, *bench.objects]
        self.stationary = [bench.table]
        self.inverse = {p.name: np.linalg.inv(body_frame(p.asset)[0]) for p in bench.objects}
        self.base = bench.arm.base
        self.world = bench.world
        self.rig = bench.arm.rig
        if archive is not None:
            from .asset_inputs import environment_names, load_layout

            (layout,) = environment_names(archive)
            saved = {p.name: p for p in load_layout(layout, archive=archive)}
            if set(saved) != {p.name for p in self.places} or any(
                replace(p, asset=replace(p.asset, sensors=saved[p.name].asset.sensors))
                != saved[p.name]
                for p in self.places
            ):
                raise ValueError("A replay layout may change only the installed sensors")
            self.places = [saved[p.name] for p in self.places]
            self.base = saved[self.base.name]
            self.stationary = [saved[bench.table.name]]
            self.rig = replace(self.rig, asset=self.base.asset)
        self.focus = list(report["objects"])
        self.bodies = self.focus
        self.joints = report["joints"]
        self.hz = round(1 / report["dt_s"])

    def visuals(self):
        return ra.Visuals(self.places, label_resolution=0)

    def legacy_observer(self):
        return Pinhole(320, 200, (0.68, -0.89, 1.54), (0.08, 0, 0.88), fovy=42)

    def pose(self, tick, view):
        a = self.arrays
        q = a["q"][tick]
        # The solver permits roundoff at hard joint stops. Store original measurements.
        bounded = np.clip(q, *self.bench.arm.physics.limits.T)
        positions = dict(zip(self.joints, bounded, strict=True))
        state = self.world.observe()
        for i, name in enumerate(self.bodies):
            for channel in ("position", "rotation"):
                state[self.world.key(name + ".body", channel)] = a[channel][tick, i]
        if getattr(self, "component", None):
            state[self.world.key(self.bench.item, "q")] = self.travel[tick]
            for joint, travel in self.secondary_joints:
                name = f"{self.component[0].name}.{joint.name}"
                state[self.world.key(name, "q")] = travel[tick]
        for p, joint, values in getattr(self, "route_joints", ()):
            state[self.world.key(f"{p.name}.{joint.name}", "q")] = values[tick]
        self.state = state
        self.roots = {}
        for i, name in enumerate(self.bodies):
            body = np.eye(4)
            body[:3, 3], body[:3, :3] = a["position"][tick, i], a["rotation"][tick, i]
            self.roots[name] = body @ self.inverse[name]
        root, rig = self.base.root, self.rig
        if self.drive:
            from .kitchen.drive import DrivenRig

            chassis = a["odometry"][tick] if "odometry" in a else q
            root = self.drive.root(chassis)
            rig = DrivenRig(self.rig, self.drive.relative_pose(chassis))
        if view is not None:
            self._update_visuals(view, state)
            view.set_robot(self.base.name, rig, positions)
        return root, positions, {"q": q, "v": a["v"][tick]}

    def _update_visuals(self, view, state):
        view.update(self.world, state)


class KitchenArm(Relay):
    """Render all native placements, holding scenery outside the contact solver at reset."""

    def visuals(self):
        from .kitchen.extended import visual_options

        return ra.Visuals(self.places, label_resolution=0, **visual_options(self.places))

    def __init__(self, station, arrays):
        from .kitchen import DT

        self.bench = station
        self.drive = getattr(station, "drive", None)
        self.places, self.component, channels = station.places, station.component, ()
        if hasattr(station, "render_channels"):
            self.places, self.component, channels = station.render_channels(arrays)
        self.route_joints = ()
        if hasattr(station, "route_channels"):
            self.places, self.route_joints = station.route_channels(arrays)
        self.bodies = station.bodies
        if hasattr(station, "render_bodies"):
            # Display-only contents follow a measured pose. Never append these
            # channels to the solver state, action trace or observation targets.
            for place, position, rotation in station.render_bodies(arrays):
                self.places = (*self.places, place)
                self.bodies = (*self.bodies, place.name)
                arrays = dict(
                    arrays,
                    position=np.concatenate((arrays["position"], position[:, None]), axis=1),
                    rotation=np.concatenate((arrays["rotation"], rotation[:, None]), axis=1),
                )
        self.world = ra.make_world(self.places, dt=DT)
        self.rig = station.arm.rig
        self.base = station.arm.base
        self.secondary_joints = list(channels)
        if self.component:
            self.travel = arrays["travel"]
            fixture, primary = self.component
            # trials.execute stores every other joint in asset order. Only
            # replay explicitly targeted links, preserving legacy recordings.
            others = [j for j in fixture.asset.joints if j != primary]
            for index, joint in enumerate(others):
                if f"{fixture.name}.{joint.name}" in station.items:
                    self.secondary_joints.append((joint, arrays["other_drawers"][:, index]))
        routed = {p.name for p, _, _ in self.route_joints}
        self._initialized_view = None
        self._animated = {self.base.name, *self.bodies, *routed}
        if self.component:
            self._animated.add(self.component[0].name)
        self.stationary = [
            p
            for p in self.places
            if p != self.base
            and p.name not in routed
            and p.name not in self.bodies
            and (not self.component or p.name != station.support)
        ]
        # The staged cup or plate is visible during dispensing, even though
        # only the appliance controls are actuated in this episode.
        # A choice requires observing the alternatives before reaching.
        targets = getattr(station, "candidates", station.items)
        self.focus = list(dict.fromkeys((*targets, *getattr(station, "step_targets", ()))))
        self.inverse = {
            p.name: np.linalg.inv(body_frame(p.asset)[0])
            for p in self.places
            if p.name in self.bodies
        }
        self.joints = list(station.model.joint_names)
        self.hz = round(1 / DT)
        self.arrays = arrays

    def _update_visuals(self, view, state):
        # Apply every reset pose once per view. The arrays above describe
        # all motion, including liquid surfaces and secondary appliance links.
        if view is self._initialized_view and hasattr(view, "update_placements"):
            view.update_placements(self.world, self._animated, state)
        else:
            super()._update_visuals(view, state)
            self._initialized_view = view


def recordings(path, archive, control_hz):
    """Replay first, then bind each attempt to its exact trace and source digest."""
    path = Path(path)
    manifest = local_file(path, "manifest.json")
    digest = sha256(manifest)
    doc = json.loads(manifest.read_bytes())
    fmt = doc["format"]
    if fmt == "roboscenario.scene-trial/1":
        from .scene_trials import recording

        if control_hz is not None or archive is not None:
            raise ValueError("Scene trials already specify their layout and clock")
        yield recording(doc["spec"])
    elif fmt == scara_trials.FORMAT:
        if control_hz is not None:
            raise ValueError("SCARA recordings already define the rate")
        traces = []
        report = scara_trials.replay(path, probe_traces=traces)
        source = Relay(report, archive)
        for row, loads in zip(report["attempts"], traces, strict=True):
            source.loads = loads
            trace = local_file(path, row["file"])
            if sha256(trace) != row["sha256"]:
                raise ValueError("Changed SCARA recording")
            with np.load(trace, allow_pickle=False) as arrays:
                source.arrays = dict(arrays)
            yield source, row, source.arrays["effort"], row["outcome"]
    elif fmt == mobile_trials.FORMAT:
        report = mobile_trials.replay(path, archive=archive)
        if "tray_hz" in report and control_hz is not None:
            raise ValueError("Tray recordings already define the control rate")
        hz = report.get("tray_hz", control_hz)
        if type(hz) is not int or hz < 1:
            raise ValueError("Declare --control-hz for untimed wheel increments")
        file = local_file(path, "attempts.json")
        if sha256(file) != report["attempts_sha256"]:
            raise ValueError("Changed mobile recording")
        lanes = {
            (lane.room.name, lane.robot.name): lane
            for lane in mobile_trials._lanes(report["room"], report["robot"], archive)
        }
        source = None
        for row in json.loads(file.read_bytes())["attempts"]:
            lane = lanes[row["room"], row["robot"]]
            if source is None or source.lane is not lane:
                source = Mobile(lane, hz)
            source.attempt = row
            yield (
                source,
                row,
                np.asarray(row["wheel_radians"]),
                {k: row[k] for k in ("passed", "failure")},
            )
    elif fmt == joint_program.FORMAT:
        if control_hz is not None:
            raise ValueError("Joint programs declare their own control rate")
        source = joint_program.JointProgram(doc, archive)
        for attempt in doc["attempts"]:
            yield source.execute(attempt)
    else:
        raise ValueError("Expected a mobile or SCARA recording or a joint program")
    if digest != sha256(manifest):
        raise ValueError("Changed source manifest")
