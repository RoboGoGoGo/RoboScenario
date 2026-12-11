"""Transfer a held carton to the Cedar & Sage beverage worktop."""

import numpy as np
from scipy.spatial.transform import Rotation


def inside_worktop(corners, front_left, front_right, back_left, *, margin=0.015):
    """Check the whole object's horizontal footprint in the native countertop frame."""
    for edge in (front_right, back_left):
        side = (edge - front_left)[:2]
        extent = np.linalg.norm(side)
        projection = (corners[:, :2] - front_left[:2]) @ (side / extent)
        if projection.min() < margin or projection.max() > extent - margin:
            return False
    return True


class StockedWorktopPlacement:
    name = "worktop_beverage"

    def __init__(self, fetch):
        self.fetch = fetch
        self.scene = fetch.scene
        self.direct = "receiving_shelf_stock_landing" in fetch.env.fixtures
        if self.direct:
            self.name = "receiving_shelf_stock_landing"
        self.fixture = fetch.env.get_fixture(self.name)
        if self.direct:
            # A grouped native Box keeps fixture.pos in its group frame.
            # The compiled collision geometry is authoritative in world space.
            geom = self.scene.model.geom(f"{self.name}_g0").id
            center = self.scene.data.geom_xpos[geom]
            frame = self.scene.data.geom_xmat[geom].reshape(3, 3)
            hx, hy, hz = self.scene.model.geom_size[geom]
            self.p0 = center + frame @ [-hx, -hy, hz]
            self.px = self.p0 + frame @ [2 * hx, 0.0, 0.0]
            self.py = self.p0 + frame @ [0.0, 2 * hy, 0.0]
            self.surface_z = self.p0[2]
        else:
            self.p0, self.px, self.py, pz = self.fixture.get_ext_sites(relative=False)
            self.surface_z = float(pz[2])
        self.up = np.array([0.0, 0.0, 1.0])
        self.across = (self.px - self.p0) / np.linalg.norm(self.px - self.p0)
        self.into = (self.py - self.p0) / np.linalg.norm(self.py - self.p0)
        self.rotation = fetch.arm.ref_ori_mat.copy()
        if self.direct:
            width = np.linalg.norm(self.px - self.p0)
            reach = min(0.83 * width, width - 0.06)
            self.drop_xy = (self.p0 + reach * self.across + 0.49 * (self.py - self.p0))[:2]
        else:
            self.drop_xy = (self.p0 + 0.19 * self.across + 0.19 * self.into)[:2]
        origin, _ = fetch.base.get_base_pose()
        self.lane_origin = origin.copy()
        self.carry_offset = fetch.arm.ref_pos - fetch.position()
        self.clear = fetch.arm.ref_pos + fetch.outward * 0.065
        self.below = self.clear.copy()
        self.failure = None
        if not self.direct:
            door_bottom = self.door_bottom()
            top_relative = float(fetch.corners()[:, 2].max() - fetch.position()[2])
            self.below[2] = door_bottom - 0.044 - top_relative + self.carry_offset[2]
            if self.below[2] < 0.30:
                self.failure = "native door clearance is too low for this carry path"
        self.stage, self.age = "clear-shelf", 0

    def door_bottom(self):
        scene = self.scene
        heights = []
        for i in range(scene.model.ngeom):
            geom = scene.model.geom(i)
            if (
                int(scene.model.geom_bodyid[i]) in scene.moving
                and scene.model.geom_contype[i]
                and "_door_main" in geom.name
            ):
                frame = scene.data.geom_xmat[i].reshape(3, 3)
                center, extent = scene.model.geom_aabb[i].reshape(2, 3)
                heights.append(
                    float(
                        scene.data.geom_xpos[i, 2] + frame[2] @ center - np.abs(frame[2]) @ extent
                    )
                )
        if not heights:
            raise ValueError("Cannot measure the moving door panel's lower edge.")
        return min(heights)

    def on_top(self):
        scene = self.scene
        force = np.zeros(6)
        prefix = f"{self.name}_" if self.direct else f"{self.name}_top"
        for index in range(scene.data.ncon):
            contact = scene.data.contact[index]
            for support, other, sign in (
                (contact.geom1, contact.geom2, 1),
                (contact.geom2, contact.geom1, -1),
            ):
                if (
                    scene.model.geom(support).name.startswith(prefix)
                    and scene.hands.owner(int(scene.model.geom_bodyid[other])) == self.fetch.item
                    and abs(float(contact.pos[2]) - self.surface_z) < 0.018
                ):
                    scene.mj.mj_contactForce(scene.model, scene.data, index, force)
                    if sign * contact.frame[2] * force[0] > 0.007:
                        return True
        return False

    def supported_and_released(self):
        fetch = self.fetch
        speed = np.linalg.norm(self.scene.data.cvel[fetch.body, 3:])
        up = self.scene.data.xmat[fetch.body].reshape(3, 3)[2, 2]
        return bool(
            self.stage == "retreat"
            and not fetch.grasped()
            and speed < 0.040
            and up > 0.87
            and inside_worktop(fetch.corners(), self.p0, self.px, self.py)
            and self.on_top()
        )

    def begin(self, stage):
        self.stage, self.age = stage, 0

    def goal_above(self, extra):
        fetch = self.fetch
        bottom_from_center = fetch.position()[2] - fetch.corners()[:, 2].min()
        return np.r_[self.drop_xy, self.surface_z + bottom_from_center + extra] + (
            fetch.arm.ref_pos - fetch.position()
        )

    def action(self):
        fetch = self.fetch
        self.age += 1
        if self.stage == "clear-shelf":
            if fetch.near(self.clear, 0.038) or self.age >= 90:
                if self.direct:
                    carton_up = self.scene.data.xmat[fetch.body].reshape(3, 3)[:, 2]
                    axis = np.cross(carton_up, self.up)
                    angle = np.arctan2(np.linalg.norm(axis), carton_up @ self.up)
                    level = Rotation.from_rotvec(axis * angle / max(np.linalg.norm(axis), 1e-8))
                    # Rotate the still-grasped carton upright. A yaw correction
                    # faces the shelf instead of leaving the wrist aimed into
                    # the fridge while trying to lower behind the shoulder.
                    desired = level.as_matrix() @ fetch.arm.ref_ori_mat.copy()
                    forward = desired[:2, 2]
                    target = self.drop_xy - fetch.base.get_base_pose()[0][:2]
                    turn = np.arctan2(
                        forward[0] * target[1] - forward[1] * target[0], forward @ target
                    )
                    self.landing_rotation = (
                        Rotation.from_rotvec(self.up * np.clip(turn, -1.65, 1.65)).as_matrix()
                        @ desired
                    )
                    self.begin("align-over-shelf")
                else:
                    self.begin("lower-under-door")
            return fetch.goto(self.clear, self.rotation, 1.0)
        if self.stage == "align-over-shelf":
            self.above = self.goal_above(0.07)
            error = Rotation.from_matrix(
                self.landing_rotation @ fetch.arm.ref_ori_mat.T
            ).magnitude()
            over_shelf = inside_worktop(fetch.corners(), self.p0, self.px, self.py, margin=0.022)
            if (over_shelf and error < 0.3) or self.age >= 110:
                if over_shelf:
                    # There is no need to drag a carton already over good
                    # support to the nominal centre before lowering it.
                    self.drop_xy = fetch.position()[:2]
                self.rotation = self.landing_rotation
                self.drop = self.goal_above(-0.012)
                self.begin("set-down")
            return fetch.goto(self.above, self.landing_rotation, 1.0)
        if self.stage == "lower-under-door":
            if fetch.corners()[:, 2].max() < self.door_bottom() - 0.025:
                self.destination_base = self.lane_origin[:2] + self.across[:2] * (
                    (self.drop_xy - fetch.position()[:2]) @ self.across[:2]
                )
                self.begin("carry-past-door")
            elif self.age >= 95:
                self.failure = "carton did not reach the clearance below the open door"
            return fetch.goto(self.below, self.rotation, 1.0)
        if self.stage == "carry-past-door":
            base, _ = fetch.base.get_base_pose()
            if np.linalg.norm(self.destination_base - base[:2]) < 0.035:
                self.raised = fetch.arm.ref_pos + self.up * max(
                    0.0, self.surface_z + 0.17 - fetch.corners()[:, 2].min()
                )
                self.begin("raise-at-worktop")
            elif self.age >= 200:
                self.failure = "base stalled before reaching the worktop"
            return fetch.drive(self.destination_base, grip=1.0)
        if self.stage == "raise-at-worktop":
            if fetch.near(self.raised, 0.040) or self.age >= 95:
                self.above = self.goal_above(0.11)
                self.begin("above-destination")
            return fetch.goto(self.raised, self.rotation, 1.0)
        if self.stage == "above-destination":
            if fetch.near(self.above, 0.035) or self.age >= 100:
                self.drop = self.goal_above(-0.012)
                self.begin("set-down")
            return fetch.goto(self.above, self.rotation, 1.0)
        if self.stage == "set-down":
            self.drop = self.goal_above(-0.012)
            if self.on_top():
                self.drop = fetch.arm.ref_pos.copy()
                self.begin("release")
            elif self.age >= 90:
                self.failure = "failed to reach the named worktop"
            return fetch.goto(self.drop, self.rotation, 1.0)
        if self.stage == "release":
            if self.age >= 25:
                # Retract along the actual tool axis. Retracting along the
                # fridge normal instead swept the open fingers into the carton.
                self.retreat = self.drop - self.rotation[:, 2] * 0.14 + self.up * 0.015
                self.begin("retreat")
            return fetch.goto(self.drop, self.rotation, -1.0)
        return fetch.goto(self.retreat, self.rotation, -1.0)
