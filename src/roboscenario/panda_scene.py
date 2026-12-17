"""Program a Panda directly, with a synchronized recording of the entire attempt."""

import numpy as np

from . import panda_physics as panda
from . import vla
from .camera_rig import PandaRig, panda_views


def _seed(value):
    if type(value) is not int or value < 0:
        raise ValueError("Use a nonnegative integer seed")
    return value


def _commands(values):
    raw = np.asarray(values)
    if raw.ndim != 2 or raw.shape[1] != 4 or not len(raw) or raw.dtype.kind not in "iuf":
        raise ValueError("Expected a nonempty path of [x, y, z, grip] controls")
    result = np.array(raw, dtype=np.float64, copy=True)
    if not np.isfinite(result).all() or np.any(np.abs(result[:, 3]) > 20):
        raise ValueError("Use finite controls with at most 20 N per finger")
    return result


def segment(start, end, *, steps, grip, bend=(0, 0, 0)):
    """Smooth Cartesian setpoints including the end, excluding the start.

    bend is the XYZ displacement in metres at the midpoint. The curve has
    zero endpoint velocity. Grip is a signed force per finger in newtons.
    """
    if type(steps) is not int or steps < 1:
        raise ValueError("Expected a positive integer step count")
    pts = np.asarray([start, end, bend], dtype=float)
    if pts.shape != (3, 3) or not np.isfinite(pts).all():
        raise ValueError("Expected finite XYZ positions and bend")
    a, b, delta = pts
    u = (np.arange(1, steps + 1, dtype=float) / steps)[:, None]
    u = u * u * (3 - 2 * u)
    xyz = (1 - u) * a + u * b + (4 * u * (1 - u)) * delta
    return _commands(np.column_stack([xyz, np.full(steps, grip)]))


def _sample(start, pick, place, seed, grip):
    """Sample approach, clearance, lateral route and force, with fixed contact dwells."""
    rng = np.random.default_rng(seed)
    lift = rng.uniform(0.074, 0.101)
    approach = [*rng.uniform(-0.010, 0.010, 2), rng.uniform(0.002, 0.014)]
    bend = [*rng.uniform(-0.017, 0.017, 2), rng.uniform(0.0, 0.009)]
    close = rng.uniform(10, 15) if grip is None else grip
    above = pick + [0, 0, lift]
    across = place + [0, 0, lift]
    release = place + [0, 0, 0.001]
    return np.concatenate(
        [
            segment(start, pick, steps=10, grip=-6, bend=approach),
            segment(pick, pick, steps=6, grip=-6),
            segment(pick, pick, steps=10, grip=close),
            segment(pick, above, steps=8, grip=close),
            segment(above, above, steps=4, grip=close),
            segment(above, across, steps=13, grip=close, bend=bend),
            segment(across, across, steps=4, grip=close),
            segment(across, release, steps=7, grip=close),
            segment(release, release, steps=5, grip=close),
            segment(release, release, steps=11, grip=-7),
            segment(release, across, steps=9, grip=-7),
            segment(across, across, steps=5, grip=-7),
        ]
    )


class _Recording:
    """One live simulator with an immutable history from the learner's perspective."""

    def __init__(self, env, rig, obs, instruction, indices):
        self.env = env
        self.rig = rig
        self.indices = indices
        self.instruction = instruction
        self.first_frame = rig.capture(obs)
        self.history = [{**obs, **self.first_frame}]
        self.actions = []
        self.efforts = []

    def observe(self):
        state = self.history[-1]
        return vla._inputs(state, state["rgb"], self.instruction, self.indices)

    def advance(self, action):
        obs, effort = self.env.advance(action)
        self.history.append({**obs, **self.rig.capture(obs)})
        self.actions.append(action.copy())
        self.efforts.append(effort)

    def trace(self):
        if not self.actions:
            raise ValueError("Run at least one action before reading the trace")
        arrays = {k: np.stack([frame[k] for frame in self.history]) for k in self.history[0]}
        arrays.update(action=np.stack(self.actions), effort=np.stack(self.efforts))
        if any(a.dtype.kind == "f" and not np.isfinite(a).all() for a in arrays.values()):
            raise ValueError("Nonfinite state during rollout")
        return arrays


class PandaScene:
    """A resettable two-package bench. Step the actuators at 25 Hz in world metres."""

    control_hz = panda.CONTROL_HZ
    goals = tuple(panda.CHOICES)

    def __init__(self, *, seed=0, goal="red-blue", size=96, views=None, physics_hz=500):
        if type(physics_hz) is not int or physics_hz not in panda.PHYSICS_HZ:
            raise ValueError(f"Choose a physics rate from {panda.PHYSICS_HZ}")
        if type(size) is not int or not 32 <= size <= 512:
            raise ValueError("Choose a square image size from 32 to 512")
        self.physics_hz = physics_hz
        self.size = size
        self.views = tuple(views) if views is not None else panda_views(size)
        self._env = panda._robot(panda.PAD_MODEL, physics_hz // self.control_hz)
        self.reset(seed=seed, goal=goal)

    @property
    def seed(self):
        return self._seed

    @property
    def goal(self):
        return self._goal

    @property
    def instruction(self):
        return panda.CHOICES[self.goal]

    @property
    def steps(self):
        return len(self._recording.actions)

    def reset(self, *, seed=None, goal=None):
        """Restore the original start, optionally changing the layout or instruction."""
        seed = self.seed if seed is None else _seed(seed)
        goal = self.goal if goal is None else goal
        if goal not in self.goals:
            raise ValueError(f"Choose a goal from {self.goals}")
        self._seed, self._goal = seed, goal
        self._scene = panda.layout(seed, revision=3)
        obs = panda.reset(self._env, self._scene)
        rig = PandaRig(self._env, self._scene["targets"], self.size, self.views)
        indices = {v.name: i for i, v in enumerate(self.views)}
        self._recording = _Recording(self._env, rig, obs, self.instruction, indices)
        return self.observe()

    def observe(self):
        """Detached learner inputs from the current physical state."""
        return self._recording.observe()

    def step(self, action):
        """Apply [target_x_m, target_y_m, target_z_m, closing_force_N] for 40 ms."""
        self._recording.advance(_commands([action])[0])
        return self.observe()

    def follow(self, actions):
        """Validate the complete [steps, 4] path before applying its first command."""
        for action in _commands(actions):
            self._recording.advance(action)
        return self.observe()

    def move_to(self, xyz, *, steps, grip, bend=(0, 0, 0)):
        """Interpolate from the measured tool position. Return the final observation."""
        start = self._recording.history[-1]["tcp"]
        return self.follow(segment(start, xyz, steps=steps, grip=grip, bend=bend))

    def hold(self, *, steps, grip=0):
        """Keep the last target (initial TCP after reset) while changing finger force."""
        point = self._recording.actions[-1][:3] if self.steps else self._recording.history[0]["tcp"]
        return self.follow(segment(point, point, steps=steps, grip=grip))

    def teacher_points(self):
        """Initial package and destination centers. Privileged input for scripted generation."""
        if self.goal == "still":
            raise ValueError("A hold instruction has no package or destination")
        _, item, target = panda.selection(self._scene, self.goal)
        z = self._env.floor + item["half_extents"][2]
        return np.r_[item["xy"], z], np.r_[self._scene["targets"][target], z]

    def sample_path(self, seed, *, grip=None):
        """Return an editable [92,4] teacher path without changing the simulation."""
        _seed(seed)
        start = self._recording.history[0]["tcp"]
        if self.goal == "still":
            return np.tile(np.r_[start, 0.0], (panda.STEPS, 1))
        return _sample(start, *self.teacher_points(), seed, grip)

    def trace(self):
        """Copy all sensor, state, control and evaluation arrays, including the final frame."""
        return self._recording.trace()

    def score(self):
        """Measure what happened, independently of how the path was made."""
        if self.steps < 6:
            raise ValueError("Collect at least six controls to check settling")
        return panda.measure(self.trace(), self._scene, self.goal, self._env.floor)

    def save(self, directory, *, split="train"):
        """Write this attempt as a standalone, replayable VLA dataset."""
        from .panda_paths import _save

        return _save(self, directory, split)
