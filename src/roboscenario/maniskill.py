"""Invoke installed upstream ManiSkill teachers through the aligned Core adapter.

No upstream solver is copied or reimplemented. Object poses are teacher-only;
recorded learner state remains the native robot's qpos/qvel proprioception.
"""

import hashlib
import importlib
from importlib.metadata import version
from pathlib import Path


class AttemptEnded(Exception):
    """The last native transition was recorded; stop the solver at its budget."""


class ManiSkillBinding:
    def __init__(self, scenario):
        from robogogogo.workbench.maniskill_backend import ManiSkillEnvironment

        self.scenario = scenario
        self.adapter = ManiSkillEnvironment(scenario.task_config())

    def reset(self, seed):
        observation = self.adapter.reset(seed)
        self.seed, self.spec = seed, self.adapter.spec
        self.parameters = {
            "provider": "ManiSkill native Panda motion-planning teacher",
            "scene_seed": seed,
            "controller": "pd_joint_pos",
            "teacher_inputs": "native object/goal poses and robot kinematics",
            "learner_inputs": "RGB base_camera and robot qpos/qvel only",
        }
        return observation

    def program(self, parameters):
        return NativePlannerProgram(self)

    def close(self):
        self.adapter.close()


class NativePlannerProgram:
    def __init__(self, binding):
        self.binding = binding
        # MPlib's native ArticulatedModel can segfault with NumPy 2. Refuse that
        # combination before entering compiled code; the browser owns a separate profile.
        expected = {"mani-skill": "3.0.1", "mplib": "0.1.1", "numpy": "1.26.4", "scipy": "1.16.3"}
        actual = {name: version(name) for name in expected}
        if actual != expected:
            raise RuntimeError(
                "ManiSkill teachers need the qualified planning profile "
                f"{expected}; installed {actual}. Use the browser's managed runtime "
                "or install roboscenario[maniskill]. Existing environments are preserved."
            )
        task = binding.spec.config.task
        name = {
            "PickCube-v1": "pick_cube",
            "StackCube-v1": "stack_cube",
            "PushCube-v1": "push_cube",
        }[task]
        self.module = importlib.import_module(
            "mani_skill.examples.motionplanning.panda.solutions." + name
        )
        modules = [
            self.module,
            *[
                importlib.import_module("mani_skill.examples.motionplanning." + name)
                for name in (
                    "panda.motionplanner",
                    "two_finger_gripper.motionplanner",
                    "base_motionplanner.motionplanner",
                )
            ],
        ]
        binding.parameters["upstream"] = {
            "repository": "https://github.com/mani-skill/ManiSkill",
            "code_license": "Apache-2.0",
            "runtime_versions": actual,
            "source_sha256": {
                m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
                for m in modules
            },
        }

    def run(self, record):
        from robogogogo.workbench.maniskill_backend import ManiSkillTeacherView

        binding, stage, planners = self.binding, ["move"], []
        original = self.module.PandaArmMotionPlanningSolver

        class RecordedPlanner(original):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                planners.append(self)

            def follow_path(self, *args, **kwargs):
                stage[0] = "move"
                return super().follow_path(*args, **kwargs)

            def close_gripper(self, *args, **kwargs):
                stage[0] = "grasp"
                return super().close_gripper(*args, **kwargs)

            def open_gripper(self, *args, **kwargs):
                stage[0] = "release"
                return super().open_gripper(*args, **kwargs)

        def on_step(action, result):
            result.diagnostics["scenario"] = {
                "validator": "ManiSkill native task success",
                "teacher": "upstream motion planning",
                "behavior_stage": stage[0],
            }
            record(action, result, stage[0])
            if result.terminated or result.truncated:
                raise AttemptEnded

        # Each generation job is a separate single-threaded worker process.
        self.module.PandaArmMotionPlanningSolver = RecordedPlanner
        try:
            self.module.solve(
                ManiSkillTeacherView(binding.adapter, on_step),
                seed=binding.seed,
                debug=False,
                vis=False,
            )
        except AttemptEnded:
            pass
        finally:
            self.module.PandaArmMotionPlanningSolver = original
            for planner in planners:
                planner.close()
