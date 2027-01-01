"""Physical route assembly, interrupted movements, sensor visibility and replay."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import routines, tasks
from roboscenario.kitchen import DT, action_info, route_checks, trials
from roboscenario.kitchen.appliance_jobs import ROUTES
from roboscenario.kitchen.cameras import covered, route_views
from roboscenario.kitchen.review import chassis_pose
from roboscenario.kitchen.route import Crossing
from roboscenario.kitchen.station import build_station
from roboscenario.workspace_runs import _player


@pytest.mark.parametrize("name", ROUTES)
def test_one_drive_and_three_bodies_in_the_selected_room(name):
    ((action, seed, _),) = routines.CONTINUOUS[name]
    row = tasks.shuffle(seed, action)
    assert action == name and row["object"] == ROUTES[name].target
    route = build_station(seed, **tasks.resolve(action, row["object"], seed))
    assert route.room == row["scene"]
    assert all(plan.room == route.room and plan.design == row["design"] for plan in route.stops)
    assert len(route.segments) == 2 * len(route.stops) - 1
    assert len(route.bodies) == len(set(route.bodies)) == 3
    assert len(route.model.joint_names) == 12
    assert len(route.drive.arm.physics.joint_names) == 15
    assert len({p.name for p in route.places}) == len(route.places)
    for body in route.bodies:
        assert route.world.key(body + ".body", "position") in route.initial["state"]
    state = route.initial["state"]
    reset = {
        field: np.array([[state[route.world.key(name + ".body", field)] for name in route.bodies]])
        for field in ("position", "velocity", "rotation", "angular_momentum")
    }
    reset["fixture_q"] = np.array([[state[route.world.key(key, "q")] for key in route.fixtures]])
    assert route_checks._matches_reset(route, reset)
    # The last article and controls must be in the same kitchen from tick zero.
    for field, index in (("position", (0, -1, 2)), ("fixture_q", (0, -1))):
        bad = reset[field].copy()
        bad[index] += 0.01
        assert not route_checks._matches_reset(route, dict(reset, **{field: bad}))
    surfaces = trials._fixture_surfaces(route)
    assert {route.items[s.channel] for s in surfaces.values()} == set(route.items) - set(
        route.bodies
    )
    for index, surface in surfaces.items():
        assert route.fixtures[index] == route.items[surface.channel]
        assert surface.key == f"fixture.{index}.q"
    ticks, wheels = 0, route.start[:2]
    for i, (start, plan, origin) in enumerate(route.segments):
        assert start == ticks and start % 25 == 0
        assert isinstance(plan, Crossing) == bool(i % 2)
        np.testing.assert_allclose(origin + plan.start[:2], wheels)
        wheels = plan.path[plan.moves[-1][0], :2] + origin
        ticks += plan.steps
    assert ticks == route.steps
    if name == "clean_after_dinner":
        rinse, carry, clear, wash = route.stops
        assert rinse.plate == carry.plate
        assert rinse.plate.name == wash.plate.name
        assert wash.plate not in route.places
        np.testing.assert_allclose(carry.landing, wash.plate.center)
        release = carry.moves[-3][0]
        np.testing.assert_allclose(carry.path[release, :2] * carry.drive.radius, -0.010)
        # The nominal path reaches the unloaded extension. The teacher
        # corrects this after the plate shifts the rim.
        extension = wash.moves[len(wash.opening_moves) + 3][0]
        end = np.cumsum([ticks for _, ticks, _ in wash.moves])
        after_carry = np.searchsorted(end, wash.carry_end, side="right")
        approach, regrasp = wash.moves[after_carry + 2 : after_carry + 4]
        assert wash.rack_return == after_carry + 2
        assert approach[0] == regrasp[0] and not approach[2] and regrasp[2]
        np.testing.assert_allclose(wash.path[regrasp[0]], wash.path[extension])
        assert set(clear.bodies) | {wash.plate.name} == set(route.bodies)
    else:
        stock, fill, heat = route.stops
        assert route.bodies == (stock.bottle.name, fill.load.name, heat.bowl.name)
        # Empty reach and loaded withdrawal must distribute the wrist
        # correction over the stroke rather than jerk the wheels at one end.
        for i in (12, 23):
            start, end = stock.moves[i - 1][0], stock.moves[i][0]
            wheels = stock.path[start : end + 1, :2]
            assert np.linalg.norm(wheels[-1] - wheels[0]) > 0.1
            np.testing.assert_allclose(wheels, np.linspace(wheels[0], wheels[-1], len(wheels)))
    control = route.teacher(route.grip_n)
    for _ in range(3):
        effort = next(control)
        assert effort.shape == (12,) and (abs(effort) <= route.model.effort).all()
        state = route.world.step({"arm.effort": np.r_[effort, 0, 0, 0]})
        assert not state["arm.effort"][-3:].any()
    assert route.world.state_dict()["warm_start"]["contacts"]


def _cleanup_route(seed):
    action = "clean_after_dinner"
    row = tasks.shuffle(seed, action)
    return build_station(seed, **tasks.resolve(action, row["object"], seed))


@pytest.fixture(scope="module")
def u_shaped_cleanup():
    return _cleanup_route(3406)


@pytest.mark.parametrize("seed, blocked", [(3404, 0), (3406, 1)])
def test_basin_reach_keeps_the_elbow_above_the_dishwasher(seed, blocked, u_shaped_cleanup):
    from copy import copy

    from roboscenario.kitchen.outcomes import _clear
    from roboscenario.kitchen.rinse import _plate_parking
    from roboscenario.kitchen.transfers import _park

    route = u_shaped_cleanup if seed == 3406 else _cleanup_route(seed)
    rinse, carry, _, wash = route.stops
    sink = rinse.component[0]
    poses = list(_plate_parking(sink, np.array(carry.plate.center), carry.landing))
    parked = np.linalg.inv(sink.root) @ [*carry.arm.base.center, 1]
    np.testing.assert_allclose(parked[:2], poses[blocked + 1])
    # Both stands are to the right. Finish braking before lowering the
    # plate and recover the remaining travel after opening the gripper.
    lower = carry.moves[-5][0]
    release = carry.moves[-3][0]
    np.testing.assert_allclose(carry.path[lower : release + 1, :2] * carry.drive.radius, -0.008)
    np.testing.assert_allclose(carry.path[-1, :2], 0.0)

    # The loft midpoint and the U-shaped room's balanced reach both solve
    # wrist IK. Each puts an arm link through the raised top at the grasp.
    probe = copy(carry)
    probe.drive = None
    probe.places = (wash.component[0],)
    lift = carry.moves[3][0]
    assert _clear(probe, dict(q=carry.path[: lift + 1]), moving=(), stride=1)
    base = _park({p.name: p for p in carry.places}, sink, poses[blocked])
    probe._mount(base)
    probe._carry(carry.plate.center, base, 0.105)
    grasp = probe.moves[1][0]
    assert not _clear(probe, dict(q=probe.path[[grasp]]), moving=(), stride=1)


def test_route_audit_covers_each_supported_kitchen_and_checks_each_arrival(u_shaped_cleanup):
    audit = runpy.run_path(str(Path(__file__).parents[1] / "scripts/audit_kitchen_routes.py"))
    for action in ROUTES:
        seeds = list(audit["matrix"](action))
        cases = [tasks.draw_target(seed, action)[:2] for seed in seeds]
        expected = {
            (room, size)
            for room in tasks.kitchen_templates(action)
            for size in tasks.kitchen_sizes(action)
        }
        assert len(cases) == len(expected) and set(cases) == expected

    route = u_shaped_cleanup
    legs = list(audit["inspect_route"](route, 125))
    assert [leg["destination"] for leg in legs] == list(route.sequence[1:])
    assert all(leg["arrived"] and leg["clear"] and leg["distance_m"] > 0 for leg in legs)
    # A stride longer than a move must still sample every turn and its endpoint.
    trace = audit["samples"](route, 1, 100_000)
    _, crossing, origin = route.segments[1]
    np.testing.assert_allclose(trace["q"][:, :2], crossing.path[:, :2] + origin)
    np.testing.assert_allclose(
        route.drive.root(trace["odometry"][-1]), route.stops[1].arm.base.root, atol=1e-8
    )
    with pytest.raises(SystemExit, match="2"):
        audit["main"](["--task", "prepare_breakfast", "--stride", "0"])


@pytest.mark.parametrize(
    "seed,room", [(3522, "family_peninsula"), (3574, "galley"), (3643, "wet_island")]
)
def test_compact_aisle_turns_before_reaching_the_obstacle(seed, room):
    audit = runpy.run_path(str(Path(__file__).parents[1] / "scripts/audit_kitchen_routes.py"))
    route = _cleanup_route(seed)
    assert route.room == room and route.design["recipe"]["size"] == "compact"
    # A pivot at the last approach would clip a cabinet, wall or refrigerator.
    # The extra leg allows the turn in the open part of the aisle.
    _, crossing, origin = route.segments[-2]
    assert isinstance(crossing, Crossing)
    assert len(crossing.moves) >= 9
    wheels = crossing.path[:, :2] + origin
    low, high = route.model.limits[:2].T
    assert np.all((low <= wheels) & (wheels <= high))
    legs = list(audit["inspect_route"](route, 10))
    assert len(legs) == 3 and all(leg["arrived"] and leg["clear"] for leg in legs)


def test_wrist_clears_the_raised_dishwasher_on_the_return_to_the_sink(u_shaped_cleanup):
    from roboscenario.kitchen.outcomes import _clear

    route = u_shaped_cleanup
    _, leg, _ = route.segments[3]
    assert isinstance(leg, Crossing)
    start = route.stops[1].arm.base.root
    retreat, fold = (leg.path[i] for i, _, _ in leg.moves[:2])
    distance = -retreat[0] * route.drive.radius
    assert retreat[0] == pytest.approx(retreat[1])
    assert 0.32 < distance <= 0.44

    def clear(d):
        root = start.copy()
        root[:3, 3] += d * start[:3, 1]
        q = np.linspace(retreat, fold, 129)
        trace = dict(q=q, base_root=np.broadcast_to(root, (len(q), 4, 4)))
        return _clear(route, trace, moving=(), stride=1)

    # Both end poses fit. A fingertip clips the top edge partway through
    # the fold at the regular setback in this U-shaped kitchen.
    assert not clear(0.32)
    assert clear(distance)


@pytest.mark.parametrize("extension", [0.297, 0.3103, 0.3136])
def test_basket_grasp_uses_measured_extension_after_loading(extension):
    from roboscenario.kitchen.dishwasher import LoadDishwasher

    plan = object.__new__(LoadDishwasher)
    plan.rack_return = 1
    plan.items = ("dishwasher.door", "side_plate", "dishwasher.rack")
    state = {"dishwasher.rack.q": 0.0}
    plan.world = SimpleNamespace(observe=lambda: state, key=lambda name, field: f"{name}.{field}")
    plan.moves = [(16, 475, False), (24, 175, False), (24, 125, True), (54, 550, True)]
    moves = plan._loaded_rack_moves()
    assert next(moves) == plan.moves[0]
    state["dishwasher.rack.q"] = extension
    approach, close, push = moves
    assert approach[0] == close[0] and push == plan.moves[-1]
    assert approach[1:] == (175, False) and close[1:] == (125, True)
    assert (push[0] - close[0]) * 0.01 == pytest.approx(extension + 0.0025)
    assert plan.moves[1][0] == 24


def test_retro_refrigerator_shelf_reach_keeps_shoulder_within_speed_limit():
    seed = 3403
    recipe = tasks.shuffle(seed, "prepare_breakfast")
    request = tasks.resolve("retrieve_bottle", "bottle", seed)
    request.update(room=recipe["scene"], design=recipe["design"])
    plan = build_station(seed, **request, rolling=True)
    assert plan.item == "refrigerator_retro.door"
    for i, loaded in ((14, False), (21, True)):
        start = plan.moves[i - 1][0]
        end, ticks, grasp = plan.moves[i]
        assert grasp is loaded and ticks % 25 == 0
        path = plan.path[start : end + 1, 3:10]
        # Bound the piecewise-linear IK path at the quintic's peak rate.
        peak = 1.875 * (end - start) / (ticks * DT)
        assert np.all(abs(np.diff(path, axis=0)) * peak < plan.model.speed[3:10])


def test_long_dish_transfer_parks_within_reach_of_both_rims():
    # The prep island stand sits more than 1.2 m from the faucet. A
    # halfway parking point puts joint4 outside its physical limits.
    seed, name = 3403, "clean_after_dinner"
    row = tasks.shuffle(seed, name)
    route = build_station(seed, **tasks.resolve(name, row["object"], seed))
    rinse, carry, _, wash = route.stops
    a, b = np.asarray(rinse.plate.center)[:2], np.asarray(wash.plate.center)[:2]
    base = np.asarray(carry.arm.base.center)[:2]
    assert np.linalg.norm(a - b) > 1.2
    assert np.linalg.norm(a - base) == pytest.approx(np.linalg.norm(b - base))
    assert np.all(carry.path >= carry.model.limits[:, 0])
    assert np.all(carry.path <= carry.model.limits[:, 1])

    # With a free basket the bottom of the tilted plate rolls the rack
    # another 10–14 mm toward the robot. Follow it before releasing, then
    # withdraw to the original overhead pose with both fingers open.
    end = np.cumsum([ticks for _, ticks, _ in wash.moves])
    transfer = [m for t, m in zip(end, wash.moves) if wash.carry_start < t <= wash.carry_end]
    hover, lower, release, withdraw, _ = transfer[-5:]
    assert hover[2] and lower[2] and not release[2] and not withdraw[2]
    assert lower[0] == release[0]

    def wrist(move):
        q = dict(zip(wash.model.joint_names, wash.path[move[0]], strict=True))
        return (wash.arm.base.root @ wash.arm.rig.site_frames(q)["wrist"])[:3, 3]

    descent = wash.component[0].root[:3, :3].T @ (wrist(lower) - wrist(hover))
    assert abs(descent[0]) < 1e-6 and -0.014 <= descent[1] <= -0.010 and descent[2] < -0.5
    np.testing.assert_allclose(wrist(withdraw), wrist(hover), atol=1e-6)


def test_plate_must_settle_between_the_stand_crossbars(monkeypatch):
    from roboscenario.kitchen import rinse

    plate = SimpleNamespace(center=np.array([1.1, 0.2, 0.71]))
    station = SimpleNamespace(plate=plate, landing=np.array([0.0, 0.0, 0.9144]))
    root = np.tile(station.landing, (160, 1))
    root[:40] = plate.center
    root[40:80, 2] += 0.12
    rotation = np.tile(np.eye(3), (160, 1, 1))
    jaw = np.zeros((160, 1, 2))
    jaw[:100] = 4
    support = np.ones((160, 1))
    support[40:80] = 0
    data = dict(jaw_n=jaw, support_n=support, contact_n=np.zeros(160))
    monkeypatch.setattr(rinse, "plate_roots", lambda *_: (root, rotation))
    monkeypatch.setattr(rinse, "_clear", lambda *_: True)
    assert rinse.StagePlate.score(station, data)["passed"]
    # A 6 mm crossbar lifts the centre by about 3 mm when one edge
    # catches on it. The plate may settle correctly and then tip.
    root[145:, 2] += 0.0028
    assert not rinse.StagePlate.score(station, data)["passed"]
    root[145:, 2] = station.landing[2]
    angle = np.deg2rad(2)
    c, s = np.cos(angle), np.sin(angle)
    rotation[145:] = [[1, 0, 0], [0, c, -s], [0, s, c]]
    assert not rinse.StagePlate.score(station, data)["passed"]


def test_breakfast_keeps_the_bottle_clear_of_the_microwave_and_its_door():
    from dataclasses import replace

    import roboassets as ra

    from roboscenario.kitchen.microwave import _clear, park_microwave
    from roboscenario.kitchen.microwave_storage import _bay, _transfer_bay

    seed = 3401
    row = tasks.shuffle(seed, "prepare_breakfast")
    assert row["scene"] == "one_wall"
    room = ra.cooking_setup(ra.kitchen(**row["design"]["recipe"]).places)
    pickup = (0.391, -0.078)
    # The first opening position has no space for the bowl. The next one
    # fits the standalone task but occupies the refrigerator landing.
    places, _, first, _, _ = park_microwave(room, wide=True)
    assert _transfer_bay(places, first, pickup, None) is None
    _, _, standalone, _, _, _ = _bay(room, pickup)
    route = build_station(seed, **tasks.resolve("prepare_breakfast", row["object"], seed))
    stock, _, heat = route.stops
    bottle = replace(stock.bottle, center=tuple(stock.landing))
    oven, _ = heat.component
    assert not _clear(standalone, [bottle])
    assert _clear(oven, [bottle])
    assert np.linalg.norm(heat.landing - stock.landing) >= 0.15

    # A wide prep counter supports both the offset housing and the bowl.
    counter = next(p for p in room if p.name == heat.pickup_support)
    for item in (oven, heat.bowl):
        low, high = item.bounds
        assert low[2] == pytest.approx(counter.bounds[1, 2])
        assert np.all(low[:2] >= counter.bounds[0, :2])
        assert np.all(high[:2] <= counter.bounds[1, :2])


def test_corner_microwave_leaves_wrist_clearance_on_both_passes():
    seed = 3503
    recipe = tasks.shuffle(seed, "prepare_breakfast")
    piece = tasks.shuffle(seed, "heat_breakfast")
    request = tasks.resolve("heat_breakfast", piece["object"], seed)
    request.update(room=recipe["scene"], design=recipe["design"])

    def landing(rolling):
        plan = build_station(seed, **request, rolling=rolling)
        unit, _ = plan.component
        cameras = {m.name: m.eye_m for m in plan.arm.base.asset.sensors}
        assert cameras["onboard"][1] == pytest.approx(0 if rolling else -0.30)
        assert cameras["wrist"][2] == pytest.approx(-0.048 if rolling else -0.038)
        return np.linalg.solve(unit.root, [*plan.turntable, 1])[:3]

    # The alternate kitchen used a deeper landing. Preserve the isolated
    # task and allow more space for the wrist when driving between stations.
    parked, rolling = landing(False), landing(True)
    np.testing.assert_allclose(parked[[0, 2]], rolling[[0, 2]])
    assert parked[1] == pytest.approx(-0.080)
    assert rolling[1] == pytest.approx(-0.097)


@pytest.mark.parametrize("seed", [3501, 3503])
def test_return_grasp_tracks_settled_ramekin_on_rotated_worktops(seed):
    recipe = tasks.shuffle(seed, "prepare_breakfast")
    piece = tasks.shuffle(seed, "heat_breakfast")
    request = tasks.resolve("heat_breakfast", piece["object"], seed)
    request.update(room=recipe["scene"], design=recipe["design"])
    plan = build_station(seed, **request, rolling=True)
    path = plan.path.copy()
    # The open gripper can clip a rim displaced by only five millimetres.
    shift = np.array([0.00535, -0.00098, 0])
    center = plan.turntable + plan.arm.base.root[:3, :3] @ shift
    aligned = plan._return_path(center)
    np.testing.assert_array_equal(plan.path, path)
    a = plan.return_carry
    np.testing.assert_array_equal(aligned[: a + 1], path[: a + 1])
    np.testing.assert_array_equal(aligned[a + 36 :], path[a + 36 :])
    np.testing.assert_array_equal(aligned[:, :3], path[:, :3])
    np.testing.assert_array_equal(aligned[:, -2:], path[:, -2:])

    def wrist(q):
        pose = dict(zip(plan.model.joint_names, q, strict=True))
        return plan.arm.rig.site_frames(pose)["wrist"]

    for index in (a + 8, a + 12, a + 24):
        expected = wrist(path[index]).copy()
        expected[:3, 3] += shift
        np.testing.assert_allclose(wrist(aligned[index]), expected, atol=1e-8, rtol=0)


def test_continuity_uses_measured_commands_and_objects():
    from roboscenario.kitchen.rolling import RollingDrive

    drive = object.__new__(RollingDrive)
    drive.wheels, drive.radius, drive.track = [0, 1], 0.10, 0.40
    route = SimpleNamespace(
        drive=drive, steps=2, start=np.zeros(2), model=SimpleNamespace(effort=np.ones(2))
    )
    data = dict(
        q=np.array([[0.0, 0.0], [0.012, 0.012], [0.0, 0.0]]),
        v=np.array([[0.0, 0.0], [3.0, 3.0], [-3.0, -3.0]]),
        effort=np.zeros((2, 2)),
        position=np.zeros((3, 1, 3)),
        velocity=np.zeros((3, 1, 3)),
        contact_n=np.zeros(3),
        odometry=np.array([[0, 0, 0], [0, -0.0012, 0], [0, 0, 0]]),
    )
    assert route_checks._continuous(route, data) is None
    assert action_info(route, data["q"])["base_travel_m"] == pytest.approx(0.0024)
    for field, index, failure in [
        ("odometry", (1, 0), "wheel_slip"),
        ("position", (1, 0, 2), "state_discontinuity"),
        ("effort", (1, 0), "motor_overload"),
        ("contact_n", 1, "incidental_contact"),
    ]:
        altered = data[field].copy()
        altered[index] += 2
        assert route_checks._continuous(route, {**data, field: altered}) == failure
    assert (
        route_checks._continuous(route, dict(data, effort=data["effort"][:1])) == "incomplete_route"
    )


def test_crossing_rejects_a_disturbed_load_key_or_finger_contact():
    import roboassets as ra
    from roboassets.solids import body_frame

    from roboscenario.kitchen.loading import side_plate

    plate = ra.Place("plate", side_plate())
    route = SimpleNamespace(
        items=["plate", "sink.tap"], fixtures=["sink.tap"], bodies=["plate"], places=[plate]
    )
    crossing = object.__new__(Crossing)
    orientation = body_frame(plate.asset)[0][:3, :3]
    trace = dict(
        fixture_q=np.zeros((10, 1)),
        support_n=np.ones((10, 1)),
        jaw_n=np.zeros((10, 2, 2)),
        position=np.zeros((10, 1, 3)),
        rotation=np.tile(orientation, (10, 1, 1, 1)),
    )

    def failure(**updates):
        return route_checks._undisturbed(route, dict(trace, **updates), crossing, slice(0, 10), {})

    assert failure() is None
    # Checking just the latest crossing would miss a slow enough slide.
    # A deliberate placement establishes a new origin for later crossings.
    sliding = trace["position"].copy()
    sliding[:, 0, 0] = np.arange(10) * 0.0005
    slipped = dict(trace, position=sliding)
    check = route_checks._undisturbed
    assert check(route, slipped, crossing, slice(0, 6), {}) is None
    assert check(route, slipped, crossing, slice(5, 10), {}) == "displaced_plate"
    assert check(route, slipped, crossing, slice(5, 10), {"plate": 5}) is None
    creeping = dict(trace, fixture_q=np.arange(10)[:, None] * 0.00015)
    assert check(route, creeping, crossing, slice(0, 6), {}) is None
    assert check(route, creeping, crossing, slice(5, 10), {}) == "unexpected_motion_sink.tap"
    for field, index, value, reason in [
        ("fixture_q", (3, 0), 0.05, "unexpected_motion_sink.tap"),
        ("jaw_n", (4, 0, 1), 1.0, "unexpected_contact_plate"),
        ("support_n", (3, 0), 0.0, "displaced_plate"),
        ("position", (2, 0, 2), 0.01, "displaced_plate"),
        ("rotation", (4, 0), -orientation, "displaced_plate"),
    ]:
        array = trace[field].copy()
        array[index] = value
        assert failure(**{field: array}) == reason


def test_upright_cup_and_water_follow_the_vessel_not_the_inertia_axes():
    import roboassets as ra
    from roboassets.solids import body_frame

    from roboscenario.kitchen.controls import filled_cup

    cup = ra.Place("cup", ra.load("cortado_mug", fidelity="L1"))
    route = SimpleNamespace(items=["cup"], bodies=["cup"], fixtures=[], places=[cup])
    # The handle shifts the mass centre. A quarter turn about the vertical
    # leaves the cup upright and the water centred over the foot.
    frame = body_frame(cup.asset)[0]
    rotations = np.array([np.eye(3), np.eye(3), [[0, -1, 0], [1, 0, 0], [0, 0, 1]]])
    roots = np.array([[0.0, 0.0, 0.75], [0.0, 0.0, 0.75], [0.002, 0.0, 0.75]])
    data = dict(
        support_n=np.ones((3, 1)),
        jaw_n=np.zeros((3, 1, 2)),
        position=(roots + rotations @ frame[:3, 3])[:, None],
        rotation=(rotations @ frame[:3, :3])[:, None],
    )
    crossing = object.__new__(Crossing)
    assert route_checks._undisturbed(route, data, crossing, slice(0, 3), {}) is None
    _, surface, axes = filled_cup(
        data,
        0,
        cup.asset,
        np.array([0.0, 100.0, 100.0]),
        name="water",
        radius=0.026,
        color=(96, 196, 239),
    )
    assert surface[0, 2] < 0
    np.testing.assert_allclose(surface[1:, :2], roots[1:, :2], atol=1e-9)
    assert surface[1, 2] == pytest.approx(surface[2, 2]) and surface[1, 2] > 0.75
    np.testing.assert_allclose(axes, rotations, atol=1e-9)


def test_each_target_needs_its_own_recent_view():
    targets = ["fridge.door", "bottle", "sink.cold", "cup", "sink.cold"]
    ticks = list(range(200, 1001, 200))
    frames = [
        dict(tick=t - 150, sensors={"wrist": dict(visible_pixels={key: 8})})
        for t, key in zip(ticks, targets, strict=True)
    ]
    outcome = dict(route=[{}], passed=True, step_targets=targets, step_ticks=ticks)
    trial = dict(outcome=outcome, frames=frames)
    assert covered(trial, "bottle", set(targets))
    for frame in frames:
        frame["tick"] -= 1
        assert not covered(trial, "bottle", set(targets))
        frame["tick"] += 1
    assert not covered(trial, "bottle", set(targets) | {"hidden"})


@pytest.mark.parametrize("side", [-1, 0, 1])
def test_review_camera_follows_turns_but_ignores_the_torso_lift(side):
    root = np.eye(4)
    root[:3, 3] = [1.7, -0.8, 0]
    turn = np.array([[0, -1, 0, 1.5], [1, 0, 0, 2], [0, 0, 1, 0], [0, 0, 0, 1.0]])
    start = np.array(route_views((320, 200), root)["front"]["camera_to_world_cv"])
    moved = turn @ start
    moved[2, 3] += 0.25
    measured = chassis_pose(root, start, moved)
    np.testing.assert_allclose(measured, turn @ root, atol=1e-10)
    views = route_views((320, 200), root, microwave_side=side)
    assert views["room"] == route_views((320, 200), root)["room"]
    if side:
        eye = np.asarray(views["front"]["camera_to_world_cv"])[:3, 3]
        np.testing.assert_allclose(eye - root[:3, 3], [0.25 * side, 0.07, 1.62])
    for name, lens in views.items():
        view = route_views((320, 200), measured, microwave_side=side)[name]
        np.testing.assert_allclose(
            view["camera_to_world_cv"], turn @ lens["camera_to_world_cv"], atol=1e-9
        )


@pytest.mark.parametrize("side", [-1, 1])
def test_inspection_camera_crosses_to_the_rack_side_only_during_the_last_drive(side):
    root = np.eye(4)
    size = (320, 180)
    room = route_views(size, root)["room"]
    drive = dict(action="drive", start=100, end=200)

    def eye(tick):
        views = route_views(size, root, dishwasher=(side, drive), tick=tick)
        assert views["room"] == room
        return np.array(views["front"]["camera_to_world_cv"])[:3, 3]

    np.testing.assert_allclose(eye(0), [-0.31 * side, 0.09, 1.75])
    np.testing.assert_allclose(eye(250), [0.57 * side, 0.14, 1.50])
    np.testing.assert_allclose(eye(0), eye(100))
    np.testing.assert_allclose(eye(200), eye(250))
    np.testing.assert_allclose(eye(150), (eye(100) + eye(200)) / 2)
    assert np.linalg.norm(eye(101) - eye(100)) < 0.001
    assert np.linalg.norm(eye(200) - eye(199)) < 0.001


@pytest.mark.parametrize(
    ("source", "phase", "levels", "spans"),
    [
        ("sink", "water", [1, 1, 0], [(0, 50)]),
        ("sink", "water", [0, 1, 1], [(25, 75)]),
        ("espresso_machine", "espresso", [0, 1, 0, 1, 0], [(25, 50), (75, 100)]),
        ("sink", "water", [0, 0], []),
    ],
)
def test_player_uses_visible_flow_at_recorded_image_ticks(source, phase, levels, spans):
    from roboscenario.workspace_runs import _appliance_phases

    poses = [[0] * 11 + [0.3 + level * 0.48] for level in levels]
    data = dict(stride=25, motion={source + ".liquid_stream": poses}, outcome={"passed": True})
    assert list(_appliance_phases({}, data)) == [
        dict(phase=phase, start=a, end=b) for a, b in spans
    ]


@pytest.mark.parametrize("task", ["prepare_breakfast", "heat_breakfast"])
def test_player_uses_recorded_heating_interval(task):
    from roboscenario.workspace_runs import _appliance_phases

    ticks = [160, 910, 8410, 8500, 8600, 8700, 8800, 8900]
    meta = dict(task=task, hz=250)
    data = dict(outcome=dict(passed=True, step_ticks=ticks, effects={"heating_s": 30.0}))
    assert list(_appliance_phases(meta, data)) == [dict(phase="heat", start=910, end=8410)]
    ticks[2] -= 1
    assert not list(_appliance_phases(meta, data))


@pytest.mark.parametrize("task", ["clean_after_dinner", "wash_dinner_plate"])
def test_wash_check_does_not_restart_the_player_countdown(task):
    from roboscenario.workspace_runs import _appliance_phases

    meta = dict(task=task, hz=250)
    ticks = [17260, 18335, 18395, 21460, 23960, 25835]
    data = dict(outcome=dict(passed=True, step_ticks=ticks, effects={"cycle_s": 30.0}))
    assert list(_appliance_phases(meta, data)) == [
        dict(phase="wash", start=18335, end=21460),
        dict(phase="rinse", start=21460, end=23960),
        dict(phase="dry", start=23960, end=25835),
    ]
    assert not list(_appliance_phases(dict(meta, task="load_and_start_dishwasher"), data))
    ticks[-2] = None
    assert not list(_appliance_phases(meta, data))


def test_player_keeps_native_commands_and_exact_image_poses():
    data = dict(
        stride=1,
        steps=50,
        frames=[0, 25, 50],
        commands=list(range(50)),
        motion={"robot.base": list(range(51))},
    )
    view = _player(data)
    assert view["stride"] == 25
    assert view["motion"]["robot.base"] == data["frames"]
    assert len(view["commands"]) == 50 and len(data["motion"]["robot.base"]) == 51
    for frames in ([0], [0, 25, 49], [0, 20, 50], [0, 25]):
        other = dict(data, frames=frames)
        assert _player(other) is other


def test_player_checks_the_saved_view_and_full_trace(tmp_path):
    from roboscenario import workspace_runs
    from roboscenario.room_rgbd_capture import sha256

    uid = "d" * 32
    root = tmp_path / "episodes" / uid
    root.mkdir(parents=True)
    full = dict(
        stride=1,
        frames=[0, 25, 50],
        commands=list(range(50)),
        motion={"base": list(range(51))},
    )
    summary = dict(
        id=uid,
        scene="one_wall",
        task="clean_after_dinner",
        passed=True,
        control="teacher",
        channels=["wrist_rgb"],
    )
    for name, data, key in [
        ("replay", full, "replay_sha256"),
        ("manifest", {}, "capture_sha256"),
        ("player", _player(full), "player_sha256"),
    ]:
        path = root / f"{name}.json"
        workspace_runs._write(path, data)
        summary[key] = sha256(path)
    workspace_runs._write(root / "summary.json", summary)
    sensors = SimpleNamespace(register=lambda path: {})
    assert workspace_runs.read(tmp_path, uid, sensors)["motion"] == full["motion"]
    assert (
        workspace_runs.read(tmp_path, uid, sensors, player=True)["motion"]["base"] == full["frames"]
    )
    for filename in ("player.json", "replay.json"):
        path = root / filename
        original = path.read_bytes()
        path.write_bytes(b"{}")
        with pytest.raises(ValueError, match="changed recording"):
            workspace_runs.read(tmp_path, uid, sensors, player=True)
        path.write_bytes(original)
