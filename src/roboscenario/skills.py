"""Reusable feedback skills and bounded recovery for authored Panda programs."""

import numpy as np

from .world import ASSETS


class FeedbackSkill:
    """Pose/hand phases use live native state; completion belongs to the monitor."""

    def __init__(self, binding, step, parameters):
        self.binding, self.step, self.parameters = binding, step, parameters
        self.skill, self.name = step["skill"], step["object"]
        scene = binding.adapter.scene_state()
        self.origin = scene["objects"][self.name]["position"].copy()
        self.offset = scene["eef"] - self.origin
        self.start = scene["eef"].copy()
        self.kind = binding.adapter.monitor.kinds[self.name]
        self.half = np.asarray(ASSETS[self.kind]["size"])
        self.scan = self.kind.startswith("ycb_")
        self.grasp_height = (
            -0.002 if self.kind == "ycb_strawberry" else 0.008 if self.scan else 0.015
        )
        self.phase = "raise" if self.skill == "place" else "recover"
        self.ticks = self.near_goal = 0
        self.goal = binding.destination(step) if "goal" in step else None
        if self.skill == "push":
            delta = self.goal - self.origin[:2]
            self.direction = delta / max(float(np.linalg.norm(delta)), 1e-6)

    def switch(self, phase):
        self.phase, self.ticks = phase, 0

    def act(self, state):
        scene = self.binding.adapter.scene_state()
        obj = scene["objects"][self.name]["position"]
        pos = np.asarray(state[:3])
        target = pos.copy()
        grip = -1
        phase = self.phase
        self.ticks += 1
        if self.skill == "place":
            grip = 1 if phase in ("raise", "carry", "lower") else -1
            if phase == "raise":
                target = np.r_[self.start[:2], 1.07]
            elif phase == "carry":
                target = np.r_[self.goal + self.offset[:2], 1.07]
            elif phase in ("lower", "release"):
                goal = self.binding.adapter.monitor.goals[self.step["goal"]]
                floor = 0.81 if goal["kind"] == "tray" else 0.8
                target = np.r_[self.goal, floor + self.half[2] + 0.003] + self.offset
            else:
                target = np.r_[self.goal + self.offset[:2], 1.10]
        elif self.skill == "push":
            behind = self.origin[:2] - self.direction * (float(max(self.half[:2])) + 0.065)
            grip = -1 if phase in ("recover", "approach", "retreat", "hold") else 1
            if phase == "recover":
                target = np.r_[self.start[:2], 1.09]
            elif phase in ("approach", "close"):
                target = np.r_[behind, 1.04]
            elif phase == "descend":
                target = np.r_[behind, 0.8 + self.half[2] + 0.02]
            elif phase == "drive":
                target = np.r_[self.goal - self.direction * 0.025, 0.8 + self.half[2] + 0.02]
            else:
                target = np.r_[self.goal - self.direction * 0.08, 1.09]
        else:
            if phase == "recover":
                target = np.r_[self.start[:2], 1.09]
            elif phase == "approach" or self.skill == "reach":
                target = obj + [0, 0, 0.14]
            elif phase in ("descend", "close"):
                target = obj + [0, 0, self.grasp_height]
                grip = 1 if phase == "close" else -1
            else:
                target = np.r_[self.origin[:2] + self.offset[:2], 1.06]
                grip = 1
        limit = 0.18 if self.skill == "push" and phase == "drive" else 0.25 if self.scan else 0.5
        gain = self.parameters.get("gain", 10.0) * (0.65 if self.scan else 1.0)
        action = np.r_[np.clip((target - pos) * gain, -limit, limit), 0, 0, 0, grip]
        distance = np.linalg.norm(target - pos)
        if self.skill == "place":
            if phase == "raise" and distance < 0.014:
                self.switch("carry")
            elif phase == "carry" and distance < 0.012:
                self.offset = pos - obj
                self.switch("lower")
            elif phase == "lower" and (
                distance < 0.008
                or (np.linalg.norm(obj[:2] - self.goal) < 0.02 and obj[2] < 0.84 + self.half[2])
            ):
                self.switch("release")
            elif phase == "release" and self.ticks >= 24:
                self.switch("retreat")
        elif self.skill == "push":
            if phase == "recover" and distance < 0.015:
                self.switch("approach")
            elif phase == "approach" and distance < 0.012:
                self.switch("close")
            elif phase == "close" and self.ticks >= 20:
                self.switch("descend")
            elif phase == "descend" and distance < 0.008:
                self.switch("drive")
            elif phase == "drive":
                self.near_goal = (
                    self.near_goal + 1
                    if np.linalg.norm(obj[:2] - self.goal) < 0.04
                    and self.binding.adapter.monitor.predicate(self.step, scene)[1]["inside_goal"]
                    else 0
                )
                if self.near_goal >= 3 or (distance < 0.01 and self.ticks > 10):
                    self.switch("retreat")
        else:
            if phase == "recover" and distance < 0.015:
                self.switch("approach")
            elif phase == "approach" and distance < 0.012 and self.skill == "pick":
                self.switch("descend")
            elif phase == "descend" and distance < (
                0.014 if self.kind == "ycb_strawberry" else 0.008
            ):
                self.switch("close")
            elif phase == "close" and self.ticks >= (34 if self.scan else 28):
                self.offset = pos - obj
                self.switch("lift")
        return action, f"{self.skill}:{phase}"


class ProgramTeacher:
    def __init__(self, binding, parameters):
        self.binding, self.parameters = binding, parameters
        self.key = None
        self.current = self.recovery = None

    def act(self, state):
        monitor = self.binding.adapter.monitor
        if monitor.index >= len(monitor.steps):
            # Keep the last physical intent while other final predicates settle.
            return self.current.act(state)
        key = (monitor.index, monitor.attempt)
        if key != self.key:
            self.key = key
            step = monitor.steps[monitor.index]
            self.current = FeedbackSkill(self.binding, step, self.parameters)
            self.recovery = None
            if (
                step["skill"] == "place"
                and not self.binding.adapter.scene_state()["objects"][step["object"]]["grasp"]
            ):
                self.recovery = FeedbackSkill(
                    self.binding, {**step, "skill": "pick"}, self.parameters
                )
        if self.recovery is not None:
            step = monitor.steps[monitor.index]
            held, _ = monitor.predicate(
                {**step, "skill": "pick"}, self.binding.adapter.scene_state()
            )
            if held:
                self.recovery = None
                self.current = FeedbackSkill(self.binding, step, self.parameters)
            else:
                action, stage = self.recovery.act(state)
                return action, "recovery:" + stage
        return self.current.act(state)


class ProgramBinding:
    def __init__(self, scenario):
        from .composition_backend import make_adapter

        self.scenario = scenario
        self.adapter = make_adapter(scenario.task_config())

    def reset(self, seed):
        result = self.adapter.reset(seed)
        self.spec = self.adapter.spec
        self.parameters = {
            "program": self.adapter.monitor.program.to_dict(),
            "sampled_scene": self.adapter.sampled,
            "robot_state": result.state.tolist(),
            "teacher_inputs": "native object poses and contacts",
            "learner_inputs": "robot EEF/gripper state and RGB cameras",
        }
        return result

    def destination(self, step):
        return np.asarray(
            self.adapter.sampled["placement_slots"][step["goal"] + ":" + step["object"]]
        ).copy()

    def program(self, parameters):
        return ProgramTeacher(self, parameters)

    def step(self, action):
        return self.adapter.step(action)

    def close(self):
        self.adapter.close()
