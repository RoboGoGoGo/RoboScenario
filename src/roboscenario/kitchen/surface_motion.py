"""Measure held tool motion and physical contact on horizontal work surfaces."""

from dataclasses import dataclass
from math import cos, sin, tau

import numpy as np

from .outcomes import _first


def tray_offset(goal, variant):
    # The wider counter stroke needs extra clearance at the tray end.
    return ((0.222, 0.218, 0.215) if goal == "work_strip" else (0.215, 0.208, 0.199))[variant]


def lanes(width, radius, *, across=False):
    knots = []
    for i, x in enumerate((-width, 0, width)):
        for side in (-1, 1):
            y = (-1) ** i * radius * side
            u, v = (y, x) if across else (x, y)
            knots.append((u, v, 250 if side > 0 else 150))
    return knots


def loop(radius, offset=0):
    return [
        (
            offset + radius * cos(j * tau / 16),
            radius * sin(j * tau / 16),
            825 if j == 16 else 0 if j else 175,
        )
        for j in range(17)
    ]


def pattern(name):
    if name == "butter_loaf_pan":
        return lanes(0.044, 0.086)
    if name == "brush_strudel":
        return [
            (x * (-1) ** i, y, t)
            for i, y in enumerate((-0.073, -0.024, 0.024, 0.073))
            for x, t in ((-0.041, 150), (0.041, 225))
        ]
    if name == "smooth_frosting":
        return [
            (
                j * 0.00175 * cos(j * tau / 20),
                j * 0.00175 * sin(j * tau / 20),
                1350 if j == 40 else 0,
            )
            for j in range(41)
        ]
    if name == "scrub_board":
        return lanes(0.047, 0.068, across=True)
    if name == "wipe_dining_table":
        return lanes(0.048, 0.078)
    if name == "scour_baking_sheet":
        return [
            (x, y, 275)
            for x, y in (
                (-0.065, -0.070),
                (0.065, -0.070),
                (0.065, 0.070),
                (-0.065, 0.070),
                (-0.065, -0.070),
            )
        ]
    if name == "polish_platter":
        return loop(0.057) + [(0, 0, 175), (0.032, 0, 150), (-0.032, 0, 175)]
    if name == "dry_serving_tray":
        return [
            (-0.067, -0.044, 150),
            (0.067, -0.044, 250),
            (0.067, 0.044, 150),
            (-0.067, 0.044, 250),
            (-0.045, 0.066, 150),
            (-0.045, -0.066, 250),
            (0.045, -0.066, 175),
            (0.045, 0.066, 250),
        ]
    if name == "clean_coffee_mat":
        return loop(0.025, -0.060) + loop(0.025, 0.060)
    if name == "wipe_counter":
        return [
            (-0.078, -0.025, 150),
            (0.078, -0.025, 400),
            (0.078, 0.030, 150),
            (-0.078, 0.030, 400),
        ]
    if name == "buff_butcher_block":
        return [
            (x, y, t)
            for x in (-0.049, 0, 0.049)
            for y, t in ((-0.067, 150), (0.067, 225), (-0.067, 225))
        ]
    raise ValueError(name)


@dataclass(frozen=True)
class Stroke:
    name: str
    center: np.ndarray
    rotation: np.ndarray
    side: int

    def route(self):
        knots = pattern(self.name)
        x, y, _ = knots[0]

        def at(z):
            return self.center + self.rotation @ [x * self.side, y, z]

        yield at(0.110), 325
        yield at(-0.00095), 425
        for x, y, t in knots[1:]:
            yield at(-0.00095), t
        yield at(0.110), 375
        yield at(0.110), 75

    def local(self, root):
        p = (root - self.center) @ self.rotation
        p[:, 0] *= self.side
        return p

    def measure_contact(self, root, held, force, start):
        p = self.local(root)
        down = (np.abs(p[:, 2]) < 0.0016) & held & (force > 0.04)
        reached = self.checkpoints(p, down, start)
        if not reached:
            return
        first, end = reached[0], reached[-1]
        up = _first(held & (p[:, 2] > 0.095), after=end, window=50)
        span = slice(first, end + 1)
        if up is None or not held[start : up + 1].all() or not self.sustained(down[span]):
            return
        return dict(
            ticks=[first, end, up],
            contact_fraction=float(down[span].mean()),
            contact_n=float(force[span].mean()),
            checkpoints=reached,
            travel_m=float(np.linalg.norm(np.diff(p[span, :2], axis=0), axis=1).sum()),
        )

    def checkpoints(self, p, down, start):
        # Require the ordered ends of each stroke and the quadrants of arcs.
        reached = []
        for i, (x, y, t) in enumerate(pattern(self.name)):
            if t == 0 and i % 4:
                continue
            ok = (np.hypot(p[:, 0] - x, p[:, 1] - y) < 0.014) & down
            tick = _first(ok, after=start, window=4)
            if tick is None:
                return
            reached.append(tick)
            start = tick + 1
        return reached

    @staticmethod
    def sustained(down):
        return (
            len(down) >= 550
            and down.mean() > 0.85
            and not np.lib.stride_tricks.sliding_window_view(~down, 25).all(axis=1).any()
        )


def verify_surface(replay, root, evidence):
    """Reconstruct the surface in the episode's frame and check the recorded path."""
    from .activities import ACTIVITIES

    name = replay["task"]
    job = ACTIVITIES[name]
    fixture = {i["name"]: np.asarray(i["pose"]).reshape(3, 4) for i in replay["instances"]}
    side = 1 if replay["seed"] % 2 else -1
    rot = fixture["mobile_panda"][:, :3]
    if job.site == "baking":
        from .bakery import CAKE_HEIGHTS

        center = fixture[job.goal][:, 3] + [0, 0, CAKE_HEIGHTS[job.goal]]
    elif job.goal in {"dining_place", "work_strip"}:
        center = fixture["drying_tray"][:, 3] + rot[:, 0] * side * tray_offset(
            job.goal, replay["seed"] % 3
        )
    else:
        frame = fixture[job.goal]
        h = {"round_platter": 0.006 * 2.04, "cutting_board": 0.013, "butcher_block": 0.028}.get(
            job.goal, 0.006
        )
        center = frame[:, 3] + [0, 0, h]
    op = Stroke(name, center, rot, side)
    p = op.local(root)
    first, end, up = evidence["ticks"]
    region = p[first : end + 1]
    actual = np.linalg.norm(np.diff(region[:, :2], axis=0), axis=1).sum()
    waypoints = evidence["checkpoints"]
    targets = [(x, y) for i, (x, y, t) in enumerate(pattern(name)) if t or not i % 4]
    if not (
        waypoints[0] == first
        and waypoints[-1] == end
        and up >= end + 50
        and np.all(np.diff(waypoints) > 0)
        and len(waypoints) == len(targets)
        and np.max(np.linalg.norm(p[waypoints, :2] - targets, axis=1)) < 0.0142
        and op.sustained(np.abs(region[:, 2]) < 0.0017)
        and p[up - 49 : up + 1, 2].min() > 0.094
        and 0.85 < evidence["contact_fraction"] <= 1
        and evidence["contact_n"] > 0.034
        and abs(actual - evidence["travel_m"]) < 0.002
        and actual > 0.25
    ):
        raise ValueError("Incomplete surface contact or wiping path")
