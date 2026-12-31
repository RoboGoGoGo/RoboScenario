"""Set up a reachable workspace in a furnished RoboAssets kitchen."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra


class NoWorktopError(ValueError):
    """The aisle or the available countertop is too small for this setup."""


def _fits(base, places, travel=(0, 0)):
    # Sweep the footprint over the entire straight path. Check individual room
    # parts so open floor space inside a room shell stays available.
    r = base.root[:3, :3]
    chassis = [p for p in base.asset.parts if p.visible and p.center[2] < 0.675]
    centers = np.array([r @ p.center + base.center for p in chassis])
    extents = np.array([abs(r) @ p.half for p in chassis])
    low, high = (centers - extents).min(axis=0), (centers + extents).max(axis=0)
    offsets = -np.outer((0, *travel), r[:, 1])
    low += offsets.min(axis=0)
    high += offsets.max(axis=0)
    low[2] = 0.01
    return box_clear((p for p in places if p.name != base.name), low, high)


def box_clear(places, low, high):
    """Check a world-aligned volume against the individual parts of nearby objects."""
    for p in places:
        a, b = p.bounds
        if np.any(a >= high) or np.any(b <= low):
            continue
        for part in p.asset.parts:
            if not (part.visible or part.collision):
                continue
            mid = (p.root @ [*part.center, 1])[:3]
            radius = abs(p.root[:3, :3]) @ part.half
            if np.all(mid + radius > low) and np.all(mid - radius < high):
                return False
    return True


def worktop(
    design,
    seed,
    items,
    *,
    margin=0.286,
    edge_range=(0.109, 0.151),
    travel=(0, 0),
    prefer_open=False,
):
    """Choose a cabinet and align a pair of pick and drop sites with the arm."""
    room = ra.kitchen(**design["recipe"])
    places = room.places
    robot = next(p for p in places if p.name == "mobile_panda")
    mug = next(p for p in places if p.name == "cortado_mug")
    candidates = [p for p in places if p.asset.name == "cabinet" and p.asset.bounds[1, 0] >= 0.30]
    rng = Random(f"worktop/{seed}")
    rng.shuffle(candidates)
    if prefer_open:
        # Reaching across a long board can bring the elbow under a wall
        # unit. Prefer a worktop with free space above the whole reach.
        cabinets = [p for p in places if p.asset.name == "wall_cabinet"]

        def overhead(candidate):
            inv = candidate.root[:3, :3]
            half = candidate.asset.bounds[1, 0]
            for cabinet in cabinets:
                extent = (cabinet.bounds - candidate.center) @ inv
                if np.all(extent[:, :2].min(axis=0) < [half, 0.32]) and np.all(
                    extent[:, :2].max(axis=0) > [-half, -0.32]
                ):
                    return True
            return False

        candidates.sort(key=overhead)
    pinned = set(design.get("overrides", {}).get("produce", ()))
    pinned.update(design.get("recipe", {}).get("swaps", ()))
    for counter in candidates:
        cap = next(b for b in counter.asset.parts if b.name == "cap")
        width, depth, _ = cap.half
        # Keep even the cutting board fully supported. Move the robot and
        # both sites together to preserve the wrist's calibrated working range.
        if width < margin:
            continue
        lateral = rng.uniform(-width + margin, width - margin)
        edge = rng.uniform(*edge_range)
        top = cap.center[2] + cap.half[2]
        mid = counter.root @ [lateral, -depth + edge, top, 1]
        yaw = (counter.yaw + pi) % (2 * pi)
        center = mid[:3] - counter.root[:3, 1] * 0.53
        base = replace(robot, center=(*center[:2], 0), yaw=yaw)
        # A straight approach needs an unobstructed aisle through the transfer.
        if not _fits(base, places, travel):
            continue
        # Clear loose supplies from this counter only. Keep the rest of the
        # furnished room, including the other food preparation stations.
        inv = np.linalg.inv(counter.root)
        layout = {}
        for p in places:
            if p.name in (mug.name, robot.name) or p.name in items:
                continue
            x, y, z, _ = inv @ [*p.center, 1]
            if abs(x) <= width and abs(y) <= depth and top - 1e-5 <= z < top + 0.22:
                continue
            layout[p.name] = p
        if pinned and not pinned <= layout.keys():
            # Try another counter before clearing a specifically requested item.
            continue
        layout[base.name] = base
        anchor = replace(mug, center=mid[:3] - base.root[:3, 0] * 0.16, yaw=yaw)
        layout[anchor.name] = anchor
        return tuple(layout.values())
    raise NoWorktopError("No clear Mobile Panda worktop in this layout")
