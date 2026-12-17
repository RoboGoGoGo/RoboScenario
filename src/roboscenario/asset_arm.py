"""Load fixed RoboAssets joint trees into RoboPhysics at a chosen mounting pose."""

from dataclasses import dataclass, replace
from itertools import product
from xml.etree import ElementTree

import numpy as np
import roboassets as ra
from roboassets import robots
from robophysics.contact import Sphere
from robophysics.urdf import Robot, load_urdf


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
        parts = {p.name: p for p in self.rig.asset.parts}
        probes = []
        for side in ("left", "right"):
            site = next((s for s in self.rig.asset.sites if s.name == side + "_contact"), None)
            if site is None:
                raise ValueError("Expected two parallel jaw contacts")
            pad = parts[site.part]
            joint = next(j for j in self.rig.joints if site.part in j.members)
            index = self.physics.body_names.index(joint.name)
            radius = pad.half[0]
            if abs(site.offset[0]) != 1 or min(pad.half[1:]) < 3 * radius:
                raise ValueError("Unsupported finger pad geometry")
            for y, z in product((-2 / 3, 2 / 3), repeat=2):
                local = np.subtract(pad.center, joint.origin) + pad.half * (0, y, z)
                probes.append(Sphere(index, tuple(local), radius, friction=pad.friction))
        return tuple(probes)


def fixed_arm(name, *, center=(0, 0, 0), yaw=0.0):
    """Import joint dynamics and limits directly from the asset's in-memory URDF.

    The collision model is task-specific. No base or link collision probes are
    added implicitly. Use finger_contacts() for the parallel jaw experiment.
    """
    if name not in robots.ARMS:
        raise ValueError(f"Expected a fixed RoboAssets arm from {', '.join(robots.ARMS)}")
    rig = robots.load_robot(name)
    base = ra.Place(name, rig.asset, center, yaw)
    model = load_urdf(ElementTree.fromstring(rig.urdf()), geometry="none")
    index = model.body_names.index("base")
    offsets, rotations = model.arm.offset.copy(), model.arm.rotation.copy()
    offsets[index] = base.center
    rotations[index] = base.root[:3, :3]
    arm = model.arm._replace(offset=offsets, rotation=rotations)
    return MountedArm(base, rig, replace(model, arm=arm))
