"""Unrecorded grasp helper for the current live scene, using native actuators."""

import threading
from types import SimpleNamespace

GRASP_TOYS = ("toy-car", "toy-train", "building-block", "play-ball", "robot-toy", "teddy")


class LiveGrasp:
    def __init__(self, view, asset):
        import mujoco

        from .household_cleanup import ChestMeasurements, CleanupController

        self.asset = asset
        self.status, self.stage = "planning", "planning"
        self.message = "Planning a grasp in this scene."
        self.age, self.lost = 0, 0
        self.controller = CleanupController(view.env)
        self.controller.asset = asset
        view.env.household = ChestMeasurements(view.env, asset)
        # Plan against a private native state, without holding up the cameras.
        snapshot = mujoco.MjData(view.model)
        snapshot.qpos[:] = view.data.qpos
        snapshot.qvel[:] = view.data.qvel
        mujoco.mj_forward(view.model, snapshot)
        self.snapshot_env = SimpleNamespace(
            sim=SimpleNamespace(
                model=SimpleNamespace(_model=view.model), data=SimpleNamespace(_data=snapshot)
            ),
            robots=view.env.robots,
        )
        self.snapshot_env.household = ChestMeasurements(self.snapshot_env, asset)
        self.thread = threading.Thread(target=self.plan, args=(view,), daemon=True)

    @property
    def busy(self):
        return self.status in ("planning", "running")

    def plan(self, view):
        import numpy as np

        from .household_cleanup import CleanupController
        from .household_ik import solve_pose

        try:
            controller = CleanupController(self.snapshot_env)
            controller.asset = self.asset
            plan = controller.pick_plan(controller.data.qpos.copy())
            if plan is None:
                raise ValueError("Move the rover closer to the toy and try again.")
            # A short lift is sufficient for an interactive pickup.
            approach, insert, _ = plan["plans"]
            source = controller.data.qpos.copy()
            source[controller.qids] = insert["joints_rad"]
            import mujoco

            scratch = mujoco.MjData(controller.model)
            scratch.qpos[:] = source
            mujoco.mj_forward(controller.model, scratch)
            lift = solve_pose(
                controller.model,
                source,
                controller.qids,
                controller.dofs,
                controller.limits,
                controller.site,
                scratch.site_xpos[controller.site] + [0, 0, 0.20],
                np.asarray(plan["rotation"]),
                iterations=500,
            )
            if lift["position_error_m"] > 0.006 or lift["orientation_error_rad"] > 0.05:
                raise ValueError("No reachable lift. Move the rover closer to the toy.")
            with view.lock:
                if view.grasp_action is not self or not self.busy or view.stop_event.is_set():
                    return
                self.goals = dict(
                    approach=approach["joints_rad"],
                    insert=insert["joints_rad"],
                    close=insert["joints_rad"],
                    lift=lift["joints_rad"],
                    settle=lift["joints_rad"],
                )
                self.status, self.stage = "running", "approach"
        except Exception as exc:
            with view.lock:
                if self.busy:
                    self.fail(str(exc))

    def fail(self, reason):
        self.status = "failed"
        self.message = "Grasp stopped: " + reason

    def cancel(self):
        if self.busy:
            self.status = "cancelled"
            self.message = "Grasp cancelled. Manual controls are available."

    def tick(self, view):
        import numpy as np

        goal = self.goals[self.stage]
        grip = 1.0 if self.stage in ("close", "lift", "settle") else -1.0
        if self.age == 0 and self.stage in ("approach", "insert", "lift"):
            valid, _ = self.controller.sweep(goal, held=self.stage == "lift")
            if not valid:
                raise ValueError("Arm path is obstructed. Reposition the rover and try again.")
        self.message = {
            "approach": "Approaching the toy.",
            "insert": "Aligning the fingers.",
            "close": "Closing the fingers around the toy.",
            "lift": "Lifting the toy.",
            "settle": "Checking the grip and lift.",
        }[self.stage]
        view.step_controls(goal, grip, (0.0, 0.0, 0.0))
        self.age += 1
        evidence = view.env.household.evidence()
        grasped = all(evidence["gripper_contacts"])
        if self.stage in ("lift", "settle"):
            self.lost = 0 if grasped else self.lost + 1
            if self.lost > 10:
                raise ValueError("The toy slipped from the fingers. Reposition and try again.")
        if self.stage == "close":
            reached = self.age >= 30
            if reached and not grasped:
                raise ValueError("Both fingers did not contact the toy. Reposition and try again.")
        elif self.stage == "settle":
            reached = self.age >= 20
            if reached:
                if not (
                    grasped and view.env.household.ever_lifted and not evidence["external_support"]
                ):
                    raise ValueError("A stable grasp and unsupported lift was not measured.")
                self.status = "complete"
                self.message = (
                    "Toy grasped and lifted. Drive or move the arm; open the gripper to release."
                )
                return
        else:
            reached = (
                self.age >= 25 and np.max(abs(np.asarray(goal) - view.data.qpos[view.qids])) < 0.025
            )
        if reached:
            self.stage = {
                "approach": "insert",
                "insert": "close",
                "close": "lift",
                "lift": "settle",
            }[self.stage]
            self.age = 0
        elif self.age >= 400:
            raise ValueError(
                "The arm could not reach its grasp waypoint. Reposition and try again."
            )

    def describe(self, view):
        evidence = view.env.household.evidence()
        grasped = all(evidence["gripper_contacts"])
        return dict(
            asset=self.asset,
            status=self.status,
            stage=self.stage,
            message="Toy released. Drive near a toy to grasp again."
            if self.status == "complete" and not grasped
            else self.message,
            grasped=grasped,
            lift_m=float(evidence["position_m"][2] - view.env.household.start_position[2]),
            externally_supported=bool(evidence["external_support"]),
            lifted=bool(view.env.household.ever_lifted),
        )
