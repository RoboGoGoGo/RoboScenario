"""Utensil paths in the pan frame and independent checks on recorded tip motion."""

from dataclasses import dataclass
from math import cos, sin, tau

import numpy as np

from .outcomes import _first


def pattern(name):
    # Consecutive interpolation knots run as one motion until a duration
    # is specified. A stop is appropriate only when reversing or pressing.
    if name == "mash_potatoes":
        return [
            (x, 0, z, t)
            for x in (-0.041, 0, 0.041)
            for z, t in ((0.044, 150), (0.014, 125), (0.044, 125))
        ]
    if name == "oil_griddle":
        return [
            (x, y * (-1) ** i, 0.0117, t)
            for i, x in enumerate((-0.039, 0, 0.039))
            for y, t in ((-0.059, 125), (0.059, 250))
        ]
    if name == "fold_polenta":
        return [
            (x * side, y, z, t)
            for side in (-1, 1)
            for x, y, z, t in (
                (0.054, 0, 0.035, 150),
                (0.048, 0.016, 0.017, 0),
                (0.019, 0.012, 0.02, 0),
                (0, 0, 0.043, 250),
            )
        ]
    result = []
    loops = 1 if name == "scrape_sauce" else 2
    for i in range(loops * 20 + 1):
        u = i * tau / 20
        if name == "stir_soup":
            x, y = 0.045 * cos(u), 0.045 * sin(u)
        elif name == "whisk_custard":
            x, y = 0.048 * cos(u), 0.037 * sin(2 * u)
        elif name == "scrape_sauce":
            x, y = 0.068 * cos(u), 0.068 * sin(u)
        else:
            raise ValueError(name)
        result.append(
            (
                x,
                y,
                0.024,
                (875 if name == "scrape_sauce" else 1575 if name == "whisk_custard" else 1275)
                if i == loops * 20
                else 0,
            )
        )
    return result


def motion_end(name, p):
    """Measure sweeps and changes of direction below the food surface."""
    x, y, z = p.T
    if name in {"stir_soup", "scrape_sauce"}:
        radius = np.hypot(x, y)
        angle = np.unwrap(np.arctan2(y, x))
        outer = name == "scrape_sauce"
        need = tau * (0.97 if outer else 1.97)
        if radius.min() < (0.057 if outer else 0.033):
            return
        ends = np.flatnonzero(abs(angle - angle[0]) >= need)
        if len(ends):
            return int(ends[0])
        return
    if name == "whisk_custard":
        masks = []
        for _ in range(2):
            masks.extend(
                [
                    (x > 0.021) & (y > 0.020),
                    (x < -0.021) & (y < -0.020),
                    x < -0.043,
                    (x < -0.021) & (y > 0.020),
                    (x > 0.021) & (y < -0.020),
                    x > 0.043,
                ]
            )
    elif name == "oil_griddle":
        masks = []
        for i, xx in enumerate((-0.039, 0, 0.039)):
            masks.extend((abs(x - xx) < 0.012) & (y * side * (-1) ** i > 0.043) for side in (-1, 1))
    elif name == "mash_potatoes":
        masks = []
        for xx in (-0.041, 0, 0.041):
            masks.extend(((abs(x - xx) < 0.012) & (z < 0.022), (abs(x - xx) < 0.012) & (z > 0.035)))
    elif name == "fold_polenta":
        masks = []
        for side in (-1, 1):
            masks.extend(
                [x * side > 0.043, (x * side > 0.021) & (z < 0.026), (abs(x) < 0.012) & (z > 0.034)]
            )
    else:
        raise ValueError(name)
    end = 0
    for mask in masks:
        end = _first(mask, after=end, window=6)
        if end is None:
            return
    return end


@dataclass(frozen=True)
class HobMotion:
    name: str
    center: np.ndarray
    rotation: np.ndarray
    fill: float
    side: int

    def route(self):
        knots = pattern(self.name)
        start = np.array(knots[0][:3])
        start[0] *= self.side
        top = start.copy()
        top[2] = 0.121
        yield self.center + self.rotation @ top, 275
        yield self.center + self.rotation @ start, 375
        for x, y, z, t in knots[1:]:
            yield self.center + self.rotation @ [self.side * x, y, z], t
        yield self.center + self.rotation @ [self.side * x, y, 0.121], 325
        yield self.center + self.rotation @ [self.side * x, y, 0.121], 100

    def measure(self, root, held, start):
        p = (root - self.center) @ self.rotation
        p[:, 0] *= self.side
        radial = np.linalg.norm(p[:, :2], axis=1)
        inside = (radial < 0.079) & (p[:, 2] < self.fill - 0.0006) & (p[:, 2] > 0.007) & held
        first = _first(inside, after=start, window=10)
        if first is None:
            return
        stops = np.flatnonzero(~inside[first:])
        if not len(stops) or stops[0] < 450:
            return
        stroke = p[first : first + stops[0]]
        end = motion_end(self.name, stroke)
        if end is None:
            return
        raised = _first(held & (p[:, 2] > 0.106) & (radial < 0.085), after=first + end, window=75)
        if raised is None or not held[start : raised + 1].all():
            return
        return dict(
            ticks=[first, first + end, raised],
            duration_s=end / 250,
            movement_m=float(np.linalg.norm(np.diff(stroke[: end + 1], axis=0), axis=1).sum()),
        )


def verify_hob(r, root, evidence, *, visit=0, start=None):
    from .cookware import FILL

    frame = next(p["pose"] for p in r["instances"] if p["name"] == "cooking_vessel")
    mat = np.array(frame).reshape(3, 4)
    side = 1 if r["seed"] % 2 else -1
    from .range_jobs import STOVETOP

    job = next((j for j in STOVETOP if j.name == r["task"]), None)
    method = (job.second if visit else job.technique) if job else r["task"]
    fill = FILL[job.technique if job else r["task"]][1]
    op = HobMotion(method, mat[:, 3], mat[:, :3], fill, side)
    result = op.measure(
        root, np.ones(len(root), dtype=bool), r["step_ticks"][0] if start is None else start
    )
    if (
        not result
        or max(abs(a - b) for a, b in zip(result["ticks"], evidence["ticks"], strict=True)) > 2
    ):
        raise ValueError("Incomplete pan motion")
