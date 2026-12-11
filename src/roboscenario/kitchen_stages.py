"""Compact teacher-only labels aligned with the recorded action timeline."""

import re

STAGE = re.compile(r"[a-z][a-z0-9_-]{0,63}")


def verify_stages(payload, *, task, archive_sha256, steps):
    if (payload.get("schema") != "roboscenario-teacher-stages-v1" or payload.get("task") != task
            or payload.get("archive_sha256") != archive_sha256 or payload.get("action_steps") != steps):
        raise ValueError("Teacher stages do not match the recorded episode")
    segments = payload["segments"]
    cursor, previous = 0, None
    for segment in segments:
        label, first, stop = (segment[key] for key in ("stage", "first_action", "stop_action"))
        if (not isinstance(label, str) or not STAGE.fullmatch(label) or label == previous
                or type(first) is not int or type(stop) is not int or not cursor == first < stop <= steps):
            raise ValueError("Teacher stages must form an ordered partition of actions")
        cursor, previous = stop, label
    if not steps or cursor != steps:
        raise ValueError("Teacher stages must cover exactly the recorded actions")
    return segments


class StageTrace:
    def __init__(self):
        self.steps = 0
        self.segments = []

    def append(self, stage):
        if not isinstance(stage, str) or not STAGE.fullmatch(stage):
            raise ValueError("Teacher stage recording needs an explicit phase identifier")
        if not self.segments or self.segments[-1]["stage"] != stage:
            self.segments.append({"stage": stage, "first_action": self.steps, "stop_action": self.steps})
        self.steps += 1
        self.segments[-1]["stop_action"] = self.steps

    def receipt(self, *, archive_sha256, task, steps):
        if not steps or self.steps != steps:
            raise ValueError("Teacher stages must cover exactly the recorded actions")
        return {"schema": "roboscenario-teacher-stages-v1", "archive_sha256": archive_sha256,
                "task": task, "action_steps": steps, "segments": self.segments,
                "scope": "Privileged teacher state before its action; not a policy input"}
