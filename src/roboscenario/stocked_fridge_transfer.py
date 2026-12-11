"""Native robot retrieval from authored storage. No object pose writes."""

import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from .generate import sha256, write_json
from .kitchen import digest
from .kitchen_storage import set_open
from .stocked_fridge_placement import StockedWorktopPlacement
from .stocked_fridge_probe import (
    HOLD_TICKS,
    MAX_STEPS,
    OPEN_ANGLE_DEG,
    StockedHingePull,
    hinge_handle_frame,
)

ITEM = "chilled_milk"
SHELF_STANCE = (-0.12, 0.0)
TRANSFER_STEPS = 750
PLACEMENT_STEPS = 650


def full_clearance(corners, point, outward):
    """Signed clearance of the entire object's bounds beyond the opening plane."""
    return float(((corners - point) @ outward).min())


class StockedFridgeFetch:
    def __init__(self, scene, *, prepositioned, neutral=None, guarded_grasp=False):
        self.scene = scene
        self.env = scene.native
        self.robot = self.env.robots[0]
        self.arm = self.robot.part_controllers["right"]
        self.base = self.robot.part_controllers["base"]
        self.controls = self.robot.composite_controller
        self.target = self.env.objects[ITEM]
        self.item = ITEM
        self.guarded_grasp = guarded_grasp
        self.body = scene.model.body(self.target.root_body).id
        self.fixture = self.env.get_fixture(scene.part.fixture)
        self.frame = self.env.sim.data.get_body_xmat(self.fixture.root_body).copy()
        self.outward = -self.frame[:, 1]
        points = np.asarray(self.fixture.get_ext_sites(relative=False))
        self.mouth = points[np.argmax(points @ self.outward)]
        self.gripper = self.robot.gripper["right"]
        self.pad_ids = [
            [scene.model.geom(name).id for name in self.gripper.important_geoms[side]]
            for side in ("left_fingerpad", "right_fingerpad")
        ]
        self.start_pos = self.position()
        self.home_rotation = self.arm.ref_ori_mat.copy()
        self.neutral = self.home_rotation if neutral is None else neutral
        self.stage, self.age, self.attempt = "plan" if prepositioned else "release-door", 0, 0
        if not prepositioned:
            from robocasa.utils.env_utils import compute_robot_base_placement_pose

            stance, _ = compute_robot_base_placement_pose(
                self.env, self.fixture, offset=SHELF_STANCE
            )
            self.shelf_stance = stance[:2]
            # Withdraw in the opening direction, then drop below the panel before
            # driving across to the shelf side. Moving along the latch or crossing
            # at handle height dragged the free door shut in earlier trials.
            self.door_release = self.arm.ref_pos.copy()
            _, tangent = hinge_handle_frame(
                scene.data.xaxis[scene.joint],
                scene.data.xanchor[scene.joint],
                scene.data.geom_xpos[scene.handle],
                np.sign(scene.stroke),
            )
            self.door_retreat = self.door_release + 0.13 * tangent
            self.below_door = self.door_retreat.copy()
            self.below_door[2] = 0.56

    def position(self):
        return self.scene.data.xpos[self.body].copy()

    def corners(self):
        quat = self.scene.data.xquat[self.body][[1, 2, 3, 0]]
        return np.asarray(self.target.get_bbox_points(trans=self.position(), rot=quat))

    def grasped(self):
        pads = [self.gripper.important_geoms[side] for side in ("left_finger", "right_finger")]
        return bool(self.env._check_grasp(pads, self.target))

    def arm_contacts(self):
        scene = self.scene
        pairs = set()
        for contact in scene.data.contact[: scene.data.ncon]:
            names = tuple(scene.model.geom(i).name for i in (contact.geom1, contact.geom2))
            arm = [name.startswith(("robot0_", "gripper0_")) for name in names]
            if arm[0] != arm[1]:
                pairs.add(names)
        return sorted(pairs)

    def goto(self, point, rotation, grip):
        frame = self.arm.origin_ori.T
        error = frame @ (point - self.arm.ref_pos)
        twist = frame @ Rotation.from_matrix(rotation @ self.arm.ref_ori_mat.T).as_rotvec()
        return self.controls.create_action_vector(
            {
                "right": np.r_[np.clip(10 * error, -0.62, 0.62), np.clip(1.6 * twist, -0.6, 0.6)],
                "right_gripper": [grip],
                "base_mode": -1,
            }
        )

    def drive(self, point, grip=-1.0):
        origin, frame = self.base.get_base_pose()
        error = frame.T @ np.r_[point - origin[:2], 0.0]
        return self.controls.create_action_vector(
            {
                "base": [*np.clip(2.8 * error[:2], -0.55, 0.55), 0.0],
                "base_mode": 1,
                "right_gripper": [grip],
            }
        )

    def begin(self, stage):
        self.stage, self.age = stage, 0

    def near(self, point, threshold=0.026):
        return np.linalg.norm(point - self.arm.ref_pos) < threshold

    def plan_grasp(self):
        pads = [self.scene.data.geom_xpos[ids].mean(0) for ids in self.pad_ids]
        relative_axis = self.arm.ref_ori_mat.T @ (pads[1] - pads[0])
        relative_axis[2] = 0
        relative_axis /= np.linalg.norm(relative_axis)
        z = np.array([0.0, 0.0, 1.0])
        local = np.column_stack((relative_axis, np.cross(z, relative_axis), z))
        skew, pitch = ((-0.28, -0.10), (-0.18, -0.02), (-0.40, -0.16))[self.attempt % 3]
        forward = -self.outward + self.frame[:, 0] * skew + z * pitch
        forward /= np.linalg.norm(forward)
        across = np.cross(forward, z)
        across /= np.linalg.norm(across)
        if across @ (self.arm.ref_ori_mat @ relative_axis) < 0:
            across *= -1
        self.rotation = np.column_stack((across, np.cross(forward, across), forward)) @ local.T
        self.local_offset = self.arm.ref_ori_mat.T @ ((pads[0] + pads[1]) / 2 - self.arm.ref_pos)
        corners = self.corners()
        center = corners.mean(0)
        adjustment = (0.012, 0.035, -0.008)[self.attempt % 3]
        center += z * adjustment + 0.018 * self.outward
        self.pick_position = self.position()
        self.grasp = center - self.rotation @ self.local_offset
        self.pregrasp = self.grasp + 0.19 * self.outward
        self.lift = self.grasp + [0.0, 0.0, 0.055]
        clearance = full_clearance(corners, self.mouth, self.outward)
        self.withdraw = self.lift + (0.075 - clearance) * self.outward

    def action(self):
        self.age += 1
        if self.stage == "release-door":
            if self.age >= 13:
                self.begin("clear-door")
            return self.goto(self.door_release, self.home_rotation, -1.0)
        if self.stage == "clear-door":
            if self.age >= 45 or self.near(self.door_retreat):
                # Leave the microwave worktop behind the elbow before stowing
                # below the door panel and sliding sideways.
                origin, _ = self.base.get_base_pose()
                along = (self.shelf_stance - origin[:2]) @ self.outward[:2]
                self.free_counter = origin[:2] + self.outward[:2] * (along + 0.14)
                self.begin("clear-rear-worktop")
            return self.goto(self.door_retreat, self.home_rotation, -1.0)
        if self.stage == "clear-rear-worktop":
            origin, _ = self.base.get_base_pose()
            if np.linalg.norm(self.free_counter - origin[:2]) < 0.035 or self.age >= 110:
                self.below_door = self.arm.ref_pos.copy()
                self.below_door[2] = 0.62
                self.begin("tuck-under-door")
            return self.drive(self.free_counter)
        if self.stage == "tuck-under-door":
            if self.age >= 75 or self.near(self.below_door, 0.05):
                origin, _ = self.base.get_base_pose()
                x = self.frame[:2, 0]
                self.shelf_side = origin[:2] + x * ((self.shelf_stance - origin[:2]) @ x)
                self.begin("shelf-side")
            return self.goto(self.below_door, self.home_rotation, -1.0)
        if self.stage in ("shelf-side", "shelf-stance"):
            goal = self.shelf_side if self.stage == "shelf-side" else self.shelf_stance
            origin, _ = self.base.get_base_pose()
            if np.linalg.norm(goal - origin[:2]) < 0.035 or self.age >= 150:
                if self.stage == "shelf-side":
                    # Keep the arm on the shelf side before driving forward.
                    # With the wrist still extended across the open panel,
                    # the upper links contacted it and carried it toward shut.
                    self.shelf_tuck = np.r_[origin[:2], 0.84] - 0.22 * self.outward
                    self.begin("fold-into-shelf-lane")
                else:
                    self.ready = np.r_[self.position()[:2], 1.29] + self.outward * 0.28
                    self.begin("reorient-for-shelf")
            return self.drive(goal)
        if self.stage == "fold-into-shelf-lane":
            if self.near(self.shelf_tuck, 0.045) or self.age >= 100:
                self.begin("shelf-stance")
            return self.goto(self.shelf_tuck, self.neutral, -1.0)
        if self.stage == "reorient-for-shelf":
            if self.near(self.ready, 0.04) or self.age >= 100:
                self.begin("plan")
            return self.goto(self.ready, self.neutral, -1.0)
        if self.stage == "plan":
            self.plan_grasp()
            self.begin("approach")
        if self.stage == "approach":
            aligned = (
                not self.guarded_grasp
                or Rotation.from_matrix(self.rotation @ self.arm.ref_ori_mat.T).magnitude() < 0.23
            )
            if (self.near(self.pregrasp, 0.035) and aligned) or self.age >= 105:
                self.begin("insert")
            return self.goto(self.pregrasp, self.rotation, -1.0)
        if self.stage == "insert":
            displacement = self.position() - self.pick_position
            goal = self.grasp + np.clip(displacement, -0.026, 0.026)
            insert_goal = goal
            grasp_now = self.near(goal, 0.017)
            if self.guarded_grasp:
                forward_error = float((self.arm.ref_pos - goal) @ self.outward)
                lateral_error = abs(float((self.arm.ref_pos - goal) @ self.frame[:, 0]))
                pushed = -float(displacement @ self.outward) > 0.008
                limit = 0.012 if forward_error < 0.065 else 0.034
                if pushed and lateral_error > 0.012:
                    limit = 0.0
                insert_goal = goal + self.outward * max(0.0, forward_error - limit)
                grasp_now = grasp_now or (
                    pushed and lateral_error < 0.012 and forward_error < 0.034
                )
            if grasp_now or self.age >= (160 if self.guarded_grasp else 75):
                self.grasp = insert_goal
                self.lift = insert_goal + [0.0, 0.0, 0.055]
                self.begin("grasp")
            return self.goto(insert_goal, self.rotation, -1.0)
        if self.stage == "grasp":
            if self.age >= 17 and self.grasped():
                self.begin("lift")
            elif self.age >= 40:
                self.begin("retry")
            return self.goto(self.grasp, self.rotation, 1.0)
        if self.stage == "lift":
            rise = self.position()[2] - self.pick_position[2]
            # Deep shelf reaches can stall a few millimetres below the lift
            # waypoint. Retract an already grasped, lifted item toward open
            # space, where the arm can finish lifting. This is not a score.
            shallow_clear = self.guarded_grasp and self.age >= 52 and rise > 0.021
            if (rise > 0.032 or shallow_clear) and self.grasped():
                self.begin("withdraw")
            elif self.age >= 70:
                self.begin("retry")
            return self.goto(self.lift, self.rotation, 1.0)
        if self.stage == "withdraw":
            if self.age >= 115:
                self.begin("retry")
            return self.goto(self.withdraw, self.rotation, 1.0)
        if self.age >= 40 or self.near(self.pregrasp):
            self.attempt += 1
            self.begin("plan")
        return self.goto(self.pregrasp, self.rotation, -1.0)


def run_transfer_probe(
    scene,
    manifest,
    seed,
    output,
    *,
    offset,
    preopened,
    retrieve_only=False,
    handle_height_offset=0.0,
    guarded_grasp=False,
):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    policy = StockedHingePull(scene, handle_height_offset=handle_height_offset)
    neutral = policy.arm.ref_ori_mat.copy()
    fixture, _ = scene.native.stock_regions[ITEM]
    item = next(item for item in scene.native.stock_items if item.name == ITEM)
    bay = scene.native.stock_bays[item.station]
    if bay.fixture != fixture.name or bay.fixture != scene.part.fixture:
        raise ValueError("The probe's target must start inside the selected refrigerator.")
    if preopened:
        # Controlled diagnostic initial condition, never counted as robot opening.
        set_open(scene.native, bay, 0.94)
        for _ in range(12):
            scene.native.step(scene.zero)
    initial_angle = policy.angle()
    torso = scene.native.robots[0]._ref_torso_joint_pos_indexes[0]
    initial_torso_m = float(scene.data.qpos[torso])
    controller_hashes = {
        "opening": sha256(Path(__file__).with_name("stocked_fridge_probe.py")),
        "transfer": sha256(__file__),
        "placement": sha256(Path(__file__).with_name("stocked_fridge_placement.py")),
    }
    opening_streak = opposing = 0
    retrieve_streak = 0
    max_clearance, peak_z = -math.inf, -math.inf
    trace = []
    fetch = (
        StockedFridgeFetch(scene, prepositioned=True, guarded_grasp=guarded_grasp)
        if preopened
        else None
    )
    fetched_at = 0
    retrieval_at_pass = None
    opened_at = 0
    fetch_start = 0
    placed_streak = 0
    placement = None
    blocked = None
    peak_angle = initial_angle
    steps = 0
    for step in range(1, MAX_STEPS + TRANSFER_STEPS + PLACEMENT_STEPS + 1):
        if (
            (fetch is None and step > MAX_STEPS)
            or (not fetched_at and fetch is not None and step - fetch_start > TRANSFER_STEPS)
            or (placement is not None and step - fetched_at > PLACEMENT_STEPS)
        ):
            break
        controller = placement or fetch or policy
        scene.native.step(controller.action())
        steps = step
        angle = policy.angle()
        peak_angle = max(angle, peak_angle)
        if fetch is None:
            opening_streak = opening_streak + 1 if angle >= OPEN_ANGLE_DEG else 0
            opposing += int(all(policy.contacts()))
            if step % 10 == 0:
                trace.append({"step": step, "stage": policy.stage, "door_deg": angle})
            if opening_streak >= HOLD_TICKS and opposing >= 4:
                opened_at = opened_at or step
            # Pull beyond the opening score to leave useful clearance for the arm.
            if opened_at and (angle >= 83.0 or step - opened_at >= 40 or step == MAX_STEPS):
                fetch = StockedFridgeFetch(
                    scene, prepositioned=False, neutral=neutral, guarded_grasp=guarded_grasp
                )
                fetch_start = step
            continue
        pos, ee = fetch.position(), fetch.arm.ref_pos
        clearance = full_clearance(fetch.corners(), fetch.mouth, fetch.outward)
        lifted = float(pos[2] - fetch.start_pos[2])
        grasped = fetch.grasped()
        if not fetched_at:
            max_clearance = max(clearance, max_clearance)
            peak_z = max(lifted, peak_z)
            retrieve_streak = (
                retrieve_streak + 1 if clearance > 0.025 and lifted > 0.03 and grasped else 0
            )
            if retrieve_streak >= HOLD_TICKS:
                fetched_at = step
                retrieval_at_pass = {"clearance_m": clearance, "height_gain_m": lifted}
        if step % 10 == 0 or step == fetched_at:
            trace.append(
                {
                    "step": step,
                    "stage": controller.stage,
                    "door_deg": angle,
                    "object_m": pos.tolist(),
                    "eef_m": ee.tolist(),
                    "base_m": fetch.base.get_base_pose()[0].tolist(),
                    "clearance_m": clearance,
                    "height_gain_m": lifted,
                    "opposing_fingers": grasped,
                    "robot_contacts": fetch.arm_contacts(),
                    "upright_cosine": float(scene.data.xmat[fetch.body].reshape(3, 3)[2, 2]),
                    "supported_by_destination": placement.on_top() if placement else False,
                }
            )
        if step == fetched_at:
            if retrieve_only:
                break
            placement = StockedWorktopPlacement(fetch)
        if placement is not None:
            placed_streak = placed_streak + 1 if placement.supported_and_released() else 0
            if placed_streak >= 20 or placement.failure:
                break
        elif angle < 49.0 and step - fetch_start >= 25:
            blocked = "door closed again before the grasp and withdrawal"
            break
    receipt = {
        "scope": "Privileged native robot actions. A preopened trial gives no robot opening credit.",
        "manifest_sha256": digest(manifest),
        "controller_sha256": controller_hashes,
        "seed": seed,
        "offset_m": list(offset),
        "handle_height_offset_m": handle_height_offset,
        "initial_torso_m": initial_torso_m,
        "preopened": preopened,
        "guarded_grasp": guarded_grasp,
        "item": ITEM,
        "steps": steps,
        "opening": {
            "initial_deg": initial_angle,
            "peak_deg": peak_angle,
            "robot_passed": not preopened and abs(initial_angle) < 3 and opened_at > 0,
            "first_pass_step": opened_at or None,
        },
        "retrieval": {
            "passed": fetched_at > 0,
            "first_pass_step": fetched_at or None,
            "at_pass": retrieval_at_pass,
            "blocked": blocked,
            "max_clearance_m": None if not math.isfinite(max_clearance) else max_clearance,
            "max_height_gain_m": None if not math.isfinite(peak_z) else peak_z,
        },
        "placement": {
            "requested": not retrieve_only,
            "worktop": placement.name if placement else None,
            "passed": placed_streak >= 20,
            "consecutive_settled_ticks": placed_streak,
            "stage": placement.stage if placement else None,
            "failure": placement.failure if placement else None,
        },
        "trace": trace,
    }
    write_json(output / "summary.json", receipt)
    return not (
        receipt["retrieval"]["passed"]
        and (preopened or receipt["opening"]["robot_passed"])
        and (retrieve_only or receipt["placement"]["passed"])
    )
