"""Load appliances from the existing run of kitchen cabinets."""

from dataclasses import dataclass, replace

import numpy as np
import roboassets as ra
from roboassets import refrigerators

from .finishes import BLUE, DARK, STEEL, WHITE
from .layout import NoWorktopError, box_clear
from .racks import rack_asset
from .tabletop import prop
from .transfers import _frozen, _park, _point


def _tines(center):
    x, y, z = center
    return [
        ra.Part(
            f"plate_guide_{i + 1}_{j + 1}",
            (x + i * 0.025, y + j * 0.036, z + 0.031),
            (0.005, 0.005, 0.062),
            STEEL,
            round_axis="z",
        )
        for i in (-1, 1)
        for j in (-1, 1)
    ]


def _counter(places, unit):
    """Use the adjacent real worktop. Never create a support in the aisle."""
    # Preserve the counter choice of saved trials. In some layouts a
    # drawer bank has the only worktop next to the appliance.
    counters = (p for p in places.values() if p.asset.name in ("cabinet", "drawers"))
    for p in sorted(counters, key=lambda p: p.asset.name == "drawers"):
        if not np.allclose(p.root[:3, :3], unit.root[:3, :3]):
            continue
        cap = next(part for part in p.asset.parts if part.name == "cap")
        if p.bounds[1, 2] > 1.0:
            continue
        center = unit.root[:3, :3].T @ (_point(p, cap.center) - unit.center)
        side = np.sign(center[0])
        if abs(center[0]) - cap.half[0] < unit.asset.bounds[1, 0] + 0.2 and abs(center[1]) < 0.10:
            return p, cap, side
    raise NoWorktopError("No adjacent kitchen counter")


def _clear_pickup(places, support, point, half):
    for name, p in list(places.items()):
        if name == support.name or not p.asset.movable:
            continue
        pos = support.root[:3, :3].T @ (np.array(p.center) - point)
        if -0.01 < pos[2] < 0.25 and np.all(abs(pos[:2]) < np.array(half) + p.asset.bounds[1, :2]):
            del places[name]


def dishwasher(st, places):
    unit = places["dishwasher"]
    rack = _frozen(rack_asset(unit.asset), {"rack": 0.32})
    counter, cap, st.side = _counter(places, unit)
    x = st.side * st.rng.uniform(0.13, 0.16)
    basket = next(p for p in rack.parts if p.name == "basket_1")
    goal = (x, -0.432, basket.center[2] + basket.half[2])
    rack = ra.Asset(rack.name, (*rack.parts, *_tines(goal)))
    unit = replace(unit, asset=rack)
    places[unit.name] = unit
    for key in list(places):
        if key.startswith(unit.name + "__"):
            del places[key]
    counter, point = plate_stand(places, counter, cap, st.side, st.seed)
    _park(places, unit, (st.side * 0.575, -0.85))
    st.receiver = st.pad = unit
    st.landing = _point(unit, goal)
    st.floor = 0.0
    st.asset = side_plate()
    st.height = 0.104
    st.torso = 0.156
    st.offset[2] = 0.136
    return counter, point


def plate_stand(places, counter, cap, side, seed):
    # Keep the seeded position whenever it fits. A countertop appliance can
    # overhang the rails or the upright plate even when its origin is clear.
    offsets = (0.142, 0.215, 0.103)
    reach = abs(counter.root[:3, :3]) @ [0.038, 0.094, 0.0]
    preferred = offsets[seed % len(offsets)]
    for inset in dict.fromkeys((preferred, *sorted(offsets))):
        xy = (-side * (cap.half[0] - inset), -cap.half[1] + 0.124)
        if np.any(np.abs(xy) + [0.038, 0.094] > cap.half[:2]):
            continue
        local = np.array(cap.center) + (*xy, cap.half[2])
        point = _point(counter, local)
        candidate = places.copy()
        _clear_pickup(candidate, counter, point, (0.09, 0.12))
        low = point - reach + [0, 0, 1e-5]
        high = point + reach + [0, 0, 0.27]  # 162 mm plate plus the lift
        if box_clear(candidate.values(), low, high):
            break
    else:
        raise NoWorktopError("No space for the drying stand and upright plate")
    for name in places.keys() - candidate.keys():
        del places[name]
    # A dish rack rests on the existing counter.
    parts = _tines(local)
    for side in (-1, 1):
        parts.append(
            ra.Part(
                "rail_" + str(side + 1),
                tuple(local + [side * 0.025, 0, 0.003]),
                (0.006, 0.181, 0.006),
                DARK,
                round_axis="y",
            )
        )
        parts.append(
            ra.Part(
                "crossbar_" + str(side + 1),
                tuple(local + [0, side * 0.087, 0.003]),
                (0.072, 0.006, 0.006),
                STEEL,
                round_axis="x",
            )
        )
    counter = replace(counter, asset=replace(counter.asset, parts=(*counter.asset.parts, *parts)))
    places[counter.name] = counter
    return counter, point


def side_plate():
    # Edge-on ceramic side plate with a raised rim, recessed well and foot.
    return prop(
        "side_plate",
        (0.018, 0.162, 0.162),
        0.185,
        [
            ra.Part("rim", (0, 0, 0.081), (0.014, 0.162, 0.162), WHITE, round_axis="x"),
            ra.Part("well", (0.007, 0, 0.081), (0.001, 0.140, 0.140), BLUE, round_axis="x"),
            ra.Part("foot", (-0.008, 0, 0.081), (0.002, 0.104, 0.104), WHITE, round_axis="x"),
        ],
    )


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


@dataclass(frozen=True)
class StockSetup:
    """Worktop and shelf offsets in metres, measured from the refrigerator side."""

    model: str
    shelf: int
    side: int
    pickup: tuple[float, float]
    landing: tuple[float, float]
    park: tuple[float, float]
    door_distance: float
    opening_deg: float
    retreat: float
    loaded_approach: float
    grasp_height: float
    retrieval_retreat: float
    retrieval_roll: float
    seating_m: float = 0.0
    seating_ticks: int = 0
    rolling_reach_ticks: int = 0


STOCK_SETUPS = (
    StockSetup(
        "refrigerator_top_freezer",
        2,
        -1,
        (0.110, 0.130),
        (0.148, 0.080),
        (0.435, -0.845),
        door_distance=1.09,
        opening_deg=55,
        retreat=0.665,
        loaded_approach=0.160,
        grasp_height=0.147,
        retrieval_retreat=0.015,
        retrieval_roll=0.019,
        seating_m=0.019,
        seating_ticks=450,
    ),
    StockSetup(
        "refrigerator_retro",
        2,
        1,
        (0.170, 0.082),
        (0.138, 0.080),
        (0.425, -0.840),
        door_distance=1.04,
        opening_deg=52,
        retreat=0.465,
        loaded_approach=0.080,
        grasp_height=0.142,
        retrieval_retreat=0.025,
        retrieval_roll=0.023,
        # The shoulder sweeps quickly through the retro refrigerator opening.
        # Allow 3.6 s to keep both shelf strokes below the arm speed limit.
        rolling_reach_ticks=900,
    ),
    StockSetup(
        "refrigerator_bottom_freezer",
        0,
        1,
        (0.310, 0.110),
        (0.168, 0.070),
        (0.435, -0.853),
        door_distance=1.08,
        opening_deg=55,
        retreat=0.600,
        loaded_approach=0.160,
        grasp_height=0.147,
        retrieval_retreat=0.015,
        retrieval_roll=0.014,
        seating_m=0.013,
        seating_ticks=300,
    ),
)


def refrigerator(st, places, *, articulated=False):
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
    counter, cap, side = _counter(places, old)
    st.side = side
    # Pair each shelf with a reachable pickup on the adjoining counter.
    # Inset is measured from the cabinet edge nearest the refrigerator.
    if articulated:
        setup = STOCK_SETUPS[st.seed % len(STOCK_SETUPS)]
        if side != setup.side:
            # The room can put its only worktop on the hinge side of the
            # requested model. Choose a calibrated reach for the actual
            # side without changing the room, seed or counter.
            setup = next((s for s in STOCK_SETUPS if s.side == side), None)
            if setup is None:
                raise NoWorktopError("Need the worktop opposite the refrigerator hinge")
        st.stock = setup
        model, level = setup.model, setup.shelf
        inset, depth = setup.pickup
        lateral, setback = setup.landing
        park_x, park_y = setup.park
    else:
        model, level, inset, depth, lateral, setback, park_x, park_y = (
            ("refrigerator_bottom_freezer", 0, 0.115, 0.088, 0.168, 0.070, 0.435, -0.853),
            ("refrigerator_bottom_freezer", 0, 0.240, 0.075, 0.132, 0.085, 0.435, -0.845),
            ("refrigerator_top_freezer", 2, 0.250, 0.090, 0.200, 0.090, 0.465, -0.860),
            ("refrigerator_retro", 2, 0.125, 0.110, 0.112, 0.070, 0.425, -0.840),
        )[st.seed % 4]
    unit = refrigerators.build(model, right_hinge=bool(side < 0))
    if st.freezer:
        from .freezer import upright

        unit = upright(unit, level)
    bay = replace(old, asset=unit, name=unit.name)
    omit = f"shelf_{level + 1}"
    if articulated:
        # Only the refrigerator door moves. The freezer remains closed.
        joint = next(j for j in unit.joints if j.name == "door")
        parts = [p for p in unit.parts if p.link == joint.name]
        parts.extend(
            replace(p, link="fixed", mass=0.0)
            for p in unit.parts
            if p.link != joint.name and not p.name.startswith(omit)
        )
        fridge = replace(bay, asset=ra.Asset(unit.name, parts, (joint,)))
    else:
        fridge = open_hinge(places, bay, "door", "open_door", omit=omit)
    places[fridge.name] = fridge
    shelf = next(p for p in fridge.asset.parts if p.name == f"shelf_{level}")
    goal = (
        side * lateral,
        shelf.center[1] - shelf.half[1] + setback,
        shelf.center[2] + shelf.half[2],
    )
    point = _point(
        counter,
        np.array(cap.center) + (-side * (cap.half[0] - inset), -cap.half[1] + depth, cap.half[2]),
    )
    _clear_pickup(places, counter, point, (0.075, 0.085))
    _park(places, fridge, (side * park_x, park_y))
    st.receiver = st.pad = fridge
    st.floor = 0.0
    st.landing = _point(fridge, goal)
    # A smaller bottle with the same proportions fits between the open fingers.
    if not st.freezer:
        st.asset = scaled(st.asset, 0.78)
    st.offset[2] = st.stock.grasp_height if articulated else 0.142
    st.height = 0.105
    st.torso = 0.195
    return counter, point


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
