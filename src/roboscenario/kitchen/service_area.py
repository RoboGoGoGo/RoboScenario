"""Locate an existing dining place or counter in a furnished kitchen."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra

from .layout import NoWorktopError, _fits, worktop


def dining_area(design, seed):
    room = ra.kitchen(**design["recipe"])
    places = {p.name: p for p in ra.cooking_setup(room.places)}
    table = next((p for p in places.values() if p.asset.name in {"table", "dining_table"}), None)
    if table is None:
        raise NoWorktopError("Kitchen has no dining area")
    top = next(p for p in table.asset.parts if p.name == "top")
    height = top.center[2] + top.half[2]
    inv = np.linalg.inv(table.root)
    seats = []
    for p in places.values():
        if p.asset.name == "spindle_chair":
            x, y, _, _ = inv @ [*p.center, 1]
            if abs(x) < top.half[0] and 0.5 < abs(y) < 1:
                seats.append((p.name, x, np.sign(y)))
    Random(f"diner/{seed}").shuffle(seats)
    for seat, x, side in seats:
        mid = (table.root @ [x, side * (top.half[1] - 0.188), height, 1])[:3]
        center = mid + side * table.root[:3, 1] * 0.53
        base = replace(
            places["mobile_panda"], center=(*center[:2], 0), yaw=table.yaw + (pi if side < 0 else 0)
        )
        # One dining place is reserved for the robot. Keep other diners'
        # settings, the table and its geometry intact.
        keep = {}
        for name, p in places.items():
            if name in (seat, base.name):
                continue
            u, v, z, _ = inv @ [*p.center, 1]
            if abs(u - x) < 0.39 and side * v >= -0.001 and height - 0.002 <= z < height + 0.18:
                continue
            keep[name] = p
        if not _fits(base, keep.values()):
            continue
        keep[base.name] = base
        return keep, table, mid
    raise NoWorktopError("No unobstructed dining place")


def service_area(activity, design, seed, item):
    if activity and activity.site == "table":
        return dining_area(design, seed)
    if activity and activity.site == "range":
        return stove_area(
            design,
            seed,
            bool(activity.between) and activity.name not in {"mash_potatoes", "mash_and_fold"},
        )
    if activity and activity.site == "sink":
        from .loading import open_hinge
        from .transfers import _park, _point

        room = ra.kitchen(**design["recipe"])
        places = {p.name: p for p in ra.cooking_setup(room.places)}
        sink = places["sink"]
        places["sink"] = sink = open_hinge(places, sink, "spout", "sink_spout")
        for name in ("wash_sink_0", "wash_sink_1"):
            places.pop(name, None)
        _park(places, sink, (0, -0.62))
        return places, sink, _point(sink, (0, -0.09, 0.9))
    # A reach across a board or produce basket can sweep the elbow into
    # upper units. Favor open counters and keep the work near the front lip.
    across = bool(
        (activity and activity.site in {"meal", "surface", "baking", "sequence"})
        or (not activity and design.get("ingredients"))
    )
    edge = (0.153, 0.158) if across else (0.16, 0.19)
    if item == "tomato_1" and design.get("ingredients"):
        # The far tomato sits 77 mm behind the basket center. Leave at
        # least 17 mm between its 234 mm rails and the countertop edge.
        edge = (0.134, 0.139)
    scene = worktop(
        design,
        seed,
        (item,),
        margin=0.30,
        edge_range=edge,
        prefer_open=across,
    )
    places = {p.name: p for p in ra.cooking_setup(scene)}
    base = places["mobile_panda"]
    anchor = places.pop("cortado_mug")
    mid = np.array(anchor.center) + base.root[:3, 0] * 0.16
    counter = next(
        p
        for p in places.values()
        if p.asset.name == "cabinet"
        and np.all(p.bounds[0, :2] < mid[:2])
        and np.all(p.bounds[1, :2] > mid[:2])
        and abs(p.bounds[1, 2] - mid[2]) < 0.001
    )
    return places, counter, mid


def stove_area(design, seed, lit):
    """Park between one front burner and its neighboring built-in countertop."""
    from .transfers import _frozen, _park, _point

    room = ra.kitchen(**design["recipe"])
    places = {p.name: p for p in ra.cooking_setup(room.places)}
    oven = places["oven"]
    sign = 1 if seed % 2 else -1
    shift = (0.347, 0.391, 0.414)[seed % 3]
    burner = "front_left" if sign > 0 else "front_right"
    seat = oven.interaction_points()["pan_" + burner]
    y = (seat - oven.center) @ oven.root[:3, 1]
    mid = _point(oven, (-sign * shift, y, 0.900))
    base = _park(places, oven, (-sign * shift, y - 0.53))
    # Clear only the range and the adjoining prep area. Leave the other
    # stations, counters and appliances in their furnished positions.
    for name, p in tuple(places.items()):
        q = (p.bounds - oven.center) @ oven.root[:3, :3]
        near = np.minimum(q[0], q[1])
        far = np.maximum(q[0], q[1])
        plan = np.sort(-sign * q[:, 0])
        if (
            plan[0] < 0.83
            and plan[1] > -0.38
            and 0.899 <= near[2] < 1.10
            and near[1] < 0.285
            and far[1] > -0.31
        ):
            del places[name]
    probe = mid + base.root[:3, 0] * sign * 0.18
    if not any(
        p.asset.name in {"drawers", "cabinet"}
        and np.all(p.bounds[0, :2] < probe[:2])
        and np.all(p.bounds[1, :2] > probe[:2])
        and abs(p.bounds[1, 2] - mid[2]) < 0.001
        for p in places.values()
    ):
        raise NoWorktopError("No flush counter beside the front burner")
    valve = next(j for j in oven.asset.joints if j.name == burner)
    oven = replace(oven, asset=_frozen(oven.asset, {burner: 0.41 * valve.travel if lit else 0}))
    places[oven.name] = oven
    return places, oven, mid
