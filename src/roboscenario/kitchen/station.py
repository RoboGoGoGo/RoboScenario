"""Park the layout's mobile manipulator at its coffee station for contact trials."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from robophysics.arm import dynamics

from ..asset_arm import mount_tree
from ..sensor_rig import start_group

DT = 0.004
ROOMS = ("home_kitchen", "galley_kitchen", "corner_kitchen")
TASKS = {
    "lift": "Lift the cortado mug and keep it raised.",
    "place": "Move the cortado mug across the counter and set it down in front of the coffee grinder.",
    "hold": "Keep the arm still and leave the mug on the counter.",
}
ITEM = "cortado_mug"


def _adjust(rig, pose, offset):
    """Solve a small lateral change in the wrist position at fixed orientation."""
    q = dict(pose)
    axes = [j.name for j in rig.joints if j.kind == "revolute" and j.parent != "base"]

    def wrist(values):
        return rig.site_frames(values)["wrist"][:3].ravel()

    target = wrist(q).copy()
    target[3] += offset
    for _ in range(6):
        current = wrist(q)
        if np.linalg.norm(target - current) < 1e-8:
            return q
        jac = np.stack(
            [(wrist({**q, k: q.get(k, 0) + 1e-6}) - current) / 1e-6 for k in axes], axis=1
        )
        delta = np.linalg.lstsq(jac, target - current, rcond=1e-5)[0]
        for k, d in zip(axes, delta, strict=True):
            q[k] = float(q.get(k, 0) + d)
    raise ValueError("Mug outside wrist adjustment range")


class Station:
    """The complete room is visible. The solver couples the robot, mug and supporting cabinet."""

    def __init__(self, seed, task, room="home_kitchen"):
        if type(seed) is not int or not 0 <= seed < 2**32 or room not in ROOMS or task not in TASKS:
            raise ValueError("Expected a uint32 seed, catalog kitchen and supported task")
        self.seed, self.task, self.room = seed, task, room
        self.instruction = TASKS[task]
        (model,) = ra.environment_info(room)["robots"]
        layout = {p.name: p for p in ra.place_environment(room)}
        self.layout_hash = start_group(layout.values())
        (park,) = [p for p in layout.values() if p.asset.name == model]
        rig = ra.robots.load_robot(model)
        if park.asset != ra.load(model, fidelity="L1"):
            raise ValueError("Unexpected robot geometry")
        rig = replace(rig, asset=park.asset)
        # Align the parked axle to the authored pick sites. Driving is outside the trial.
        mug = layout[ITEM]
        sites = mug.interaction_points()
        grip = rig.interaction_points(rig.poses["grasp"])
        shift = sites["left_side"] - (park.root @ np.r_[grip["left_contact"], 1])[:3]
        self.approach = float(-shift @ park.root[:3, 1])
        base = ra.robots.drive(park, *ra.robots.wheel_angles(park.asset, self.approach))
        layout[base.name] = base
        self.arm = mount_tree(base, rig, parked=True)
        self.model = self.arm.physics
        rng = np.random.default_rng(seed)
        dx = float(rng.uniform(-0.025, 0.025))
        mug = replace(mug, center=tuple(mug.center + base.root[:3, 0] * dx))
        layout[ITEM] = mug
        self.places = tuple(layout.values())
        (support,) = [
            p
            for p in self.places
            if p.asset.name == "cabinet"
            and np.all(p.bounds[0, :2] <= mug.bounds[0, :2])
            and np.all(p.bounds[1, :2] >= mug.bounds[1, :2])
            and abs(p.bounds[1, 2] - mug.bounds[0, 2]) < 1e-8
        ]
        self.support = support.name
        pose = _adjust(rig, rig.poses["grasp"], dx)
        for side in ("left", "right"):
            if not np.allclose(
                self.arm.points(pose)[side + "_contact"],
                mug.interaction_points()[side + "_side"],
                atol=1e-7,
            ):
                raise ValueError("Finger sites do not match the placed mug")
        # Cabinet-local destination, 85 mm behind the front edge and 160 mm
        # left of the centerline. Score independently of the arm's release pose.
        destination = support.root @ [-0.16, -0.205, 0.90, 1.0]
        self.goal = destination[:3] - mug.root[:3, 3]
        self.jaws = [self.model.joint_names.index(k) for k in ("finger_joint1", "finger_joint2")]
        self.start = self.arm.coordinates("lift")
        self.start[self.jaws] = 0
        self.start[self.model.joint_names.index("torso")] += rng.uniform(-0.015, 0.015)
        session = self.arm.connect(
            [base, support, mug],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
        )
        self.world = session.world
        self.initial = self.world.state_dict()
        self.contact_parts = session.contact_parts
        self.moves = []

        def move(q, n, closed):
            target = self.arm.coordinates(q)
            if not closed:
                target[self.jaws] = 0
            self.moves.append((target, n, closed))

        move(pose, 200, False)
        move(pose, 75, True)
        raised = _adjust(rig, rig.poses["lift"], dx)
        move(raised, 200, True)
        move(raised, 50, True)
        if task == "place":
            move("carry", 175, True)
            move("lower", 175, True)
            move("serve", 200, True)
            move("serve", 75, False)
            move("lower", 200, False)
            move("lower", 50, False)
        self.steps = sum(n for _, n, _ in self.moves)

    def teacher(self, grip_n, stationary=False):
        start = self.start
        for end, n, grasp in (
            [(start, self.steps, False)] if stationary or self.task == "hold" else self.moves
        ):
            for i in range(1, n + 1):
                u = i / n
                ref = start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))
                rate = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT))
                state = self.world.observe()
                q, v = state["arm.q"], state["arm.v"]
                mass, bias, *_ = dynamics(self.model.arm, q, v)
                effort = bias + mass @ (85**2 * (ref - q) + 170 * (rate - v))
                if grasp:
                    effort[self.jaws] = [-grip_n, grip_n]
                yield np.clip(effort, -self.model.effort, self.model.effort)
            start = end
