"""Headless native PandaOmron probe for the stocked kitchen's fridge handle."""

import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from .generate import sha256, write_json
from .kitchen import digest

OPEN_ANGLE_DEG = 70.0
HOLD_TICKS = 8
MAX_STEPS = 650


def hinge_handle_frame(axis, pivot, handle, direction):
    """Return the outward tangent along the handle's real opening arc."""
    arm = handle - pivot
    radial = arm - axis * (axis @ arm)
    length = np.linalg.norm(radial)
    if length < 0.02:
        raise ValueError("The selected handle is too close to the hinge axis.")
    return radial / length, direction * np.cross(axis, radial / length)


def opposing_contacts(contacts, pads, target):
    hits = [False, False]
    for contact in contacts:
        first, second = contact.geom1, contact.geom2
        other = second if first == target else first if second == target else -1
        for index, side in enumerate(pads):
            if other in side:
                hits[index] = True
    return hits


class StockedHingePull:
    def __init__(self, scene, *, handle_height_offset=0.0):
        if not scene.hinge:
            raise ValueError("This probe needs an articulated door hinge.")
        self.scene = scene
        robot = scene.native.robots[0]
        self.arm = robot.part_controllers["right"]
        self.controls = robot.composite_controller
        gripper = robot.gripper["right"].important_geoms
        self.pads = [
            [scene.model.geom(name).id for name in gripper[side]]
            for side in ("left_fingerpad", "right_fingerpad")
        ]
        self.direction = np.sign(scene.stroke)
        self.handle_height_offset = handle_height_offset
        self.shelf_clearance = "receiving_shelf_stock_landing" in scene.native.fixtures
        self.stage = "clear-landing-shelf" if self.shelf_clearance else "approach"
        self.age, self.attempt = 0, 0
        self._pinch_sign = None
        self._lock_ticks = 0
        self.approach_error = None

    def contacts(self):
        s = self.scene
        return opposing_contacts(s.data.contact[: s.data.ncon], self.pads, s.handle)

    def angle(self):
        return float(math.degrees(self.direction * self.scene.data.qpos[self.scene.qpos]))

    def _set_stage(self, stage):
        self.stage, self.age = stage, 0

    def action(self):
        self.age += 1
        s, arm = self.scene, self.arm
        axis, pivot = s.data.xaxis[s.joint], s.data.xanchor[s.joint]
        handle = s.data.geom_xpos[s.handle].copy()
        radial, outward = hinge_handle_frame(axis, pivot, handle, self.direction)
        if self.stage == "pull":
            # Lead the measured native handle a small distance along its revolute arc.
            lookahead = self.direction * min(0.14, 0.008 * self.age)
            lead = Rotation.from_rotvec(axis * lookahead)
            handle = pivot + lead.apply(handle - pivot)
            radial, outward = lead.apply(radial), lead.apply(outward)
        left, right = (s.data.geom_xpos[ids].mean(0) for ids in self.pads)
        local_axis = arm.ref_ori_mat.T @ (right - left)
        local_axis[2] = 0.0
        local_axis /= np.linalg.norm(local_axis)
        z = np.array([0.0, 0.0, 1.0])
        local_frame = np.column_stack((local_axis, np.cross(z, local_axis), z))
        if self._pinch_sign is None:
            self._pinch_sign = 1.0 if (arm.ref_ori_mat @ local_axis) @ radial >= 0 else -1.0
        across, forward = self._pinch_sign * radial, -outward
        desired = np.column_stack((across, np.cross(forward, across), forward)) @ local_frame.T
        local_center = arm.ref_ori_mat.T @ ((left + right) / 2 - arm.ref_pos)
        adjust_z = self.handle_height_offset + (0.0, -0.035, 0.035)[self.attempt % 3]
        grasp = handle + axis * adjust_z - desired @ local_center
        pregrasp = grasp + 0.13 * outward
        error = Rotation.from_matrix(desired @ arm.ref_ori_mat.T).as_rotvec()
        grip = -1.0
        if self.stage == "clear-landing-shelf":
            # Reach forward on the room side of the ledge before crossing
            # toward the latch. The straight diagonal intersected the ledge.
            goal = pregrasp - 0.24 * radial
            if np.linalg.norm(goal - arm.ref_pos) < 0.045 or self.age >= 95:
                self._set_stage("approach")
        elif self.stage == "approach":
            goal = pregrasp
            self.approach_error = float(np.linalg.norm(goal - arm.ref_pos))
            if self.approach_error < 0.036 and np.linalg.norm(error) < 0.45:
                self._set_stage("insert")
            elif self.age >= 105:
                self._set_stage("retreat")
        elif self.stage == "insert":
            goal = grasp + max(0.0, 0.13 - self.age * 0.004) * outward
            if self.age >= 43:
                self._lock_ticks = 0
                self._set_stage("grasp")
        elif self.stage == "grasp":
            goal, grip = grasp, 1.0
            self._lock_ticks = self._lock_ticks + 1 if all(self.contacts()) else 0
            if self._lock_ticks >= 4:
                self._set_stage("pull")
            elif self.age >= 36:
                self._set_stage("retreat")
        elif self.stage == "pull":
            goal, grip = grasp, 1.0
            if self.age >= 210:
                self._set_stage("retreat")
        else:
            goal = pregrasp + 0.05 * outward
            if self.age >= 28:
                self.attempt += 1
                self._set_stage("clear-landing-shelf" if self.shelf_clearance else "approach")
        local = arm.origin_ori.T
        action = np.r_[
            np.clip(10.0 * (local @ (goal - arm.ref_pos)), -0.62, 0.62),
            np.clip(1.6 * (local @ error), -0.62, 0.62),
        ]
        return self.controls.create_action_vector(
            {"right": action, "right_gripper": [grip], "base_mode": -1.0}
        )


def run_fridge_probe(scene, manifest, seed, output, *, offset, handle_height_offset=0.0):
    """Run the same bounded controller in a reset room, never forcing the hinge."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    policy = StockedHingePull(scene, handle_height_offset=handle_height_offset)
    initial = policy.angle()
    peak, streak, contacts, bilateral = initial, 0, 0, 0
    trace = []
    for step in range(1, MAX_STEPS + 1):
        action = policy.action()
        scene.native.step(action)
        hit = policy.contacts()
        contacts += any(hit)
        bilateral += all(hit)
        angle = policy.angle()
        peak = max(peak, angle)
        streak = streak + 1 if angle >= OPEN_ANGLE_DEG else 0
        if step % 10 == 0 or streak >= HOLD_TICKS:
            trace.append(
                {
                    "step": step,
                    "stage": policy.stage,
                    "door_deg": angle,
                    "handle_pad_contact": hit,
                    "eef_m": policy.arm.ref_pos.tolist(),
                    "approach_error_m": policy.approach_error,
                }
            )
        if streak >= HOLD_TICKS and bilateral >= 4:
            break
    receipt = {
        "scope": "Privileged PandaOmron robot actions only, from a preset fixture-relative stance.",
        "manifest_sha256": digest(manifest),
        "controller_sha256": sha256(__file__),
        "seed": seed,
        "offset_m": list(offset),
        "handle_height_offset_m": handle_height_offset,
        "fixture": scene.part.fixture,
        "steps": step,
        "initial_door_deg": initial,
        "peak_door_deg": peak,
        "final_door_deg": policy.angle(),
        "threshold_door_deg": OPEN_ANGLE_DEG,
        "required_hold_ticks": HOLD_TICKS,
        "final_hold_ticks": streak,
        "handle_contact_ticks": contacts,
        "opposing_handle_contact_ticks": bilateral,
        "passed": abs(initial) < 3 and streak >= HOLD_TICKS and bilateral >= 4,
        "trace": trace,
    }
    write_json(output / "summary.json", receipt)
    return not receipt["passed"]
