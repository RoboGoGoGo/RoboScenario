"""Place a countertop microwave where the door can swing and the robot can park."""

from dataclasses import replace
from math import pi

import numpy as np
import roboassets as ra

from .layout import _fits


def _clear(oven, places):
    """Check the housing and swept door against the remaining kitchen parts."""
    joint = oven.asset.joints[0]
    floor, top = oven.bounds[:, 2]
    obstacles = []
    for p in places:
        if p.name == "mobile_panda" or p.bounds[1, 2] <= floor + 1e-4 or p.bounds[0, 2] >= top:
            continue
        for part in p.asset.parts:
            if part.visible or part.collision:
                center = (p.root @ [*part.center, 1])[:3]
                half = abs(p.root[:3, :3]) @ part.half
                if center[2] + half[2] > floor + 1e-4 and center[2] - half[2] < top:
                    obstacles.append((center, half))
    if not obstacles:
        return True
    centers, radii = np.array(obstacles).transpose(1, 0, 2)
    for angle in np.linspace(0, joint.travel, 24):
        door = oven.root @ joint.transform(angle)
        for part in oven.asset.parts:
            if angle and part.link != joint.name:
                continue
            pose = door if part.link == joint.name else oven.root
            center = (pose @ [*part.center, 1])[:3]
            half = abs(pose[:3, :3]) @ part.half
            if (abs(centers - center) < radii + half - 1e-4).all(axis=1).any():
                return False
    return True


def park_microwave(places, *, wide):
    bay = next(microwave_bays(places, wide=wide), None)
    if bay is None:
        raise ValueError("No accessible counter with a clear microwave door swing")
    return bay


def microwave_bays(places, *, wide, offset=False):
    """Yield accessible bays, preferring counters with fewer items to relocate."""
    robot = next(p for p in places if p.name == "mobile_panda")
    appliance = ra.appliances.microwave()
    joint = appliance.joints[0]
    bounds = {p.name: p.bounds for p in places}
    candidates = []
    for case in places:
        if case.asset.name not in ("cabinet", "drawers"):
            continue
        height = bounds[case.name][1, 2]
        size = abs(case.root[:3, :3].T) @ np.ptp(bounds[case.name], axis=0)
        margin = size[0] / 2 - abs(appliance.bounds[:, 0]).max()
        if margin < 0 or size[1] / 2 < 0.288:
            continue
        # Replace only loose items on this section of the counter.
        cleared = set()
        for p in places:
            low, high = bounds[p.name][:, 2]
            if height - 0.0015 < low < height + 0.315 and high < height + 0.4572:
                x, y, _ = case.root[:3, :3].T @ (np.array(p.center) - case.center)
                if abs(x) < size[0] / 2 and abs(y) < 0.31:
                    cleared.add(p.name)
        # On a wide counter the appliance and bowl can share one top.
        # Keep at least 10 mm under the housing at the outside edge.
        offsets = (0.0,)
        if offset:
            if margin <= 0.01:
                continue
            offsets = (0.01 - margin, margin - 0.01)
        for x in offsets:
            oven = replace(
                case,
                name="microwave",
                asset=appliance,
                center=tuple((case.root @ [x, -0.04, height, 1])[:3]),
            )
            candidates.append((oven, cleared))
    for oven, cleared in sorted(candidates, key=lambda c: len(c[1])):
        base = replace(robot, yaw=(oven.yaw + pi) % (2 * pi))
        handle = (oven.root @ [*joint.handle, 1])[:3]
        x, y = (0.05, -0.68) if wide else (0.22, -0.62)
        center = handle - base.root[:3, :3] @ [x, y, handle[2]]
        base = replace(base, center=tuple(center))
        remaining = tuple(p for p in places if p.name not in cleared)
        if _fits(base, remaining) and _clear(oven, remaining):
            yield remaining + (oven,), base, oven, joint, handle
