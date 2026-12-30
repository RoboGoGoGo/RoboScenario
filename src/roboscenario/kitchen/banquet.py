"""Set, serve and clear a real dining place. Coordinates follow the diner's view."""

from math import cos, sin

import numpy as np
import roboassets as ra

from .banquet_jobs import GREEN_DIP, RED_DIP, WAFFLES, WHITE_DIP
from .finishes import WHITE
from .loading import scaled
from .prep import COLORS, WOOD
from .tabletop import prop

DIPS = RED_DIP + GREEN_DIP + WHITE_DIP


def snack(key, v):
    size = (0.909, 0.97, 1.0)[v]
    parts = []
    if key in WAFFLES:
        shell = ra.Finish(((205, 130, 50), (169, 97, 41), (221, 149, 61))[v])
        parts.append(ra.Part("crust", (0, 0, 0.014), (0.032, 0.028), shell))
        sear = ra.Finish(((243, 177, 75), (209, 139, 71), (246, 190, 80))[v])
        for i in range(-3, 4):
            half = np.sqrt(0.031**2 - (i * 0.0085) ** 2)
            for j in (0, 1):
                parts.append(
                    ra.Part(
                        f"grid_{j}_{i + 3}",
                        (i * 0.0085 * j, i * 0.0085 * (1 - j), 0.0295),
                        (0.0024, 2 * half, 0.003) if j else (2 * half, 0.0024, 0.003),
                        sear,
                        bevel=0.0007,
                    )
                )
        return scaled(prop(key, (0.032, 0.031), 0.041, parts), size), 0.017
    if key not in DIPS:
        raise ValueError(key)
    sauce = (
        ra.Finish((176, 57, 26))
        if key in RED_DIP
        else ra.Finish((82, 131, 48))
        if key in GREEN_DIP
        else ra.Finish((248, 229, 183))
    )
    parts = [
        ra.Part(
            "pot",
            (0, 0, 0.02),
            (0.032, 0.04),
            WHITE,
            collision=False,
            profile=(
                (0, -0.02),
                (0.023, -0.02),
                (0.029, -0.017),
                (0.032, 0.018),
                (0.031, 0.02),
                (0.028, 0.02),
                (0.024, -0.013),
                (0, -0.013),
            ),
        ),
        ra.Part("dip", (0, 0, 0.032), (0.0275, 0.004), sauce),
        ra.Part("band", (0, 0, 0.007), (0.0298, 0.004), COLORS[v]),
    ]
    for i in range(15):
        r = 0.021 * np.sqrt((i + 0.5) / 15)
        parts.append(
            ra.Part(
                f"herb_{i}",
                (r * cos(2.4 * i), r * sin(2.4 * i), 0.0343),
                (0.0012 + (i % 4) * 0.00025, 0.0008),
                ra.Finish((111, 83, 41)) if i % 2 else ra.Finish((38, 84, 36)),
            )
        )
    return scaled(prop(key, (0.032, 0.040), 0.092, parts), size), 0.021 * size


def serve(area):
    v, s = area.v, area.sign
    kind = area.job.goal
    go = area.serve
    # Place the supplies nearest the diner so the next piece remains in
    # view when the arm releases one on the far side of the setting.
    y = 0.069 if kind == "dessert_change" else -0.101
    start = s * (0.215, 0.235, 0.272)[v]
    if kind == "formal_place":
        area.dish("dinner_plate", 0, y, 1.39, color=COLORS[v])
        origins = (start, s * 0.072, -s * 0.072, -s * 0.232)
        for x, d in zip(origins, (0.145, -0.145, -0.263, 0.263), strict=True):
            go((x, 0.084), (d, y))
    elif kind == "return_tray":
        d = -s * 0.164
        z = area.tray(kind, d, -0.005, 0.268, 0.337, COLORS[v])
        area.rest(
            "separator",
            ra.Asset("divider", (ra.Part("bar", (0, 0, 0.013), (0.005, 0.325, 0.016), WOOD),)),
            (d, -0.005),
        )
        # Preserve clearance for the open jaws between the utensil
        # supply and the saucer after its cup has been removed.
        x = s * (0.105, 0.142, 0.157)[v]
        h = area.dish("used_saucer", x, -0.077, 0.99)
        go((x, -0.077, h), (d + s * 0.063, -0.077, z))
        go((s * 0.281, -0.075), (d - s * 0.063, -0.075, z))
        go((x, 0.078), (d + s * 0.063, 0.078, z))
        go((s * 0.281, 0.088), (d - s * 0.063, 0.088, z))
    elif kind == "paired_service":
        # Place two cups on separate saucers and a cookie on each side plate.
        for i, (x, d) in enumerate(
            zip((-start, start, -s * 0.078, s * 0.078), (0.082, -0.082, 0.237, -0.237), strict=True)
        ):
            h = area.dish(f"setting_{i}", d, y, 1.04, color=COLORS[v] if i < 2 else WHITE)
            go((x, 0.104), (d, y, h))
    elif kind == "dip_flight":
        for i, (x, d) in enumerate(
            zip(
                (start, s * 0.071, -s * 0.071, -s * 0.231),
                (0.071, 0.211, -0.069, -0.223),
                strict=True,
            )
        ):
            h = area.dish(
                f"tasting_{i}", d, y, 0.91 if i < 3 else 1.14, color=COLORS[v] if i == 3 else WHITE
            )
            go((x, 0.104), (d, y, h))
    elif kind == "waffle_pair":
        area.station.layers = {2: 0, 3: 1}
        tops = []
        for i, sign in enumerate((1, -1)):
            d = sign * (0.131, 0.168, 0.137)[v]
            h = area.dish(f"waffle_plate_{i}", d, y, 1.42, color=COLORS[(i + v) % 3])
            go((-sign * start, 0.104), (d, y, h))
            waffle, _ = snack(WAFFLES[v], v)
            tops.append((d, y, h + waffle.parts[0].size[-1]))
        go((-s * 0.068, 0.093), tops[0])
        go((s * 0.068, 0.093), tops[1])
    elif kind == "caprese_board":
        h = area.tray(kind, 0, y, 0.565, 0.158, WOOD, 0.007)
        for x, d in zip(
            (start, s * 0.109, 0, -s * 0.109, -s * 0.239),
            (0, 0.115, 0.228, -0.115, -0.228),
            strict=True,
        ):
            go((x, 0.097), (d, y, h))
    elif kind == "dessert_change":
        # Leave a full open gripper between the spreader and the tray rim.
        d = s * (0.268, 0.265, 0.28)[v]
        offset = (0.034, 0, -0.017)[v]
        z = area.tray("returns", d, offset, 0.127, 0.328, COLORS[v])
        h = area.dish("course_saucer", 0, y, 1.14)
        go((0, y, h), (d, offset - 0.105, z))
        go((-0.131, y), (d, offset + 0.048, z))
        go((-s * 0.26, -0.023), (0, y, h))
        go((0, -0.13), (-0.131, y))
        go((-s * 0.142, -0.135), (0.131, y))
    else:
        raise ValueError(kind)


def check_service(job, local, fixtures):
    """Re-evaluate the arrangement from the recorded poses in the diner's frame."""
    if local.shape != (len(job.moves), 3) or not np.isfinite(local).all():
        raise ValueError("Missing table service placements")

    def row(name, offsets):
        if np.linalg.norm(local[:, :2] - fixtures[name][:2] - offsets, axis=1).max() > 0.012:
            raise ValueError("Place setting out of order")

    def center(i, name):
        if np.linalg.norm(local[i, :2] - fixtures[name][:2]) > 0.012:
            raise ValueError("Item not centered on " + name)

    kind = job.goal
    if kind == "formal_place":
        row("dinner_plate", [(0.145, 0), (-0.145, 0), (-0.263, 0), (0.263, 0)])
    elif kind == "return_tray":
        side = -np.sign(fixtures[kind][0]) * 0.063
        row(kind, [(side, -0.072), (-side, -0.07), (side, 0.083), (-side, 0.093)])
    elif kind in {"paired_service", "dip_flight"}:
        prefix = "setting" if kind == "paired_service" else "tasting"
        for i in range(4):
            center(i, f"{prefix}_{i}")
        order = (2, 0, 1, 3) if kind == "paired_service" else (1, 0, 2, 3)
        if np.diff(local[list(order), 0]).max() > -0.11:
            raise ValueError("Incorrect left to right order")
    elif kind == "waffle_pair":
        for i in (0, 1):
            center(i, f"waffle_plate_{i}")
            delta = local[i + 2] - local[i]
            if np.linalg.norm(delta[:2]) > 0.012 or not 0.025 < delta[2] < 0.035:
                raise ValueError("Topping missing from waffle")
        if local[0, 0] <= local[1, 0]:
            raise ValueError("First waffle goes on the left")
    elif kind == "caprese_board":
        row(kind, [(0, 0), (0.115, 0), (0.228, 0), (-0.115, 0), (-0.228, 0)])
    elif kind == "dessert_change":
        target = fixtures["returns"][:2]
        if np.linalg.norm(local[:2, :2] - target - [(0, -0.105), (0, 0.048)], axis=1).max() > 0.012:
            raise ValueError("Used utensils not on return tray")
        center(2, "course_saucer")
        if (
            np.linalg.norm(local[3:, :2] - local[2, :2] - [(-0.131, 0), (0.131, 0)], axis=1).max()
            > 0.02
        ):
            raise ValueError("Fresh utensils not set around dessert")
    else:
        raise ValueError(kind)
