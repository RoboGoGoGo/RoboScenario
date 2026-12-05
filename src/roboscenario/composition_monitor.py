"""Independent ordered physical predicates; an authored teacher cannot label success."""

from dataclasses import replace

import numpy as np

from .world import ASSETS


class ProgramMonitor:
    def __init__(self, program, adapter):
        self.program, self.adapter = program, adapter
        self.steps = program.value["steps"]
        self.index = self.ticks = self.streak = 0
        self.attempt = 1
        self.failed = None
        self.events = []
        self.initial = {row["id"]: np.array(row["position"]) for row in adapter.sampled["objects"]}
        self.kinds = {row["id"]: row["kind"] for row in adapter.sampled["objects"]}
        self.goals = {row["id"]: row for row in adapter.sampled["goals"]}
        self.grasped = dict.fromkeys(self.kinds, False)
        self.contact = dict.fromkeys(self.kinds, False)
        self.peak = dict.fromkeys(self.kinds, 0.0)
        self.completed = []

    def predicate(self, step, scene, *, release_requested=True):
        obj = scene["objects"][step["object"]]
        pos, name, skill = obj["position"], step["object"], step["skill"]
        half = np.asarray(ASSETS[self.kinds[name]]["size"])
        if skill == "reach":
            valid = np.linalg.norm(scene["eef"] - pos - [0, 0, 0.14]) < 0.015 and not obj["grasp"]
            return bool(valid), {"reached": bool(valid)}
        if skill == "pick":
            height = float(pos[2] - 0.8 - half[2])
            valid = obj["grasp"] and height > 0.10 and obj["speed"] < 0.05
            return bool(valid), {"grasp_contact": obj["grasp"], "height_above_rest_m": height}
        goal = self.goals[step["goal"]]
        extent = np.abs(obj["rotation"]) @ half
        inside = np.max(np.abs(pos[:2] - goal["position"]) + extent[:2]) < 0.071
        # Rotated bounding boxes overestimate the support height of tapered scans.
        # Require actual MuJoCo contact with the destination surface instead.
        height_ok = bool(obj.get("supports", {}).get(step["goal"], False))
        clearance = float(np.linalg.norm(scene["eef"] - pos))
        released = not obj["grasp"] and clearance > 0.075
        travelled = float(np.linalg.norm(pos[:2] - self.initial[name]))
        physical = (
            self.grasped[name] and self.peak[name] > 0.10
            if skill == "place"
            else self.contact[name] and travelled > 0.06
        )
        valid = bool(
            inside
            and height_ok
            and released
            and release_requested
            and obj["speed"] < 0.035
            and physical
        )
        return valid, dict(
            inside_goal=bool(inside),
            resting=bool(height_ok),
            released=bool(released),
            ever_grasped=self.grasped[name],
            ever_contact=self.contact[name],
            peak_height_m=self.peak[name],
            displacement_m=travelled,
            clearance_m=clearance,
            linear_speed_m_s=obj["speed"],
        )

    def observe(self, result, action, scene):
        executed_attempt = self.attempt
        for name, obj in scene["objects"].items():
            self.grasped[name] |= obj["grasp"]
            self.contact[name] |= obj["contact"]
            self.peak[name] = max(
                self.peak[name],
                float(obj["position"][2] - 0.8 - ASSETS[self.kinds[name]]["size"][2]),
            )
            if obj["position"][2] < 0.72:
                self.failed = "object_fell_off_table"
        active = self.steps[min(self.index, len(self.steps) - 1)]
        check, advanced = {}, False
        if self.index < len(self.steps) and not self.failed:
            self.ticks += 1
            valid, check = self.predicate(
                active,
                scene,
                release_requested=bool(action[-1] < 0)
                if active["skill"] in ("place", "reach")
                else True,
            )
            self.streak = self.streak + 1 if valid else 0
            if self.streak >= 5:
                self.completed.append(dict(active))
                self.events.append(
                    dict(
                        step=self.index,
                        attempt=self.attempt,
                        transition=self.adapter.steps,
                        status="passed",
                    )
                )
                self.index += 1
                self.ticks = self.streak = 0
                self.attempt = 1
                advanced = True
            elif self.ticks >= active["timeout"]:
                self.events.append(
                    dict(
                        step=self.index,
                        attempt=self.attempt,
                        transition=self.adapter.steps,
                        status="failed",
                        reason="physical_predicate_timeout",
                    )
                )
                if self.attempt >= active["attempts"]:
                    self.failed = "skill_attempts_exhausted"
                else:
                    self.attempt += 1
                    self.ticks = self.streak = 0
        # Later steps may move an object again. Recheck the last fulfilled intent
        # for each object so earlier completed objects cannot silently leave goals.
        latest = {step["object"]: step for step in self.completed}
        retained = all(self.predicate(step, scene)[0] for step in latest.values())
        success = self.index == len(self.steps) and retained and not self.failed
        terminal = bool(success or self.failed)
        truncated = self.adapter.steps >= self.adapter.config.max_steps and not terminal
        self.adapter.ended = terminal or truncated
        return replace(
            result,
            reward=float(advanced),
            terminated=terminal,
            truncated=truncated,
            success=bool(success),
            diagnostics={
                **result.diagnostics,
                "scenario": {
                    **check,
                    "validator": "ordered-physical-program-v1",
                    "success": bool(success),
                    "program_step": min(self.index, len(self.steps)),
                    "program_steps": len(self.steps),
                    "active_skill": active["skill"],
                    "active_object": active["object"],
                    "attempt": executed_attempt,
                    "failure_reason": self.failed,
                    "retained_final_conditions": bool(retained),
                    "events": list(self.events),
                    "object_positions_m": {
                        name: obj["position"].tolist() for name, obj in scene["objects"].items()
                    },
                },
            },
        )


def validate_task_outcomes(outcomes, program):
    """A task may declare final predicates independently of a teacher's skill plan."""
    import copy

    objects = {row["id"] for row in program["objects"]}
    goals = {row["id"] for row in program["goals"]}
    if not isinstance(outcomes, list) or not 1 <= len(outcomes) <= 8:
        raise ValueError("Task needs 1–8 native physical outcomes")
    for row in outcomes:
        if (
            not isinstance(row, dict)
            or row.get("skill") not in ("reach", "pick", "place", "push")
            or row.get("object") not in objects
        ):
            raise ValueError("Task outcome needs a supported predicate and existing object")
        keys = (
            {"skill", "object", "goal"}
            if row["skill"] in ("place", "push")
            else {"skill", "object"}
        )
        if set(row) != keys or ("goal" in row and row["goal"] not in goals):
            raise ValueError("Task outcome references an unsupported field or goal")
    return copy.deepcopy(outcomes)


def observe_task_outcomes(adapter, result, action, scene):
    """Independent physical goal completion, rather than trusting teacher stage labels."""
    outcomes = adapter.config.kwargs.get("task_outcomes")
    if not outcomes:
        return result
    checks = []
    for row in outcomes:
        valid, detail = adapter.monitor.predicate(
            row,
            scene,
            release_requested=bool(action[-1] < 0) if row["skill"] in ("place", "reach") else True,
        )
        if row["skill"] == "push":
            detail["no_lift"] = adapter.monitor.peak[row["object"]] < 0.05
            valid = valid and detail["no_lift"]
        checks.append(dict(outcome=row, valid=valid, physical=detail))
    adapter.task_streak = adapter.task_streak + 1 if all(row["valid"] for row in checks) else 0
    success = adapter.task_streak >= 5
    if success:
        adapter.ended = True
    return replace(
        result,
        success=success,
        terminated=True if success else result.terminated,
        truncated=False if success else result.truncated,
        diagnostics={
            **result.diagnostics,
            "task": dict(success=success, consecutive_steps=adapter.task_streak, outcomes=checks),
        },
    )
