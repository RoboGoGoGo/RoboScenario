"""CPU joint planning against native rigid contacts, using scratch simulator data.

Plans contain joint references, not object poses. Execution must still use native
actuators and check contacts/outcomes; deformable motion is not predicted here.
"""

import copy
import os
import sys
import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np


class MotionPlanningError(ValueError):
    pass


@dataclass
class JointPath:
    positions: np.ndarray
    algorithm: str
    checked_states: int
    wall_seconds: float


class NativeJointPlanner:
    _rng_seeded = False

    def __init__(
        self,
        model,
        data,
        joints,
        robot_geoms,
        *,
        clearance=0.001,
        resolution=0.01,
        include_flex=False,
    ):
        import mujoco

        self.mj, self.model = mujoco, model
        self.scratch = copy.copy(data)
        self.joints = np.asarray(joints, dtype=int)
        if len(set(self.joints.tolist())) != len(self.joints):
            raise ValueError("List each planned joint once.")
        if not len(self.joints) or any(
            int(model.jnt_type[j])
            not in (int(mujoco.mjtJoint.mjJNT_HINGE), int(mujoco.mjtJoint.mjJNT_SLIDE))
            or not model.jnt_limited[j]
            for j in self.joints
        ):
            raise ValueError("Joint planning requires bounded hinge or slide joints.")
        self.qpos = model.jnt_qposadr[self.joints]
        self.limits = model.jnt_range[self.joints].copy()
        bodies = set(int(model.jnt_bodyid[j]) for j in self.joints)
        moving = np.zeros(model.nbody, dtype=bool)
        influences = [0] * model.nbody
        joint_bits = {int(j): 1 << i for i, j in enumerate(self.joints)}
        for body in range(1, model.nbody):
            moving[body] = body in bodies or moving[model.body_parentid[body]]
            influences[body] = influences[model.body_parentid[body]]
            for j in range(
                model.body_jntadr[body], model.body_jntadr[body] + model.body_jntnum[body]
            ):
                influences[body] |= joint_bits.get(j, 0)
        self.geom_influences = [influences[b] for b in model.geom_bodyid]
        robot_geoms = tuple(int(g) for g in robot_geoms)
        if any(g < 0 or g >= model.ngeom for g in robot_geoms):
            raise ValueError("Choose native robot geometry IDs.")
        self.robot_geoms = {g for g in robot_geoms if moving[model.geom_bodyid[g]]}
        if not self.robot_geoms:
            raise ValueError("The planned joints must move at least one robot collision geom.")
        self.geom_mask = np.zeros(model.ngeom + 1, dtype=bool)
        self.geom_mask[np.asarray(sorted(self.robot_geoms)) + 1] = True
        if not 0 < resolution <= 0.1 or not 0 <= clearance <= 0.02:
            raise ValueError("Choose a valid collision sampling resolution and clearance.")
        self.clearance, self.resolution = clearance, resolution
        self.include_flex = include_flex
        self.checked = 0

    def observe(self, data):
        """Refresh other joints/obstacles before checking a new live command.

        A plan uses one observed scene. A servo that reuses this checker must
        refresh after native motion, especially after opening or closing jaws.
        This does not revalidate paths computed against an earlier observation.
        """
        if data.qpos.shape != self.scratch.qpos.shape:
            raise ValueError("Observe data from the same native model.")
        self.scratch.qpos[:] = data.qpos
        self.scratch.mocap_pos[:] = data.mocap_pos
        self.scratch.mocap_quat[:] = data.mocap_quat
        self.scratch.time = data.time

    def contacts(self, positions):
        q = np.asarray(positions, dtype=float)
        if q.shape != (len(self.joints),) or not np.isfinite(q).all():
            return [dict(reason="invalid joint coordinates")]
        if np.any(q < self.limits[:, 0]) or np.any(q > self.limits[:, 1]):
            return [dict(reason="joint limit")]
        self.scratch.qpos[self.qpos] = q
        self.mj.mj_fwdPosition(self.model, self.scratch)
        self.checked += 1
        result = []
        pairs = self.scratch.contact.geom
        distances = self.scratch.contact.dist
        selected = np.any(self.geom_mask[pairs + 1], axis=1) & (distances < self.clearance)
        if not self.include_flex:
            selected &= np.all(pairs >= 0, axis=1)
        for index in np.flatnonzero(selected):
            geoms = tuple(int(g) for g in pairs[index])
            if (
                all(g >= 0 for g in geoms)
                and self.geom_influences[geoms[0]] == self.geom_influences[geoms[1]]
            ):
                # Unplanned finger joints stay at their observed configuration.
                # Arm motion cannot change contact inside that rigid assembly.
                continue
            # Optionally use the observed flex geometry as a frozen obstacle.
            # This does not predict its later deformation or object motion.
            if any(g < 0 for g in geoms) and not self.include_flex:
                continue
            result.append(
                dict(
                    geoms=[
                        (self.model.geom(g).name or f"geom {g}")
                        if g >= 0
                        else "observed flex surface"
                        for g in geoms
                    ],
                    distance_m=float(distances[index]),
                )
            )
        return result

    def valid(self, positions):
        return not self.contacts(positions)

    def dense(self, positions):
        result = [np.asarray(positions[0], dtype=float)]
        for start, end in zip(positions[:-1], positions[1:]):
            n = max(1, int(np.ceil(np.linalg.norm(np.asarray(end) - start) / self.resolution)))
            for weight in np.linspace(0, 1, n + 1)[1:]:
                q = np.asarray(start) * (1 - weight) + np.asarray(end) * weight
                if not self.valid(q):
                    raise MotionPlanningError(
                        "The sampled joint path crosses a native rigid contact."
                    )
                result.append(q)
        return np.asarray(result)

    def plan(self, start, goal, *, seconds=3, seed=37):
        if not 0 < seconds <= 30:
            raise ValueError("Choose a planning budget between zero and thirty seconds.")
        started = time.monotonic()
        checked_before = self.checked
        for label, q in (("Start", start), ("Goal", goal)):
            hits = self.contacts(q)
            if hits:
                raise MotionPlanningError(f"{label} configuration is blocked: {hits[:3]}")
        try:
            positions = self.dense([start, goal])
            return JointPath(
                positions,
                "linear with native collision checks",
                self.checked - checked_before,
                time.monotonic() - started,
            )
        except MotionPlanningError:
            pass
        library = Path(
            os.environ.get(
                "ROBOSCENARIO_MOTION_LIB",
                str(Path(__file__).resolve().parents[2] / "runs/motion-planner/lib"),
            )
        )
        if library.is_dir() and str(library) not in sys.path:
            sys.path.append(str(library))
        try:
            from ompl import base as ob
            from ompl import geometric as og
            from ompl import util as ou
        except ImportError as exc:
            raise MotionPlanningError(
                "Install the optional motion profile with scripts/prepare-motion-planner.sh."
            ) from exc
        if version("ompl") != "2.0.1":
            raise MotionPlanningError("The qualified motion profile requires ompl==2.0.1.")
        ou.setLogLevel(ou.LOG_NONE)  # Native workers reserve stdout for their JSON protocol.
        if not NativeJointPlanner._rng_seeded:
            ou.RNG.setSeed(seed)
            NativeJointPlanner._rng_seeded = True
        space = ob.RealVectorStateSpace(len(self.joints))
        bounds = ob.RealVectorBounds(len(self.joints))
        for i, (low, high) in enumerate(self.limits):
            bounds.setLow(i, float(low))
            bounds.setHigh(i, float(high))
        space.setBounds(bounds)
        setup = og.SimpleSetup(space)
        setup.setStateValidityChecker(
            lambda state: self.valid([state[i] for i in range(len(self.joints))])
        )
        info = setup.getSpaceInformation()
        info.setStateValidityCheckingResolution(self.resolution / space.getMaximumExtent())
        first, last = space.allocState(), space.allocState()
        for i in range(len(self.joints)):
            first[i], last[i] = float(start[i]), float(goal[i])
        setup.setStartAndGoalStates(first, last)
        planner = og.RRTConnect(info)
        planner.setRange(0.3)
        setup.setPlanner(planner)
        setup.solve(seconds)
        if not setup.getProblemDefinition().hasExactSolution():
            setup.clear()
            raise MotionPlanningError(
                "No exact native-collision-free joint path was found within the planning budget."
            )
        setup.simplifySolution(min(0.1, seconds / 10))
        path = setup.getSolutionPath()
        sparse = [
            [path.getState(i)[j] for j in range(len(self.joints))]
            for i in range(path.getStateCount())
        ]
        positions = self.dense(sparse)
        setup.clear()
        return JointPath(
            positions,
            "OMPL 2.0.1 RRTConnect with native collision checks",
            self.checked - checked_before,
            time.monotonic() - started,
        )
