"""Reset the parked Mobile Panda and plan a grasp at the selected object."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from robophysics.arm import dynamics

from ..asset_arm import bind_site, mount_tree
from ..asset_inputs import load_layout
from ..shuffle import finishes
from ..tasks import COLD_STORAGE, COUNTER_SERVICE, CUPS, FREEZER_TASKS, TABLETOP
from . import DT, extended
from .appliance_jobs import HANDLING, OPERATIONS


def _grasp_sites(item):
    points = item.interaction_points()
    if item.asset.name.startswith("robocasa_"):
        return points["left"], points["right"]
    return points["left_side"], points["right_side"]


def _adjust(rig, pose, offset, forward=0.0):
    """Solve a small lateral change in the wrist position at fixed orientation."""
    q = dict(pose)
    axes = [j.name for j in rig.joints if j.kind == "revolute" and j.parent != "base"]
    site = bind_site(rig, "wrist")

    def wrist(values):
        return site(values)[:3].ravel()

    target = wrist(q).copy()
    target[3] += offset
    target[7] += forward
    for _ in range(6):
        current = wrist(q)
        if np.linalg.norm(target - current) < 1e-8:
            return q
        jac = np.stack(
            [(wrist({**q, k: q.get(k, 0) + 1e-6}) - current) / 1e-6 for k in axes], axis=1
        )
        delta = np.linalg.lstsq(jac, target - current, rcond=1e-5)[0]
        for k, d in zip(axes, delta, strict=True):
            q[k] = float(q.get(k, 0) + d)
    raise ValueError("Object outside wrist adjustment range")


def build_station(
    seed,
    room,
    target,
    design,
    *,
    cooking=True,
    closing=False,
    transfer=None,
    rolling=False,
    reserved=None,
    recorded_revision=None,
):
    from .goals import stage_targets
    from .ingredients import check_pins

    station = _build_station(
        seed,
        room,
        target,
        design,
        cooking=cooking,
        closing=closing,
        transfer=transfer,
        rolling=rolling,
        reserved=reserved,
        recorded_revision=recorded_revision,
    )
    check_pins(station.places, design, target=getattr(station, "item", None))
    if targets := stage_targets(transfer, station):
        station.step_targets = targets
    return station


def _build_station(
    seed, room, target, design, *, cooking, closing, transfer, rolling, reserved, recorded_revision
):
    if transfer in ("stock_refrigerator", "retrieve_bottle", *FREEZER_TASKS):
        from .stock import StockStation

        return StockStation(
            seed,
            room,
            target,
            design,
            retrieve=transfer in ("retrieve_bottle", "retrieve_frozen_food"),
            rolling=rolling,
        )
    if transfer in COUNTER_SERVICE:
        from .counter_service import CounterService

        return CounterService(
            seed, room, target, design, transfer, recorded_revision=recorded_revision
        )
    if transfer in OPERATIONS:
        from .controls import ControlStation

        return ControlStation(seed, room, target, design, transfer)
    if transfer in ("remove_oven_pan", "load_oven"):
        from .oven_removal import OvenRemoval

        return OvenRemoval(seed, room, target, design, load=transfer == "load_oven")
    if transfer in ("prepare_breakfast", "clean_after_dinner"):
        from .household import Household

        return Household(seed, room, design, transfer)
    if transfer == "wash_dinner_plate":
        from .wash_cycle import DinnerWash

        return DinnerWash(seed, room, target, design, rolling=rolling)
    if transfer in ("heat_breakfast", "load_and_start_dishwasher"):
        from .cycles import HotBreakfast, QuickWash

        if transfer == "heat_breakfast":
            return HotBreakfast(seed, room, target, design, rolling=rolling, reserved=reserved)
        return QuickWash(seed, room, target, design)
    if transfer == "make_coffee":
        from .coffee import CoffeeStation

        return CoffeeStation(seed, room, target, design, transfer)
    if transfer in HANDLING:
        from .appliance_transfer import ApplianceTransfer

        return ApplianceTransfer(seed, room, target, design, transfer)
    if transfer in ("load_microwave", "unload_microwave"):
        from .microwave_storage import MicrowaveStorage

        return MicrowaveStorage(seed, room, target, design, retrieve=transfer == "unload_microwave")
    if transfer in ("load_dishwasher", "unload_dishwasher"):
        from .dishwasher import LoadDishwasher

        return LoadDishwasher(seed, room, target, design, unload=transfer == "unload_dishwasher")
    if transfer in ("store_cup", "retrieve_cup"):
        from .upper import UpperStorage

        return UpperStorage(seed, room, target, design, retrieve=transfer == "retrieve_cup")
    if transfer == "retrieve_peeler":
        from .retrieval import DrawerRetrieval

        return DrawerRetrieval(seed, room, target, design)
    if transfer == "clear_two_mugs":
        from .clear_sink import ClearSink

        return ClearSink(seed, room, target, design, rolling=rolling)
    if transfer:
        from .transfers import TransferStation

        return TransferStation(seed, room, target, design, transfer)
    if target.asset in ("cabinet", "microwave", "oven", "dishwasher", COLD_STORAGE):
        from .cabinet import HingedDoorStation

        return HingedDoorStation(seed, room, target, design, cooking=cooking, closing=closing)
    if target.asset in ("wide_oven", "wide_dishwasher"):
        from .wide_close import WideCloseStation

        return WideCloseStation(seed, room, target, design, cooking=cooking)
    if target.asset in (
        "lift_lid",
        "uncover_pot",
        "place_lid",
        "place_lid_on_counter",
        "uncover_to_trivet",
        "replace_lid",
    ):
        from .lids import LidStation

        return LidStation(seed, room, target, design, cooking=cooking)
    if target.asset in TABLETOP:
        from .tabletop import TabletopStation

        return TabletopStation(seed, room, target, design, cooking=cooking)
    if target.asset in ("oven_rack", "dishwasher_rack"):
        from .racks import RackStation

        return RackStation(seed, room, target, design, cooking=cooking, closing=closing)
    if target.asset == "drawers":
        from .drawer import DrawerStation

        return DrawerStation(seed, room, target, design, cooking=cooking, closing=closing)
    return Station(seed, room, target, design, cooking=cooking)


class Station:
    component = None

    def __init__(self, seed, room, target, design, *, cooking=True):
        self.seed, self.room, self.design = seed, room, design
        self.item = target.asset
        self.specimen = design.get("ingredients", {}).get(self.item)
        self.instruction = f"Lift the {target.label.lower()} and keep it raised."
        food = target.companions != CUPS
        self.destination = target.destination
        self.items = target.companions + (("bowl",) if food else ())
        if self.destination:
            self.items = (self.item,)
            preposition = "in" if self.destination == "bowl" else "on"
            self.instruction = f"Put the {target.label.lower()} {preposition} the {self.destination.replace('_', ' ')}."
        self.bodies = self.items
        generated = "recipe" in design
        if generated:
            from .layout import worktop

            places = worktop(design, seed, self.items)
            model = "mobile_panda"
        else:
            places = load_layout(room)
            (model,) = ra.environment_info(room)["robots"]
            places = tuple(finishes(places, design))
        if cooking:
            places = ra.cooking_setup(places)
        layout = {p.name: p for p in places}
        (park,) = [p for p in layout.values() if p.asset.name == model]
        rig = ra.robots.load_robot(model)
        if park.asset != ra.load(model, fidelity="L1"):
            raise ValueError("Unexpected robot geometry")
        rig = replace(rig, asset=park.asset)
        # Align the initial axle to the authored pick sites before recording.
        mug = layout[CUPS[0]]
        sites = mug.interaction_points()
        grip = rig.interaction_points(rig.poses["grasp"])
        shift = sites["left_side"] - (park.root @ np.r_[grip["left_contact"], 1])[:3]
        self.approach = float(-shift @ park.root[:3, 1])
        base = ra.robots.drive(park, *ra.robots.wheel_angles(park.asset, self.approach))
        layout[base.name] = base
        self.arm = mount_tree(base, rig, parked=True)
        self.model = self.arm.physics
        rng = np.random.default_rng(seed)
        if food:
            del layout[CUPS[0]]
        limits = (0.17, 0.215) if food else (0.177, 0.202)
        for i, name in enumerate(self.items):
            x = 0 if name == "bowl" else (1 if (i + seed) % 2 else -1) * rng.uniform(*limits)
            point = mug.center + base.root[:3, 0] * (x + 0.16)
            if name in layout and name == CUPS[0]:
                layout[name] = replace(mug, center=tuple(point))
            else:
                from .ingredients import load

                layout[name] = ra.Place(name, load(design, name), point, mug.yaw)
                if name == extended.SPOON:
                    layout[name] = extended.align_spoon(layout[name])
                    self.grip_n = 3.4
        if self.destination:
            from .placement import landing

            self.receiver, self.pad, self.floor = landing(self.destination, mug, base, x)
            layout[self.receiver.name] = self.receiver
        item = layout[self.item]
        if self.specimen and self.destination:
            from .ingredients import pinch_force

            self.grip_n = pinch_force(self.specimen)
        self.places = tuple(layout.values())
        (support,) = [
            p
            for p in self.places
            if p.asset.name == "cabinet"
            and np.all(p.bounds[0, :2] <= item.bounds[0, :2])
            and np.all(p.bounds[1, :2] >= item.bounds[1, :2])
            and abs(p.bounds[1, 2] - item.bounds[0, 2]) < 1e-8
        ]
        self.support = support.name
        x = float((item.root[:3, 3] - base.root[:3, 3]) @ base.root[:3, 0])
        pose, raised = self._poses(item, x)
        for side, site in zip(("left", "right"), _grasp_sites(item), strict=True):
            if not np.allclose(self.arm.points(pose)[side + "_contact"], site, atol=1e-7):
                raise ValueError("Finger sites do not match the placed object")
        self.jaws = [self.model.joint_names.index(k) for k in ("finger_joint1", "finger_joint2")]
        self.start = self.arm.coordinates("carry")
        self.start[self.jaws] = 0
        self.start[self.model.joint_names.index("torso")] += rng.uniform(-0.015, 0.015)
        session = self.arm.connect(
            [
                base,
                support,
                *(layout[name] for name in self.items),
                *([self.pad] if self.destination else []),
            ],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            **({"dense_pads": True, "iterations": 36} if self.item == extended.SPOON else {}),
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()
        self.moves = []

        def move(q, n, closed):
            target = self.arm.coordinates(q)
            if not closed:
                target[self.jaws] = 0
            self.moves.append((target, n, closed))

        move(raised, 175, False)
        move(pose, 200, False)
        move(pose, 75, True)
        move(raised, 200, True)
        if self.destination:
            goal = float((self.receiver.root[:3, 3] - base.root[:3, 3]) @ base.root[:3, 0])
            low, high = self._poses(item, goal)
            # Release small fruit near the support instead of dropping it
            # from rim height. The path check treats the rim as an obstacle.
            low["torso"] += (
                self.floor + 0.001 if self.specimen else self.receiver.asset.bounds[1, 2] + 0.009
            )
            move(high, 325, True)
            move(low, 200, True)
            move(low, 75, False)
            move(high, 200, False)
            move(high, 125, False)
        else:
            move(raised, 925, True)
        self.steps = sum(n for _, n, _ in self.moves)

    def plan_grasp(self, point, dz, rise, bend):
        """Refit the grasp to the measured pickup and preserve the release height."""
        item = next(p for p in self.places if p.name == self.item)
        shift = self.arm.base.root[:3, :3].T @ (point - item.center)
        torso = self.model.joint_names.index("torso")
        self.moves = [(q.copy(), n, closed) for q, n, closed in self.moves]
        for i, (q, _, _) in enumerate(self.moves):
            if i in (1, 2):
                if np.linalg.norm(shift[:2]) > 1e-6:
                    pose = dict(zip(self.model.joint_names, q, strict=True))
                    q[:] = self.arm.coordinates(_adjust(self.arm.rig, pose, shift[0], shift[1]))
                q[torso] += dz + shift[2]
            elif self.destination and i in (5, 6):
                q[torso] += dz
            else:
                q[torso] += rise

    def _poses(self, item, x):
        """Fit catalog wrist templates to the selected object's opposing sites."""
        rig = self.arm.rig
        near, high, origin = ("grasp", "lift", -0.16) if x < 0 else ("serve", "lower", 0.16)
        low = _adjust(rig, rig.poses[near], x - origin)
        left, right = _grasp_sites(item)
        half = np.linalg.norm(left - right) / 2
        low["torso"] += left[2] - self.arm.points(low)["left_contact"][2]
        low["finger_joint1"] = half - 0.038
        low["finger_joint2"] = -low["finger_joint1"]
        return low, _adjust(rig, rig.poses[high], x - origin)

    def teacher(self, grip_n, stationary=False):
        start = self.start
        for end, n, grasp in [(start, self.steps, False)] if stationary else self.moves:
            for i in range(1, n + 1):
                u = i / n
                ref = start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))
                rate = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT))
                yield track(self, ref, rate, grip_n if grasp else None)
            start = end


def track(station, ref, rate, grip_n):
    """Computed-torque tracking with independent force control while gripping."""
    state = station.world.observe()
    q, v = state["arm.q"], state["arm.v"]
    drive = getattr(station, "drive", None)
    model = station.model
    if hasattr(station, "wheel_origin"):
        target = ref.copy()
        target[drive.wheels] += station.wheel_origin
        effort = drive.torques(q, v, target, rate)
    else:
        if drive:
            model = drive.arm.physics
            ref, rate = drive.reference(ref), drive.reference(rate)
        mass, bias, *_ = dynamics(model.arm, q, v)
        effort = bias + mass @ (85**2 * (ref - q) + 170 * (rate - v))
        if drive:
            effort = drive.torques(effort)
    if grip_n is not None:
        center = 0.0
        if getattr(station, "specimen", None) and station.destination:
            # Regulate the midpoint as well as the squeeze. Free drift of
            # both fingers pushes a round object sideways when they reopen.
            center = np.clip(effort[station.jaws].mean(), -grip_n / 2, grip_n / 2)
        effort[station.jaws] = [center - grip_n, center + grip_n]
    return np.clip(effort, -station.model.effort, station.model.effort)
