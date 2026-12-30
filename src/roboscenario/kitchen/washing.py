"""Rinsing over a filled sink. The bath is a geometric exposure volume.

Agitation, immersion and draining are measured from the held body trajectory.
The liquid surface is visual, with no particle dynamics or dirt simulation.
"""

from dataclasses import dataclass, replace
from math import cos, sin, tau

import numpy as np
import roboassets as ra

from . import service_jobs as a
from .finishes import STEEL, WHITE
from .jobs import BRUSHES, SPONGES, SPOONS, TONGS
from .outcomes import _first
from .prep import COLORS, WOOD

SURFACE = -0.032
RINSE_HEIGHT = 0.9 + SURFACE
BATH_WIDTH = 0.23


@dataclass(frozen=True)
class Rinse:
    center: np.ndarray
    axis: np.ndarray
    depth: float
    side: int

    def route(self):
        top = self.center + [0, 0, 0.156]
        tip = self.center - [0, 0, self.depth]
        end = self.side * self.axis * 0.038
        return (
            (top, 275),
            (tip - end, 400),
            (tip - end, 75),
            (tip + end, 225),
            (tip - end, 225),
            (tip, 150),
            (top, 350),
            (top, 150),
        )

    def measure(self, root, held, start):
        # Keep the whole sweep inside the sink. Require both directions
        # and continuous bilateral grip before counting the drain interval.
        d = root - self.center
        x = d @ self.axis * self.side
        immersed = (
            held
            & (d[:, 2] <= -self.depth * 0.60)
            & (d[:, 2] > -0.14)
            & (np.linalg.norm(d[:, :2], axis=1) < 0.073)
        )
        dip = _first(immersed & (x < -0.020), after=start)
        if dip is None:
            return
        far = _first(immersed & (x > 0.022), after=dip)
        if far is None:
            return
        back = _first(immersed & (x < -0.022), after=far)
        if back is None or back - dip < 300 or not immersed[dip : back + 1].all():
            return
        drain = _first(
            held & (d[:, 2] > 0.085) & (np.linalg.norm(d[:, :2], axis=1) < 0.045),
            after=back,
            window=125,
        )
        if drain is None or not held[start : drain + 1].all():
            return
        return dict(
            ticks=[dip, back, drain],
            turn_tick=far,
            immersion_m=float(-d[dip : back + 1, 2].max()),
            stroke_m=float(np.ptp(x[dip : back + 1])),
            duration_s=(back - dip) / 250,
        )


def verify_dip(replay, root, evidence):
    """Recheck measured evidence from saved body poses and sink coordinates."""
    sink = next(p for p in replay["instances"] if p["name"] == "sink")
    frame = np.asarray(sink["pose"]).reshape(3, 4)
    local = (root - frame[:, 3]) @ frame[:, :3]
    first, last, drain = evidence["ticks"]
    wet = local[first : last + 1]
    dry = local[drain - 124 : drain + 1]
    turn = local[evidence["turn_tick"], 0]
    if not (
        first < evidence["turn_tick"] < last < drain - 124
        and (turn - wet[0, 0]) * (turn - wet[-1, 0]) > 0.04**2
        and len(wet) >= 301
        and np.max(np.abs(wet[:, 0])) < BATH_WIDTH / 2
        and wet[:, 1].min() > -0.215
        and wet[:, 1].max() < 0.135
        and wet[:, 2].min() > 0.695
        and wet[:, 2].max() < RINSE_HEIGHT - 0.004
        and dry[:, 2].min() > RINSE_HEIGHT + 0.080
        and np.max(np.abs(dry[:, 0])) < 0.055
    ):
        raise ValueError("Insufficient bath exposure, agitation or drain time")


def water(area):
    surface = ra.Finish((109, 165, 172), 0.13, 0.24)
    parts = [ra.Part("surface", (0, 0, -0.001), (0.599, 0.349, 0.002), surface, collision=False)]
    for i in range(3):
        r = 0.056 + i * 0.017
        finish = ra.Finish((152 - i * 8, 193 - i * 4, 195 - i * 3), 0.15, 0.15)
        parts.append(
            ra.Part(
                f"wave_{i}",
                (0, 0.033, 0),
                (r, 0.002),
                finish,
                collision=False,
                profile=((r - 0.002, 0), (r, -0.0001), (r, 0), (r - 0.001, 0.0008), (r - 0.002, 0)),
            )
        )
    for i in range(26):
        t = tau * i / 26
        parts.append(
            ra.Part(
                f"bubble_{i}",
                (0.097 * cos(t), 0.133 * sin(t), 0.0002),
                (0.0015 + (i % 4) * 0.0007, 0.001),
                WHITE,
                collision=False,
            )
        )
    # The sensor sees the surface. Collision tests see the existing sink
    # walls and floor, leaving the volume of water permeable.
    sink = area.places["sink"]
    surface_parts = tuple(
        replace(
            p,
            name="water_" + p.name,
            center=(-p.center[0], -0.04 - p.center[1], RINSE_HEIGHT + p.center[2]),
        )
        for p in parts
    )
    area.places["sink"] = replace(
        sink, asset=replace(sink.asset, parts=(*sink.asset.parts, *surface_parts))
    )


def bridge(area, name, side, *, draining):
    # Each end overlaps the existing front/rear sink rim. These accessories
    # have no freestanding support or extra furniture.
    tint = WOOD if name.endswith("board") or not draining else COLORS[area.v]
    x = side * 0.235
    # The napkin needs the full depth at the front of the sink. Keep
    # the rear edge seated on the rim behind the water.
    extension = 0.032 if area.job.goal == "flatware_board" else 0
    parts = [ra.Part("deck", (0, 0, 0.006), (0.24, 0.391 + extension, 0.012), tint, bevel=0.005)]
    z = 0.012
    if draining and tint != WOOD:
        for i in range(19):
            parts.append(
                ra.Part(
                    f"rib_{i}",
                    (0, (i - 9) * 0.019, 0.013),
                    (0.225, 0.007, 0.002),
                    STEEL,
                    bevel=0.0008,
                    collision=False,
                )
            )
        # Flat contact envelope at the tops of the narrow ribs.
        parts.append(ra.Part("top", (0, 0, 0.013), (0.226, 0.353, 0.002), STEEL, visible=False))
        z = 0.014
    for i in (-1, 1):
        parts.append(
            ra.Part(
                f"trim_{1 + i}",
                (i * 0.117, 0, 0.0055),
                (0.006, 0.378 + extension, 0.011),
                STEEL,
                bevel=0.002,
            )
        )
    if name in {"colander", "salad_strainer"}:
        for i in (-1, 1):
            for j in (0, 1):
                parts.append(
                    ra.Part(
                        f"wall_{i + 1}_{j}",
                        (i * 0.111 * j, i * 0.167 * (1 - j), 0.029),
                        (0.005, 0.335, 0.030) if j else (0.227, 0.005, 0.030),
                        STEEL,
                        bevel=0.002,
                    )
                )
        for i in range(8):
            for j in range(10):
                parts.append(
                    ra.Part(
                        f"perforation_{i}_{j}",
                        ((i - 3.5) * 0.024, (j - 4.5) * 0.030, 0.0121),
                        (0.004, 0.0002),
                        ra.Finish((36, 64, 63)),
                        collision=False,
                    )
                )
    area.rest(name, ra.Asset(name, parts), (x, -0.038 + extension / 2))
    return z


def wash(area):
    water(area)
    s, v = area.sign, area.v
    goal = area.job.goal
    source = bridge(area, "wash_board", s, draining=False)
    drain = bridge(area, goal, -s, draining=True)
    pair = len(area.job.moves) > 1
    long_tools = any(keys in (a.KNIVES, SPOONS, BRUSHES) for keys, _, _ in area.job.moves)
    for i, (keys, _, _) in enumerate(area.job.moves):
        tool = keys in (a.KNIVES, a.FORKS, SPOONS, BRUSHES, TONGS)
        if pair and long_tools:
            u = 0.174 if i == 0 else 0.292
            x = s * u
            y = (-0.069, -0.035, 0.019)[v] * (1 if not i else -0.4)
            dx, dy = -x, -0.030 if tool else -0.060
        elif pair:
            x = s * (0.175, 0.224, 0.264)[v]
            y = -0.001 + (-1 if i == 0 else 1) * 0.066 * (1 if v != 1 else -1)
            dx = -s * (0.216, 0.25, 0.224)[v]
            dy = -0.001 + (-1 if i == 0 else 1) * 0.070
        else:
            x = s * (0.175, 0.231, 0.285)[v]
            y = (-0.079, -0.013, -0.032)[v]
            dx, dy = (
                -s * ((0.234, 0.209, 0.241)[v] if goal == "colander" else (0.241, 0.180, 0.278)[v]),
                (-0.012, -0.05, -0.075)[v],
            )
        z = drain
        if goal == "snack_plates":
            z += area.dish(f"snack_plate_{i}", dx, dy, 1.01, color=COLORS[(v + i) % 3], z=drain)
        depth = 0.014 if tool or keys in (a.DISHES, SPONGES) else 0.023
        bath = area.point(0, (-0.033, -0.067, -0.007)[v], SURFACE)
        area.serve(
            (x, y, source), (dx, dy, z), process=Rinse(bath, area.base.root[:3, 0], depth, s)
        )


def handleless_cup(name):
    """A centered tumbler. A side handle can roll in the pads during a wash."""
    from .tabletop import prop

    return prop(
        name,
        (0.027, 0.064),
        0.068,
        [
            ra.Part(
                "cup",
                (0, 0, 0.032),
                (0.027, 0.064),
                COLORS[2],
                collision=False,
                profile=(
                    (0, -0.032),
                    (0.022, -0.032),
                    (0.026, -0.029),
                    (0.027, 0.029),
                    (0.026, 0.032),
                    (0.023, 0.032),
                    (0.023, -0.026),
                    (0, -0.026),
                ),
            ),
            ra.Part(
                "lip",
                (0, 0, 0.061),
                (0.0271, 0.004),
                WHITE,
                collision=False,
                profile=(
                    (0.023, -0.002),
                    (0.0271, -0.002),
                    (0.0271, 0.002),
                    (0.023, 0.002),
                    (0.023, -0.002),
                ),
            ),
            ra.Part(
                "band",
                (0, 0, 0.011),
                (0.0265, 0.005),
                WHITE,
                collision=False,
                profile=(
                    (0.024, -0.0025),
                    (0.0265, -0.0025),
                    (0.0265, 0.0025),
                    (0.024, 0.0025),
                    (0.024, -0.0025),
                ),
            ),
        ],
    )
