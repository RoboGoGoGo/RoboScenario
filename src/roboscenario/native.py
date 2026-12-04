"""First supported binding: native Panda OSC actions in robosuite Lift."""

from dataclasses import replace

import numpy as np


class LiftValidator:
    """Checks native physical state, independently of program stage completion."""

    def __init__(self, *, table_height, cube_half_height, hold_steps=5):
        self.base_height = table_height + cube_half_height
        self.hold_steps = hold_steps
        self.streak = 0

    def observe(self, *, position, velocity, grasped, native_success):
        height = float(position[2] - self.base_height)
        speed = float(np.linalg.norm(velocity))
        valid = bool(native_success and grasped and height >= 0.10 and speed < 0.03)
        self.streak = self.streak + 1 if valid else 0
        return {
            "success": self.streak >= self.hold_steps,
            "native_success": bool(native_success),
            "height_above_rest_m": height,
            "linear_speed_m_s": speed,
            "grasp_contact": bool(grasped),
            "valid_hold_steps": self.streak,
        }


class PandaLift:
    def __init__(self, scenario):
        from robogogogo.workbench.robosuite_backend import RobosuiteEnvironment

        self.adapter = RobosuiteEnvironment(scenario.task_config())

    def reset(self, seed):
        observation = self.adapter.reset(seed)
        native = self.adapter.env
        # Controller scaling and gripper binding are fixed and checked, not inferred across robots.
        controller = self.adapter.spec.action_semantics["controllers"][0]["body_parts"]["right"]
        if (
            self.adapter.spec.runtime_versions.get("robosuite") != "1.5.2"
            or len(self.adapter.spec.action_names) != 7
            or controller.get("type") != "OSC_POSE"
            or controller.get("input_ref_frame") != "world"
            or controller.get("input_type") != "delta"
        ):
            raise ValueError("Recipe requires robosuite 1.5.2 Panda world-frame delta OSC")
        self.validator = LiftValidator(
            table_height=float(native.table_offset[2]),
            cube_half_height=float(native.cube.size[2]),
        )
        self.initial_cube = native.sim.data.body_xpos[native.cube_body_id].copy()
        self.spec = replace(
            self.adapter.spec,
            task_metadata={
                **self.adapter.spec.task_metadata,
                "generator": "roboscenario",
                "execution_fidelity": "native physics and controller actions",
                "validator": {
                    "id": "contact-lift-hold-v1",
                    "height_above_rest_m": 0.10,
                    "max_linear_speed_m_s": 0.03,
                    "consecutive_steps": self.validator.hold_steps,
                    "requires_native_success": True,
                    "requires_grasp_contact": True,
                },
            },
        )
        self.parameters = {
            "initial_cube_position_m": self.initial_cube.tolist(),
            "initial_cube_quaternion_wxyz": native.sim.data.body_xquat[
                native.cube_body_id
            ].tolist(),
            "cube_half_size_m": list(map(float, native.cube.size)),
            "initial_robot_state": observation.state.tolist(),
            "scene_sampler": "native seeded Lift object pose/yaw, size and robot initialization",
        }
        return observation

    def step(self, action):
        result = self.adapter.step(action)
        native = self.adapter.env
        position = native.sim.data.body_xpos[native.cube_body_id].copy()
        velocity = native.sim.data.get_body_xvelp(native.cube.root_body).copy()
        grasped = native._check_grasp(
            gripper=native.robots[0].gripper["right"], object_geoms=native.cube.contact_geoms
        )
        check = self.validator.observe(
            position=position, velocity=velocity, grasped=grasped, native_success=result.success
        )
        # Continue after native Lift's lower height threshold until our declared hold predicate.
        truncated = self.adapter.steps >= self.spec.config.max_steps
        self.adapter.ended = check["success"] or truncated
        return replace(
            result,
            terminated=check["success"],
            truncated=truncated and not check["success"],
            success=check["success"],
            diagnostics={
                **result.diagnostics,
                "scenario": {**check, "cube_position_m": position.tolist()},
            },
        )

    def close(self):
        self.adapter.close()
