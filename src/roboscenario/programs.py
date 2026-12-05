"""Composable feedback stages for supported native robot/controller bindings."""

import numpy as np


class WorkcellProgram:
    def __init__(self, binding, parameters):
        self.binding, self.parameters = binding, parameters
        self.stage, self.ticks = "approach", 0
        self.origin = binding.position().copy()
        self.scanned = binding.scenario.target != "block"
        self.grasp_height = (
            -0.002
            if binding.scenario.target == "ycb_strawberry"
            else 0.008
            if self.scanned
            else 0.015
        )
        self.limit = 0.25 if self.scanned else 0.5
        self.offset = np.array([0, 0, self.grasp_height])
        parameters["applied_motion_profile"] = {
            "kind": "scan-aware" if self.scanned else "block-reference",
            "grasp_height_m": self.grasp_height,
            "normalized_translation_limit": self.limit,
            "gain_scale": 0.65 if self.scanned else 1,
            "remeasure_grasp_offsets": self.scanned,
        }

    def act(self, state):
        b = self.binding
        p = np.asarray(state[:3])
        obj = b.position()
        target = self.origin.copy()
        grip = -1
        if self.stage == "approach":
            target[2] += 0.14
        elif self.stage in ("descend", "close"):
            target = obj + np.array([0, 0, self.grasp_height])
            grip = 1 if self.stage == "close" else -1
        elif self.stage == "lift":
            target[2] += 0.19
            grip = 1
        elif self.stage == "carry":
            target = np.r_[b.adapter.env.goal, 0.99] + self.offset
            grip = 1
        elif self.stage in ("lower", "release"):
            target = np.r_[b.adapter.env.goal, 0.8 + 0.01 + b.half_height + 0.003] + self.offset
            grip = 1 if self.stage == "lower" else -1
        else:
            target = np.r_[b.adapter.env.goal, 1.05]
            grip = -1
        gain = self.parameters["gain"] * (0.65 if self.scanned else 1)
        action = np.r_[np.clip((target - p) * gain, -self.limit, self.limit), 0, 0, 0, grip]
        emitted = self.stage
        self.ticks += 1
        distance = np.linalg.norm(target - p)
        if self.stage == "approach" and distance < 0.012:
            self.stage, self.ticks = "descend", 0
        elif self.stage == "descend" and distance < (
            0.014 if self.binding.scenario.target == "ycb_strawberry" else 0.008
        ):
            self.stage, self.ticks = "close", 0
        elif self.stage == "close" and self.ticks >= (32 if self.scanned else 24):
            self.offset = p - obj
            self.stage, self.ticks = "lift", 0
        elif self.stage == "lift" and distance < 0.015:
            if self.scanned:
                self.offset = p - obj
            self.stage, self.ticks = "carry", 0
        elif self.stage == "carry" and distance < 0.012:
            if self.scanned:
                self.offset = p - obj
            self.stage, self.ticks = "lower", 0
        elif (
            self.stage == "lower"
            and self.ticks > 8
            and (
                distance < 0.008
                or (
                    self.scanned
                    and np.max(np.abs(obj[:2] - b.adapter.env.goal)) < 0.035
                    and obj[2] < 0.81 + b.half_height + 0.012
                )
            )
        ):
            self.stage, self.ticks = "release", 0
        elif self.stage == "release" and self.ticks >= 20:
            self.stage, self.ticks = "retreat", 0
        return action, emitted


class DualLiftProgram:
    def __init__(self, binding, parameters):
        self.binding, self.parameters = binding, parameters
        self.origin = np.array(
            [binding.adapter.env._handle0_xpos, binding.adapter.env._handle1_xpos]
        ).copy()
        self.orientations = []
        n = binding.adapter.env
        pot = n.sim.data.body_xmat[n.pot_body_id].reshape(3, 3)
        desired = np.arctan2(pot[1, 1], pot[0, 1])
        for robot in n.robots:
            rotation = n.sim.data.site_xmat[robot.eef_site_id["right"]].reshape(3, 3).copy()
            current = np.arctan2(rotation[1, 0], rotation[0, 0])
            delta = (desired - current + np.pi / 2) % np.pi - np.pi / 2
            c, d = np.cos(delta), np.sin(delta)
            self.orientations.append(np.array([[c, -d, 0], [d, c, 0], [0, 0, 1]]) @ rotation)
        self.stage, self.ticks = "approach", 0

    def act(self, state):
        p = np.array([state[:3], state[8:11]])
        target = self.origin.copy()
        grip = -1
        if self.stage == "approach":
            target[:, 2] += 0.12
        elif self.stage in ("descend", "close"):
            target[:, 2] += 0.005
            grip = 1 if self.stage == "close" else -1
        else:
            target[:, 2] += 0.23
            grip = 1
        rotations = []
        for i, robot in enumerate(self.binding.adapter.env.robots):
            current = self.binding.adapter.env.sim.data.site_xmat[
                robot.eef_site_id["right"]
            ].reshape(3, 3)
            error = sum(np.cross(current[:, j], self.orientations[i][:, j]) for j in range(3)) / 2
            rotations.append(np.clip(error * 1.5, -0.5, 0.5))
        action = np.concatenate(
            [
                np.r_[
                    np.clip((target[i] - p[i]) * self.parameters["gain"], -0.5, 0.5),
                    rotations[i],
                    grip,
                ]
                for i in range(2)
            ]
        )
        distance = np.max(np.linalg.norm(target - p, axis=1))
        emitted = self.stage
        self.ticks += 1
        if (
            self.stage == "approach"
            and distance < 0.014
            and max(np.linalg.norm(r) for r in rotations) < 0.05
        ):
            self.stage, self.ticks = "descend", 0
        elif self.stage == "descend" and distance < 0.009:
            self.stage, self.ticks = "close", 0
        elif self.stage == "close" and self.ticks >= 28:
            self.stage, self.ticks = "lift", 0
        elif self.stage == "lift" and distance < 0.016:
            self.stage, self.ticks = "hold", 0
        return action, emitted
