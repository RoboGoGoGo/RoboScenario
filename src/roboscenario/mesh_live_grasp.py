"""Incremental live grasp using native scan geometry and physical feedback."""

import threading
from types import SimpleNamespace

import mujoco
import numpy as np

from .household_ik import rotation_error
from .native_mesh_grasp import NativeMeshGrasp


class MeshLiveGrasp:
    def __init__(self, view, asset):
        self.asset = asset
        self.status, self.stage = "planning", "planning"
        self.message = "Checking the scanned toy and a clear arm path."
        self.age, self.lost = 0, 0
        self.controller = NativeMeshGrasp(view.env, target=asset)
        snapshot = mujoco.MjData(view.model)
        snapshot.qpos[:] = view.data.qpos
        snapshot.qvel[:] = view.data.qvel
        mujoco.mj_forward(view.model, snapshot)
        self.baseline = float(snapshot.xipos[self.controller.body, 2])
        self.snapshot_env = SimpleNamespace(
            sim=SimpleNamespace(
                model=SimpleNamespace(_model=view.model), data=SimpleNamespace(_data=snapshot)
            ),
            robots=view.env.robots,
        )
        self.thread = threading.Thread(target=self.plan, args=(view,), daemon=True)

    @property
    def busy(self):
        return self.status in ("planning", "running")

    def plan(self, view):
        try:
            planner = NativeMeshGrasp(self.snapshot_env, target=self.asset)
            candidate, orientation, goals = planner.plan()
            start, paths = planner.data.qpos[planner.qids].copy(), []
            for goal in goals:
                paths.append(planner.checker.plan(start, goal, seconds=2).positions)
                start = goal
            with view.lock:
                if view.grasp_action is not self or not self.busy or view.stop_event.is_set():
                    return
                self.paths, self.orientation, self.candidate = paths, orientation, candidate
                self.path_index, self.point_index = 0, 0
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
        controller = self.controller
        self.message = {
            "approach": "Approaching the scanned toy.",
            "insert": "Aligning with its physical contact surfaces.",
            "close": "Closing both fingers.",
            "lift": "Lifting while tracking the toy's actual height.",
            "settle": "Checking the unsupported hold.",
        }[self.stage]
        if self.stage in ("approach", "insert"):
            path = self.paths[self.path_index]
            goal = path[min(self.point_index, len(path) - 1)]
            view.step_controls(goal, -1, (0, 0, 0), absolute=True)
            self.point_index += 1
            if self.point_index >= len(path) + 25:
                if np.max(abs(view.data.qpos[view.qids] - path[-1])) > 0.03:
                    raise ValueError("The arm did not track the checked path.")
                self.path_index += 1
                self.point_index = 0
                self.stage = "insert" if self.stage == "approach" else "close"
                self.age = 0
            return
        if self.stage == "close":
            view.step_controls(self.paths[-1][-1], 1, (0, 0, 0), absolute=True)
            self.age += 1
            if self.age >= 40:
                if not all(controller.evidence()["pads"]):
                    raise ValueError("Both fingers did not contact the scanned toy.")
                self.start = view.data.site_xpos[controller.site].copy()
                self.reference = view.data.qpos[view.qids].copy()
                self.requested = 0.20
                self.age, self.stage = 0, "lift"
            return
        if self.stage == "lift":
            target = self.start + [0, 0, self.requested * min(1, (self.age + 1) / 90)]
            solved = controller.pose(target, self.orientation)
            if solved["position_error_m"] >= 0.004 or solved["orientation_error_rad"] >= 0.03:
                raise ValueError("The lift is outside the arm's reachable pose.")
            self.reference += np.clip(solved["joints_rad"] - self.reference, -0.015, 0.015)
            view.step_controls(self.reference, 1, (0, 0, 0), absolute=True)
            self.age += 1
            evidence = controller.evidence()
            self.lost = 0 if all(evidence["pads"]) else self.lost + 1
            if self.lost > 10:
                raise ValueError("The scanned toy slipped from the fingers.")
            error = np.linalg.norm(target - view.data.site_xpos[controller.site])
            angle = np.linalg.norm(
                rotation_error(self.orientation, view.data.site_xmat[controller.site].reshape(3, 3))
            )
            if self.age >= 90 and error < 0.003 and angle < 0.03:
                if evidence["height_m"] - self.baseline >= 0.18:
                    self.age, self.stage = 0, "settle"
                else:
                    self.requested += 0.05
                    if self.requested > 0.451:
                        raise ValueError("The toy did not clear the physical lift target.")
            if self.stage == "lift" and self.age >= 400:
                raise ValueError("The arm did not finish the observed lift.")
            return
        view.step_controls(self.reference, 1, (0, 0, 0), absolute=True)
        evidence = controller.evidence()
        if not (
            all(evidence["pads"])
            and not evidence["external_supports"]
            and evidence["height_m"] - self.baseline > 0.15
        ):
            raise ValueError("The physical unsupported hold was lost.")
        self.age += 1
        if self.age >= 45:
            self.status = "complete"
            self.message = "Scanned toy held. Move the arm or open the fingers to release."

    def describe(self, view):
        evidence = self.controller.evidence()
        grasped = all(evidence["pads"])
        return dict(
            asset=self.asset,
            status=self.status,
            stage=self.stage,
            message="Toy released. Drive near a toy to grasp again."
            if self.status == "complete" and not grasped
            else self.message,
            grasped=grasped,
            lift_m=evidence["height_m"] - self.baseline,
            externally_supported=bool(evidence["external_supports"]),
            lifted=grasped
            and not evidence["external_supports"]
            and evidence["height_m"] - self.baseline > 0.15,
        )
