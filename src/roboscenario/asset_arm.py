"""Load fixed RoboAssets joint trees into RoboPhysics at a chosen mounting pose."""

from dataclasses import dataclass, replace
from itertools import product
from xml.etree import ElementTree

import numpy as np
import roboassets as ra
from roboassets import robots
from roboassets.model import frame
from robophysics.contact import Sphere
from robophysics.rigid import LinkPairs
from robophysics.urdf import Robot, load_urdf
from robophysics.world import World


def bind_site(rig, name):
    """Evaluate a single RoboAssets site repeatedly in the robot's local frame."""
    site = next((s for s in rig.asset.sites if s.name == name), None)
    if site is None:
        raise ValueError(f"Unknown robot site {name}")
    part = next(p for p in rig.asset.parts if p.name == site.part)
    link = next((j.name for j in rig.joints if site.part in j.members), "base")
    center = frame(part.center)
    offset = frame(part.half * site.offset)

    def evaluate(positions):
        # Keep the exact site_frames multiplication order. Reassociating
        # the fixed translations can change the finite-difference Jacobian.
        return rig.transforms(positions)[link] @ center @ offset

    return evaluate


@dataclass(frozen=True)
class MountedArm:
    base: ra.Place
    rig: robots.Robot
    physics: Robot

    def coordinates(self, pose):
        """Validate a named pose or joint mapping, then use the simulator's joint order."""
        values = self.rig.poses[pose] if isinstance(pose, str) else pose
        self.rig.transforms(values)
        return np.array([values.get(j, 0) for j in self.physics.joint_names], dtype=float)

    def points(self, pose):
        values = self.rig.poses[pose] if isinstance(pose, str) else pose
        return {
            key: (self.base.root @ np.r_[xyz, 1])[:3]
            for key, xyz in self.rig.interaction_points(values).items()
        }

    def finger_contacts(self):
        """Four spheres inside each parallel jaw pad, tangent to its contact face."""
        pads = self._pads()
        if not pads:
            raise ValueError("Expected two compatible parallel jaw contacts")
        return tuple(probe for _, probe in pads)

    def _pads(self, center_column=False, fingertip=False, dense_pads=False):
        parts = {p.name: p for p in self.rig.asset.parts}
        probes = []
        for side in ("left", "right"):
            site = next((s for s in self.rig.asset.sites if s.name == side + "_contact"), None)
            if site is None:
                return ()
            pad = parts[site.part]
            joint = next(j for j in self.rig.joints if site.part in j.members)
            index = self.physics.body_names.index(joint.name)
            radius = pad.half[0]
            # A slightly rotated pad can put its site just inside the
            # local bounding face. Reject offsets away from that face.
            if (
                abs(site.offset[0]) < 0.99
                or max(map(abs, site.offset[1:])) > 0.01
                or min(pad.half[1:]) < 3 * radius
            ):
                return ()
            # A round knob can touch the middle of the pad before its edges.
            columns = (-2 / 3, 0, 2 / 3) if center_column else (-2 / 3, 2 / 3)
            # Front presses need probes tangent to the leading end of the
            # pad. Retain the original inner-face probes for grasp tasks.
            rows = (
                (radius / pad.half[2] - 1,) if fingertip and not center_column else (-2 / 3, 2 / 3)
            )
            if dense_pads:
                # Thin utensil handles can pass between the ordinary pad probes.
                # Resolve the center first to keep a balanced pinch from loading
                # one outside edge of the pad. Keep all probes inside the rubber.
                if fingertip or pad.half[2] < 4.5 * radius:
                    raise ValueError("Dense pad contacts need a tall grasping face")
                columns = (0, -2 / 3, 2 / 3)
                inner = radius / pad.half[2]
                rows = (-2 / 3, -inner, inner, 2 / 3)
            for y, z in product(columns, rows):
                local = np.subtract(pad.center, joint.origin) + pad.half * (0, y, z)
                probes.append(
                    (pad.name, Sphere(index, tuple(local), radius, friction=pad.friction))
                )
            if center_column and fingertip:
                # For a combined carry and press, keep both grasp rows.
                # A smaller central tip probe meets the end face while
                # remaining recessed from the loaded grasp surface.
                tip = 0.5 * radius
                local = np.subtract(pad.center, joint.origin)
                local[2] -= pad.half[2] - tip
                probes.append((pad.name, Sphere(index, tuple(local), tip, friction=pad.friction)))
        return tuple(probes)

    def _contacts(self, link_contacts, center_column, fingertip=False, dense_pads=False):
        pads = self._pads(center_column, fingertip, dense_pads)
        if not link_contacts:
            if not pads:
                raise ValueError("Expected parallel jaw contacts or link_contacts=True")
            return pads
        if (self.rig.controller or {}).get("kind") == "delta":
            raise ValueError("Delta link contacts require closed-chain constraints")
        model = load_urdf(ElementTree.fromstring(self.rig.urdf()), approximate=True)
        if not hasattr(model, "sphere_names"):
            raise RuntimeError("Link contacts require RoboPhysics with named URDF probes")
        if model.body_names != self.physics.body_names:
            raise ValueError("Contact and dynamics link order differs")
        parts = {"contact_" + p.name: p for p in self.rig.asset.parts}
        replaced = {name for name, _ in pads}
        contacts = list(pads)
        for name, sphere in zip(model.sphere_names, model.spheres, strict=True):
            part = parts[name]
            if part.collision and part.name not in replaced:
                contacts.append((part.name, replace(sphere, friction=part.friction)))
        return tuple(contacts)

    def connect(
        self,
        places,
        *,
        pose=None,
        dt=0.002,
        iterations=12,
        link_contacts=False,
        self_contacts=(),
        center_column=False,
        fingertip=False,
        warm_start=False,
        dense_pads=False,
    ):
        """Replace the rest assembly with a dynamic arm and selected collision shapes."""
        places = tuple(places)
        if [p for p in places if p.name == self.base.name] != [self.base]:
            raise ValueError("Expected exactly one matching arm placement")
        model = self.physics
        contacts = self._contacts(link_contacts, center_column, fingertip, dense_pads)
        names, spheres = zip(*contacts, strict=True)
        if hasattr(model, "world_options"):
            options = model.world_options()
        else:
            # Older installations enforce effort ratings in ArmSession.step only.
            options = {
                "arm": model.arm,
                "limits": model.limits,
                "speed_limits": model.speed,
                "frictionloss": model.frictionloss,
            }
        options["spheres"] = spheres
        if warm_start:
            options["warm_start"] = True
        if self_contacts:
            indices = {}
            for i, name in enumerate(names):
                indices.setdefault(name, []).append(i)
            pairs = []
            for first, second in self_contacts:
                if first not in indices or second not in indices:
                    raise ValueError("Self-contact requires two active collision part names")
                pairs.extend(product(indices[first], indices[second]))
            options["link_pairs"] = LinkPairs(spheres, pairs)
        world = ra.make_world(
            [p for p in places if p.name != self.base.name],
            q=None if pose is None else self.coordinates(pose),
            dt=dt,
            iterations=iterations,
            **options,
        )
        return ArmSession(self, world, names)


@dataclass(frozen=True)
class ArmSession:
    """One fixed arm and its surrounding assets in a shared RoboPhysics world."""

    arm: MountedArm
    world: World
    contact_parts: tuple[str, ...]

    def contact_events(self):
        """Label the last tick's impacts with mounted part names and scene aliases."""
        from robophysics.sensors import contact_events

        names = tuple(f"{self.arm.base.name}.{part}" for part in self.contact_parts)
        return contact_events(self.world, probe_names=names)

    def step(self, efforts):
        """Apply one tick of named joint efforts in N or N m. Omitted joints get zero."""
        model = self.arm.physics
        if not isinstance(efforts, dict) or efforts.keys() - set(model.joint_names):
            raise ValueError("Expected named robot joints")
        values = [efforts.get(name, 0) for name in model.joint_names]
        if any(
            isinstance(x, (bool, np.bool_))
            or not isinstance(x, (float, int, np.integer, np.floating))
            or not -limit <= x <= limit
            for x, limit in zip(values, model.effort, strict=True)
        ):
            raise ValueError("Expected finite joint efforts within the robot limits")
        return self.world.step({"arm.effort": np.asarray(values, dtype=float)})

    def points(self):
        """Return world-space robot interaction sites at the current simulated pose."""
        q = self.world.observe()["arm.q"]
        # The solver allows roundoff at a stop. Asset transforms check strict bounds.
        q = np.clip(q, *self.arm.physics.limits.T)
        return self.arm.points(dict(zip(self.arm.physics.joint_names, q, strict=True)))


def fixed_arm(name, *, center=(0, 0, 0), yaw=0.0):
    """Import joint dynamics and limits directly from the asset's in-memory URDF.

    The collision model is task-specific. No base or link collision probes are
    added implicitly. Use finger_contacts() for the parallel jaw experiment.
    """
    if name not in robots.ARMS:
        raise ValueError(f"Expected a fixed RoboAssets arm from {', '.join(robots.ARMS)}")
    rig = robots.load_robot(name)
    return mount_tree(ra.Place(name, rig.asset, center, yaw), rig)


def mount_tree(base, rig, *, parked=False):
    """Build a fixed-base solver from a neutral placement and its validated joint tree."""
    if parked and not {"left_axle", "right_axle"} <= rig.interaction_points().keys():
        raise ValueError("Parking requires a wheeled robot")
    if base.asset != rig.asset or (base.asset.movable and not parked):
        raise ValueError("Expected a matching fixed-base robot assembly")
    model = load_urdf(ElementTree.fromstring(rig.urdf()), geometry="none")
    index = model.body_names.index("base")
    offsets, rotations = model.arm.offset.copy(), model.arm.rotation.copy()
    offsets[index] = base.center
    rotations[index] = base.root[:3, :3]
    arm = model.arm._replace(offset=offsets, rotation=rotations)
    return MountedArm(base, rig, replace(model, arm=arm))
