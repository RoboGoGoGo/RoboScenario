"""Physically grasp the authored mug by its handle and carry it to a worktop."""

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen_tasks import STATION_MUG_TASK, STATION_TRAY_TASK


class CookwareTransferTeacher:
    supported_tasks = (STATION_MUG_TASK,)

    def __init__(self, adapter, *, recover_reach=False, carry_contact=False, preposition=False,
                 carry_route=False, reorient=False, plan_aisle=False, source_recovery=False):
        if adapter.spec.config.task not in self.supported_tasks or adapter.spec.config.robots != ("PandaOmron",):
            raise ValueError("Cookware transfer requires a supported authored PandaOmron task")
        self.env = adapter.env
        self.robot = self.env.robots[0]
        self.ctrl = self.robot.part_controllers["right"]
        self.base = self.robot.part_controllers["base"]
        self.composite = self.robot.composite_controller
        self.mug = self.env.objects["obj"]
        self.geom = self.env.sim.data
        self.handle = (self.mug.naming_prefix + f"{self.env.mug_preset}_handle_grasp_center"
                       if hasattr(self.env, "mug_preset") else None)
        self.stage, self.age, self.attempt = "prepare", 0, 0
        self.recover_reach = recover_reach
        self.carry_contact = carry_contact
        self.carry_route = carry_route
        self.reorient = reorient
        self.plan_aisle = plan_aisle
        self.source_recovery = source_recovery
        finger = self.robot.gripper["right"].important_geoms
        self.finger_contacts = [finger["left_finger"], finger["right_finger"]]
        self.stable_carry = 0
        self.previous_offset = None
        self.counts = {"attempts": 0, "confirmed_lifts": 0, "releases": 0, "base_realignments": 0}
        if preposition:
            base, _ = self.base.get_base_pose()
            handle = self.pick_point()
            p0, px, py, _ = self.env.source_counter.get_ext_sites(relative=False)
            axes = sorted((px[:2] - p0[:2], py[:2] - p0[:2]), key=np.linalg.norm)
            normal, tangent = (v / np.linalg.norm(v) for v in axes)
            along = float((handle[:2] - base[:2]) @ tangent)
            if abs(along) > 0.34:
                # Stay outside the counter before traversing its edge with the arm stowed.
                center = (px[:2] + py[:2]) * 0.5
                normal *= 1.0 if (base[:2] - center) @ normal >= 0 else -1.0
                outside = np.linalg.norm(axes[0]) / 2 + 0.34
                self.clear_goal = base[:2] + normal * max(0., outside - (base[:2] - center) @ normal)
                self.traverse_goal = self.clear_goal + tangent * along
                self.begin("source-withdraw")
                self.counts["base_realignments"] += 1

    def begin(self, stage):
        self.stage, self.age = stage, 0

    def pick_point(self):
        return self.geom.get_site_xpos(self.handle).copy()

    def near(self, point, radius=0.024, limit=84):
        return np.linalg.norm(self.ctrl.ref_pos - point) < radius or self.age >= limit

    def action_at(self, point, grip):
        shift = self.ctrl.origin_ori.T @ (point - self.ctrl.ref_pos)
        angle = Rotation.from_matrix(self.rotation @ self.ctrl.ref_ori_mat.T).as_rotvec()
        turn = self.ctrl.origin_ori.T @ angle
        arm = np.r_[np.clip(shift * 11, -0.65, 0.65), np.clip(turn * 1.7, -0.65, 0.65)]
        return self.composite.create_action_vector({"right": arm, "right_gripper": [grip]})

    def base_at(self, goal, *, maximum, grip):
        origin, orientation = self.base.get_base_pose()
        delta = orientation.T @ np.r_[goal - origin[:2], 0.0]
        return self.composite.create_action_vector({
            "base": [*np.clip(delta[:2] * 2.6, -maximum, maximum), 0.0],
            "base_mode": 1, "right_gripper": [grip],
        })

    def target_waypoint(self, pos):
        self.drop = self.destination + (self.ctrl.ref_pos - pos)
        self.above_target = np.r_[self.drop[:2], max(self.drop[2] + 0.13, self.ctrl.ref_pos[2])]
        self.begin("above-target")

    def choose_aisle(self, position):
        from .kitchen_navigation import fixture_footprints, plan_route

        sim = self.env.sim
        floors, obstacles = fixture_footprints(sim.model._model, sim.data._data)
        self.route = plan_route(position[:2], self.anchor, floors, obstacles)
        self.counts["route_waypoints"] = len(self.route)
        return bool(self.route)

    def source_alignment(self, origin, goal):
        p0, px, py, _ = self.env.source_counter.get_ext_sites(relative=False)
        along = max((px[:2] - p0[:2], py[:2] - p0[:2]), key=np.linalg.norm)
        along /= np.linalg.norm(along)
        return origin[:2] + along * np.clip((goal[:2] - origin[:2]) @ along, -0.52, 0.52)

    def source_stance(self, origin, handle):
        p0, px, py, _ = self.env.source_counter.get_ext_sites(relative=False)
        center = (px[:2] + py[:2]) * 0.5
        short, long = sorted((px[:2] - p0[:2], py[:2] - p0[:2]), key=np.linalg.norm)
        half_depth = np.linalg.norm(short) * 0.5
        normal, tangent = short / (2.0 * half_depth), long / np.linalg.norm(long)
        if (origin[:2] - center) @ normal < 0:
            normal = -normal
        offset = handle[:2] - center
        normal_offset = max(half_depth + 0.16, float(offset @ normal) + 0.31)
        side = float(np.clip((origin[:2] - handle[:2]) @ tangent, -0.09, 0.09))
        goal = center + normal * normal_offset + tangent * (offset @ tangent + side)
        diff = goal - origin[:2]
        return origin[:2] + diff * min(1.0, 0.22 / max(0.01, np.linalg.norm(diff)))

    def retry_source(self, handle):
        self.attempt += 1
        if self.source_recovery and self.attempt == 1:
            origin, _ = self.base.get_base_pose()
            self.reach_goal = self.source_stance(origin, handle)
            self.counts["base_realignments"] += 1
            self.clear_grasp = self.ctrl.ref_pos + [0.0, 0.0, 0.17]
            self.begin("raise-before-source-stance")
        else:
            self.begin("prepare")

    def set_destination(self, pos):
        p0, px, py, pz = self.env.prep_counter.get_ext_sites(relative=False)
        center = (px + py) * 0.5
        frame = self.geom.get_body_xmat(self.env.prep_counter.root_body)
        if not self.carry_contact:
            self.destination = center
            self.outward = -frame[:, 1]
            self.anchor = self.destination[:2] + 0.59 * self.outward[:2]
        else:
            base, _ = self.base.get_base_pose()
            edges = []
            for axis in (px - p0, py - p0):
                half = np.linalg.norm(axis[:2]) * 0.5
                axis = np.r_[axis[:2] / (2 * half), 0.0]
                for sign in (-1, 1):
                    normal = sign * axis
                    anchor = center[:2] + (half + 0.37) * normal[:2]
                    edges.append((np.linalg.norm(anchor - base[:2]), normal, anchor, half))
            _, self.outward, self.anchor, half = min(edges, key=lambda row: row[0])
            self.destination = center + max(half - 0.17, 0) * self.outward
        self.destination[2] = pz[2] + 0.029
        self.drop = self.destination + (self.ctrl.ref_pos - pos)

    def lift_confirmed(self, pos):
        if not self.carry_contact:
            return (pos[2] > self.source_pos[2] + 0.09
                    and self.env._check_grasp(self.robot.gripper["right"], self.mug))
        offset = self.ctrl.ref_ori_mat.T @ (pos - self.ctrl.ref_pos)
        coupled = self.previous_offset is not None and np.linalg.norm(offset - self.previous_offset) < 0.005
        self.previous_offset = offset
        bilateral = self.env._check_grasp(self.finger_contacts, self.mug)
        if coupled and bilateral and pos[2] - self.source_pos[2] > 0.095:
            self.stable_carry += 1
        else:
            self.stable_carry = 0
        return self.stable_carry >= 10

    def configure_grasp(self, pos):
        handle = self.pick_point()
        outward = handle - pos
        outward[2] = 0.0
        outward /= np.linalg.norm(outward)
        vertical = np.array([0.0, 0.0, -1.0])
        if self.source_recovery:
            approach_modes = ((0.0, False), (0.0, True), (24.0, False), (16.0, True))
            pitch, cross_handle = approach_modes[self.attempt % len(approach_modes)]
            angle = np.deg2rad(pitch)
            vertical = -outward * np.sin(angle) + vertical * np.cos(angle)
            tangent = np.cross([0., 0., 1.], outward) if cross_handle else outward
            tangent = tangent - vertical * (vertical @ tangent)
            tangent /= np.linalg.norm(tangent)
        elif self.attempt % 3:
            vertical = -outward - [0.0, 0.0, 0.17 if self.attempt % 3 == 1 else 0.36]
            vertical /= np.linalg.norm(vertical)
            guide = np.array([0.0, 0.0, 1.0])
            tangent = guide - vertical * (vertical @ guide)
            tangent /= np.linalg.norm(tangent)
        else:
            tangent = outward
        if tangent @ self.ctrl.ref_ori_mat[:, 0] < 0:
            tangent *= -1
        self.rotation = np.column_stack((tangent, np.cross(vertical, tangent), vertical))
        self.grasp = handle + [0.0, 0.0, 0.004 - 0.008 * (self.attempt % 3)]
        if self.source_recovery and self.attempt:
            self.grasp += outward * 0.014
        self.approach = self.grasp - vertical * 0.16

    def action(self):
        self.age += 1
        pos = self.geom.body_xpos[self.env.obj_body_id["obj"]].copy()
        if self.stage in ("source-withdraw", "source-traverse"):
            origin, _ = self.base.get_base_pose()
            goal = self.clear_goal if self.stage == "source-withdraw" else self.traverse_goal
            timeout = 100 if self.stage == "source-withdraw" else 290
            if np.linalg.norm(goal - origin[:2]) > 0.033 and self.age < timeout:
                return self.base_at(goal, maximum=0.54, grip=-1.0)
            self.begin("source-traverse" if self.stage == "source-withdraw" else "prepare")
            return self.base_at(origin[:2], maximum=0.54, grip=-1.0)
        if self.stage == "prepare":
            self.configure_grasp(pos)
            self.source_pos = pos
            self.lift = self.grasp + [0.0, 0.0, 0.20]
            self.counts["attempts"] += 1
            self.reach_tries = 0
            self.stable_carry, self.previous_offset = 0, None
            self.begin("approach")

        if self.stage == "raise-before-source-stance":
            if self.near(self.clear_grasp, radius=0.04, limit=28):
                self.begin("source-stance")
            return self.action_at(self.clear_grasp, -1.0)
        if self.stage == "source-stance":
            origin, _ = self.base.get_base_pose()
            if np.linalg.norm(self.reach_goal - origin[:2]) > 0.027 and self.age < 70:
                return self.base_at(self.reach_goal, maximum=0.27, grip=-1.0)
            self.begin("prepare")
            return self.base_at(origin[:2], maximum=0.27, grip=-1.0)
        if self.stage == "approach-base":
            origin, orientation = self.base.get_base_pose()
            displacement = self.reach_goal - origin[:2]
            if np.linalg.norm(displacement) > 0.025 and self.age < (92 if self.carry_contact else 42):
                delta = orientation.T @ np.r_[displacement, 0.0]
                return self.composite.create_action_vector({"base": [*np.clip(delta[:2] * 2.4, -0.27, 0.27), 0.0],
                                                           "base_mode": 1, "right_gripper": [-1.0]})
            self.begin("approach")
        if self.stage == "approach":
            error = self.approach - self.ctrl.ref_pos
            if self.recover_reach and self.age >= 70 and np.linalg.norm(error[:2]) > 0.085:
                if self.reach_tries < 2:
                    origin, _ = self.base.get_base_pose()
                    distance = np.linalg.norm(error[:2])
                    if self.source_recovery:
                        self.reach_goal = self.source_stance(origin, self.pick_point())
                    elif self.carry_contact:
                        self.reach_goal = self.source_alignment(origin, self.approach)
                    else:
                        self.reach_goal = origin[:2] + error[:2] * min(1.0, 0.19 / distance)
                    self.reach_tries += 1
                    self.counts["base_realignments"] += 1
                    self.begin("approach-base")
                else:
                    self.retry_source(self.pick_point())
            elif self.near(self.approach, radius=0.045):
                self.begin("grasp-height")
            return self.action_at(self.approach, -1.0)
        if self.stage == "grasp-height":
            if (self.source_recovery and self.age >= 68
                    and np.linalg.norm(self.grasp - self.ctrl.ref_pos) > 0.037):
                self.retry_source(self.pick_point())
            elif self.near(self.grasp, radius=0.018, limit=68):
                self.begin("grasp")
            return self.action_at(self.grasp, -1.0)
        if self.stage == "grasp":
            if self.age >= 21:
                self.begin("lift")
            return self.action_at(self.grasp, 1.0)
        if self.stage == "lift":
            holding = self.lift_confirmed(pos)
            if ((self.age >= 42 and pos[2] < self.source_pos[2] + 0.055)
                    or (self.carry_contact and self.age >= 90 and not holding)):
                self.retry_source(self.pick_point())
            elif (self.age >= 25 and holding
                  and self.near(self.lift, radius=0.05)):
                self.set_destination(pos)
                self.counts["confirmed_lifts"] += 1
                if self.carry_route:
                    base, _ = self.base.get_base_pose()
                    toward = np.r_[base[:2] - self.ctrl.ref_pos[:2], 0.]
                    length = np.linalg.norm(toward)
                    self.carry_waypoint = self.ctrl.ref_pos + toward * min(0.65, 0.16 / max(length, 0.01))
                    self.carry_waypoint[2] = max(self.carry_waypoint[2], self.lift[2])
                    self.begin("carry-withdraw")
                else:
                    self.begin("bring-to-station")
            return self.action_at(self.lift, 1.0)
        if self.stage == "carry-withdraw":
            if self.near(self.carry_waypoint, radius=0.035, limit=60):
                if self.plan_aisle:
                    base, _ = self.base.get_base_pose()
                    if not self.choose_aisle(base):
                        # No screened route is different from permission to drive straight.
                        self.begin("hold")
                        return self.action_at(self.carry_waypoint, 1.0)
                self.begin("bring-to-station")
            return self.action_at(self.carry_waypoint, 1.0)
        if self.stage == "bring-to-station":
            base, orientation = self.base.get_base_pose()
            difference = self.anchor - base[:2]
            if self.carry_route:
                if self.plan_aisle:
                    while self.route and np.linalg.norm(self.route[0] - base[:2]) <= 0.07:
                        self.route.pop(0)
                    if self.route and self.age < 440:
                        return self.base_at(self.route[0], maximum=0.52, grip=1.0)
                elif np.linalg.norm(difference) > 0.09 and self.age < 320:
                    return self.base_at(self.anchor, maximum=0.58, grip=1.0)
                if self.reorient:
                    self.begin("face-target")
                else:
                    self.target_waypoint(pos)
                    return self.action_at(self.above_target, 1.0)
            else:
                need_base = np.linalg.norm(self.drop[:2] - base[:2]) > 0.63 or (
                    self.carry_contact and difference @ self.outward[:2] > 0.1
                )
                if need_base and self.age < 110 and np.linalg.norm(difference) > 0.07:
                    delta = orientation.T @ np.r_[difference, 0.0]
                    return self.composite.create_action_vector({
                        "base": [*np.clip(delta[:2] * 2.2, -0.28, 0.28), 0.0],
                        "base_mode": 1, "right_gripper": [1.0],
                    })
                self.drop = self.destination + (self.ctrl.ref_pos - pos)
                self.above_target = np.r_[self.drop[:2], max(self.drop[2] + 0.12, self.ctrl.ref_pos[2])]
                self.begin("above-target")
        if self.stage == "face-target":
            base, orientation = self.base.get_base_pose()
            relative = orientation.T @ np.r_[self.destination[:2] - base[:2], 0.0]
            bearing = float(np.arctan2(relative[1], relative[0]))
            if abs(bearing) > 0.28 and self.age < 190:
                return self.composite.create_action_vector({
                    "base": [0., 0., float(np.clip(1.5 * bearing, -0.57, 0.57))],
                    "base_mode": 1, "right_gripper": [1.0],
                })
            self.target_waypoint(pos)
        if self.stage == "above-target":
            if self.near(self.above_target, radius=0.045, limit=105):
                self.begin("set-down")
            return self.action_at(self.above_target, 1.0)
        if self.stage == "set-down":
            if self.near(self.drop, radius=0.022, limit=77):
                self.begin("release")
                self.counts["releases"] += 1
            return self.action_at(self.drop, 1.0)
        if self.stage == "release":
            if self.age > 19:
                self.retreat = self.drop + self.outward * 0.23 + [0.0, 0.0, 0.19]
                self.begin("retreat")
            return self.action_at(self.drop, -1.0)
        if self.stage == "hold":
            return self.action_at(self.carry_waypoint, 1.0)
        return self.action_at(self.retreat, -1.0)


class RimTransferTeacher(CookwareTransferTeacher):
    """Pinch either side of a nearby rim segment instead of a handle."""

    supported_tasks = (STATION_MUG_TASK, STATION_TRAY_TASK)

    def __init__(self, adapter):
        super().__init__(adapter, recover_reach=True, carry_contact=True, carry_route=True,
                         reorient=True, source_recovery=True)
        if hasattr(self.env, "tray_preset"):
            from .kitchen_serveware import serving_trays

            self.tray = next(x for x in serving_trays() if x.name == self.env.tray_preset)
        else:
            from .kitchen_cookware import WORKSHOP_MUGS

            self.vessel = WORKSHOP_MUGS[self.env.mug_preset]
            self.tray = None

    def pick_point(self):
        body = self.env.obj_body_id["obj"]
        pos = self.geom.body_xpos[body].copy()
        frame = self.geom.body_xmat[body].reshape(3, 3)
        origin, _ = self.base.get_base_pose()
        radial = frame.T @ (np.asarray(origin) - pos)
        if self.tray:
            sizes = np.array([self.tray.length_m, self.tray.width_m]) / 2 - self.tray.wall_m / 2
            axis = int(np.abs(radial[:2]).argmax())
            local = np.array([0., 0., self.tray.height_m - .007])
            local[axis] = np.copysign(sizes[axis], radial[axis])
        else:
            outward = radial[:2] / max(np.linalg.norm(radial[:2]), .001)
            r = self.vessel.rim_radius_m - self.vessel.wall_m / 2
            local = np.r_[r * outward, self.vessel.height_m - .011]
        return pos + frame @ local
