"""Private native laundry rover with chassis-aware local drive clearance."""

import itertools
import math
from pathlib import Path

import numpy as np

from .material_collision_geometry import update_collision_geometry
from .material_robot_ik import robot_overlaps
from .material_rover_control import CartesianMaterialRover


class LaundryRover(CartesianMaterialRover):
    def __init__(self, scene, **placement):
        folder = Path(__file__).resolve().parents[2] / "runs/material-robots/laundry-rover-v1"
        super().__init__(scene, folder=folder, **placement)
        self.floor = self.model.geom("room_floor").id
        self.chassis = self.model.geom("mobilebase0_pedestal_feet_col").id
        if self.model.geom_type[self.floor] != self.mj.mjtGeom.mjGEOM_BOX:
            raise ValueError("Qualify the drive guard against this floor geometry")
        if self.model.geom_type[self.chassis] != self.mj.mjtGeom.mjGEOM_BOX:
            raise ValueError("Keep the source chassis collision box")
        np.testing.assert_allclose(self.data.geom_xmat[self.floor].reshape(3, 3), np.eye(3))
        self.chassis_corners = np.array(list(itertools.product((-1, 1), repeat=3))) * self.model.geom_size[self.chassis]

    def footprint(self, data):
        """Project the full source collision box, including its chassis offset."""
        return (
            self.chassis_corners @ data.geom_xmat[self.chassis].reshape(3, 3).T
            + data.geom_xpos[self.chassis]
        )[:, :2]

    def plan_drive(self, drive, duration):
        yaw_joint = self.model.joint("mobilebase0_joint_mobile_yaw")
        yaw = float(self.data.qpos[int(yaw_joint.qposadr[0])])
        c, s = math.cos(yaw), math.sin(yaw)
        velocity = np.r_[np.array([[c, -s], [s, c]]) @ drive[:2], drive[2]]
        qids = [
            int(self.model.jnt_qposadr[int(self.model.actuator_trnid[a, 0])]) for a in self.drive
        ]
        low = self.data.geom_xpos[self.floor, :2] - self.model.geom_size[self.floor, :2] + 0.03
        high = self.data.geom_xpos[self.floor, :2] + self.model.geom_size[self.floor, :2] - 0.03
        collisions, inside, footprints = [], True, []
        for fraction in np.linspace(0, 1, 5):
            scratch = self.drive_scratch
            scratch.qpos[:] = self.data.qpos
            scratch.qpos[qids] += velocity * (duration + 0.1) * fraction
            update_collision_geometry(self.model, scratch)
            collisions.extend(
                row for row in robot_overlaps(self.model, scratch)
                if "room_floor" not in row["geoms"]
            )
            corners = self.footprint(scratch)
            footprints.append([corners.min(0).tolist(), corners.max(0).tolist()])
            inside = inside and bool(np.all(corners >= low) and np.all(corners <= high))
        self.last_drive = dict(
            accepted=inside and not collisions,
            inside_floor=inside,
            collisions=collisions,
            chassis_bounds_m=footprints,
            floor_margin_m=0.03,
            path_samples=5,
            scope="Short chassis-aware local guard; full navigation, wheel dynamics and tipping remain unqualified",
        )
        return velocity if self.last_drive["accepted"] else np.zeros(3)
