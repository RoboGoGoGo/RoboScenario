"""Open kitchen appliances with a small freestanding preparation stand beside them."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from roboassets import refrigerators

from ..tasks import COLD_STORAGE
from .finishes import BLUE, DARK, STEEL, WHITE
from .layout import NoWorktopError
from .racks import rack_asset
from .tabletop import prop
from .transfers import _frozen, _park, _point


def _tines(center):
    x, y, z = center
    return [
        ra.Part(
            f"guide_{i + 1}_{j + 1}",
            (x + i * 0.025, y + j * 0.036, z + 0.031),
            (0.005, 0.005, 0.062),
            STEEL,
            round_axis="z",
        )
        for i in (-1, 1)
        for j in (-1, 1)
    ]


def _stand(places, fixture, xy, z, *, slot=False):
    center = _point(fixture, (*xy, -fixture.center[2]))
    parts = [
        ra.Part("top", (0, 0, z - 0.013), (0.26, 0.24, 0.026), WHITE, bevel=0.005),
        ra.Part("shelf", (0, 0, 0.16), (0.245, 0.225, 0.018), DARK, bevel=0.004),
    ]
    for x in (-1, 1):
        for y in (-1, 1):
            parts.append(
                ra.Part(
                    f"leg_{x + 1}_{y + 1}",
                    (x * 0.105, y * 0.095, (z - 0.026) / 2),
                    (0.023, 0.023, z - 0.026),
                    STEEL,
                    round_axis="z",
                )
            )
    if slot:
        parts.extend(_tines((0, 0, z)))
    stand = ra.Place(
        "dish_stand" if slot else "prep_stand",
        ra.Asset("kitchen_stand", parts),
        tuple(center),
        fixture.yaw,
    )
    places[stand.name] = stand
    return stand, center + [0, 0, z]


def dishwasher(st, places):
    unit = places["dishwasher"]
    rack = _frozen(rack_asset(unit.asset), {"rack": 0.32})
    x = st.side * st.rng.uniform(0.13, 0.16)
    basket = next(p for p in rack.parts if p.name == "basket_1")
    goal = (x, -0.432, basket.center[2] + basket.half[2])
    rack = ra.Asset(rack.name, (*rack.parts, *_tines(goal)))
    unit = replace(unit, asset=rack)
    places[unit.name] = unit
    for key in list(places):
        if key.startswith(unit.name + "__"):
            del places[key]
    stand, point = _stand(places, unit, (st.side * 0.505, -0.486), 0.755, slot=True)
    _park(places, unit, (st.side * 0.565, -0.94))
    st.receiver = st.pad = unit
    st.landing = _point(unit, goal)
    st.floor = 0.0
    # Edge-on ceramic side plate with a raised rim, recessed well and foot.
    st.asset = prop(
        "side_plate",
        (0.018, 0.162, 0.162),
        0.185,
        [
            ra.Part("rim", (0, 0, 0.081), (0.014, 0.162, 0.162), WHITE, round_axis="x"),
            ra.Part("well", (0.007, 0, 0.081), (0.001, 0.140, 0.140), BLUE, round_axis="x"),
            ra.Part("foot", (-0.008, 0, 0.081), (0.002, 0.104, 0.104), WHITE, round_axis="x"),
        ],
    )
    st.height = 0.143
    st.torso = 0.087
    st.offset[2] = 0.136
    return stand, point


def open_hinge(places, fixture, hinge, name, *, omit=None):
    """Freeze a vertical hinge with its exact yaw for contact checks and images."""
    joint = next(j for j in fixture.asset.joints if j.name == hinge)
    fixed, moving = [], []
    for part in fixture.asset.parts:
        if omit and part.name.startswith(omit):
            continue
        group = moving if part.link == hinge else fixed
        group.append(replace(part, link="fixed", mass=0.0))
    transform = joint.transform(joint.travel)
    places[name] = ra.Place(
        name,
        ra.Asset(name, moving),
        tuple(_point(fixture, transform[:3, 3])),
        fixture.yaw + joint.axis[2] * joint.travel,
    )
    return replace(fixture, asset=ra.Asset(fixture.asset.name, fixed))


def refrigerator(st, places):
    old = next((p for p in places.values() if p.asset.name == "refrigerator_french_door"), None)
    if old is None:
        raise NoWorktopError("Need a full-width refrigerator bay")
    for name in list(places):
        p = places[name]
        if (
            name == old.name
            or name.startswith(old.name + "__")
            or (
                p.asset.movable
                and np.all(p.center >= old.bounds[0])
                and np.all(p.center <= old.bounds[1])
            )
        ):
            del places[name]
    unit = refrigerators.build(COLD_STORAGE)
    bay = replace(old, asset=unit, name=unit.name)
    # Remove the adjustable shelf above the bottle bay to give the wrist room.
    fridge = open_hinge(places, bay, "door_right", "open_door_right", omit="shelf_2")
    places[fridge.name] = fridge
    shelf = next(p for p in fridge.asset.parts if p.name == "shelf_1")
    x = st.rng.uniform(0.17, 0.219)
    goal = (x, -0.179, shelf.center[2] + shelf.half[2])
    stand, point = _stand(places, fridge, (0.155, -0.522), 0.764)
    _park(places, fridge, (0.015, -0.94))
    st.receiver = st.pad = fridge
    st.floor = 0.0
    st.landing = _point(fridge, goal)
    # A smaller bottle with the same proportions fits between the open fingers.
    st.asset = scaled(st.asset, 0.78)
    st.offset[2] = 0.142
    st.height = 0.105
    st.torso = 0.101
    return stand, point


def scaled(asset, scale):
    parts = [
        replace(
            p,
            center=tuple(np.array(p.center) * scale),
            size=tuple(np.array(p.size) * scale),
            mass=p.mass * scale**3,
            bevel=p.bevel * scale,
            profile=tuple((x * scale, z * scale) for x, z in p.profile) if p.profile else p.profile,
        )
        for p in asset.parts
    ]
    if asset.radial and len(asset.radial.sections) > 1:
        radial = replace(
            asset.radial,
            foot=asset.radial.foot * scale,
            sections=tuple(tuple(v * scale for v in section) for section in asset.radial.sections),
        )
        return replace(asset, parts=tuple(parts), radial=radial)
    return ra.Asset(asset.name, parts)
