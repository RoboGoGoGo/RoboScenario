"""Shared physical outcomes for generated teachers and policies executed through Core."""

from dataclasses import replace

import numpy as np


class WorkcellValidator:
    def __init__(self, adapter, dual):
        self.adapter, self.dual = adapter, dual
        self.streak = 0
        self.ever_grasped = False
        self.peak_height = 0
        self.half_height = 0.07 if dual else float(adapter.env.cube.size[2])

    @property
    def descriptor(self):
        return {
            "id": "dual-contact-level-lift-v1" if self.dual else "grasp-lift-place-release-v2",
            "consecutive_steps": 5,
            "max_speed_m_s": 0.03,
            "minimum_lift_m": 0.1 if self.dual else 0.08,
            **({"minimum_upright_cosine": 0.94} if self.dual else {"release_clearance_m": 0.07}),
        }

    def observe(self, result, action):
        n = self.adapter.env
        pos = n.sim.data.body_xpos[n.pot_body_id if self.dual else n.cube_body_id].copy()
        body = n.pot.root_body if self.dual else n.cube.root_body
        velocity = n.sim.data.get_body_xvelp(body)
        speed = float(np.linalg.norm(velocity))
        if self.dual:
            contacts = [
                bool(
                    n._check_grasp(n.robots[i].gripper["right"], getattr(n.pot, f"handle{i}_geoms"))
                )
                for i in range(2)
            ]
            level = float(n.sim.data.body_xmat[n.pot_body_id].reshape(3, 3)[2, 2])
            height = float(pos[2] - 0.8 - self.half_height)
            valid = bool(
                result.success and all(contacts) and height >= 0.1 and level > 0.94 and speed < 0.03
            )
            check = {
                "grasp_contacts": contacts,
                "upright_cosine": level,
                "height_above_rest_m": height,
            }
        else:
            grasp = bool(n._check_grasp(n.robots[0].gripper["right"], n.cube.contact_geoms))
            self.ever_grasped |= grasp
            height = float(pos[2] - 0.8 - self.half_height)
            self.peak_height = max(height, self.peak_height)
            released = not grasp and np.linalg.norm(self.adapter.raw["robot0_eef_pos"] - pos) > 0.07
            valid = bool(
                result.success
                and self.ever_grasped
                and self.peak_height > 0.08
                and released
                and action[-1] < 0
                and speed < 0.03
            )
            check = {
                "grasp_contact": grasp,
                "ever_grasped": self.ever_grasped,
                "peak_height_m": self.peak_height,
                "released": bool(released),
                "release_requested": bool(action[-1] < 0),
                "inside_goal": bool(result.success),
                "height_above_rest_m": height,
            }
        self.streak = self.streak + 1 if valid else 0
        success = self.streak >= 5
        truncated = self.adapter.steps >= self.adapter.spec.config.max_steps
        self.adapter.ended = success or truncated
        return replace(
            result,
            terminated=success,
            truncated=truncated and not success,
            success=success,
            diagnostics={
                **result.diagnostics,
                "scenario": {
                    **check,
                    "success": success,
                    "native_success": bool(result.success),
                    "linear_speed_m_s": speed,
                    "valid_hold_steps": self.streak,
                    "object_position_m": pos.tolist(),
                },
            },
        )
