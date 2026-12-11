"""Incremental bounded force control for named native room fixtures."""

import math


class FixtureDrives:
    def __init__(self, room):
        self.room = room
        self.goals = {}

    def start(self, key, opened):
        room = self.room
        if (
            type(opened) is not bool
            or key not in room.fixtures
            or not room.fixtures[key].get("joint")
        ):
            raise ValueError("Choose an articulated fixture and an open/close target.")
        spec = room.fixtures[key]
        joint = room.model.joint(spec["joint"])
        q, dof = int(joint.qposadr[0]), int(joint.dofadr[0])
        slide = int(joint.type[0]) == int(room.mj.mjtJoint.mjJNT_SLIDE)
        drive = spec.get("manual_drive") or dict(
            kp=600.0 if slide else 90.0,
            kd=60.0 if slide else 18.0,
            force=60.0 if slide else 12.0,
            speed=0.08 if slide else 0.5,
        )
        target = float(joint.range[1]) * 0.97 if opened else 0.0
        start = float(room.data.qpos[q])
        self.goals[key] = dict(
            q=q,
            dof=dof,
            slide=slide,
            target=target,
            setpoint=start,
            drive=dict(drive),
            remaining=math.ceil(
                (abs(target - start) / drive["speed"] + 3) / room.model.opt.timestep
            ),
        )
        room.message = spec["name"] + (" opening…" if opened else " closing…")

    def before_step(self):
        room = self.room
        for key, goal in list(self.goals.items()):
            q, dof = goal["q"], goal["dof"]
            drive = goal["drive"]
            step = drive["speed"] * room.model.opt.timestep
            goal["setpoint"] += float(room.np.clip(goal["target"] - goal["setpoint"], -step, step))
            goal["remaining"] -= 1
            reached = (
                abs(goal["target"] - room.data.qpos[q]) < (0.0025 if goal["slide"] else 0.012)
                and abs(room.data.qvel[dof]) < 0.01
            )
            if reached or goal["remaining"] <= 0:
                room.data.qfrc_applied[dof] = 0
                del self.goals[key]
                room.message = (
                    room.fixtures[key]["name"] + " reached its target."
                    if reached
                    else "The fixture stopped before reaching its target. Clear the opening and try again."
                )
            else:
                room.data.qfrc_applied[dof] = room.np.clip(
                    drive["kp"] * (goal["setpoint"] - room.data.qpos[q])
                    - drive["kd"] * room.data.qvel[dof],
                    -drive["force"],
                    drive["force"],
                )

    def cancel(self):
        for goal in self.goals.values():
            self.room.data.qfrc_applied[goal["dof"]] = 0
        self.goals.clear()
