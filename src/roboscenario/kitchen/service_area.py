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
    scene = worktop(design, seed, (item,), margin=0.30, edge_range=(0.16, 0.19))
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
