from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.asset_room import generate


def test_replay_and_layout_diversity():
    seen = set()
    for seed in range(100):
        room = generate(seed, count=8)
        seen.add(tuple(p.name for p in room.furniture) + (room.furniture[-1].center,))
        assert len(room.objects) == 8
        assert len(room.tasks) == 19
    assert len(seen) == 100
    assert generate(8) == generate(8)


def test_invalid_clearance_and_support():
    room = generate(1)
    a, b, *rest = room.furniture
    with pytest.raises(ValueError, match="clearance"):
        replace(room, furniture=(a, replace(b, center=a.center), *rest)).validate()
    item = room.objects[0]
    with pytest.raises(ValueError, match="support"):
        replace(room, objects=(replace(item, center=(0, 0, 1.5)),)).validate()
    with pytest.raises(ValueError, match="overlaps"):
        replace(room, objects=(item, replace(item, name="duplicate"))).validate()


def test_simulated_goal_and_reset():
    room = generate(42, count=1)
    w = room.world(iterations=12)
    task = next(t for t in room.tasks if t.component == "bank.drawer_1")
    assert not task.success(w)
    initial = w.observe()
    action = w.key(task.component, "effort")
    w.step({action: 25}, steps=80)
    assert task.success(w)
    assert not any(t.success(w) for t in room.tasks if t != task)
    payload = w.key("item_0.body", "position")
    np.testing.assert_allclose(w.observe()[payload], initial[payload], atol=2e-4)
    w.reset()
    assert not task.success(w)
    np.testing.assert_array_equal(w.observe()[payload], initial[payload])


@pytest.mark.parametrize("height", [0.45, 0.95, 1.2])
def test_placements_and_lift_thresholds_follow_the_table(height):
    room = generate(8, count=4, table_height=height)
    world = room.world()
    initial = world.observe()
    for obj in room.objects:
        assert obj.bounds[0, 2] == pytest.approx(height)
        goal = next(t for t in room.tasks if t.name == f"lift_{obj.name}")
        z = initial[world.key(goal.component, goal.field)][2]
        assert goal.goal == pytest.approx(z + 0.10)
        assert not goal.success(world)


def test_table_leaves_lift_clearance():
    with pytest.raises(ValueError, match="lift goal"):
        generate(8, table_height=2.75)


def test_custom_room_uses_assembled_mechanism():
    import roboassets as ra

    model = ra.assemble("custom", ra.elements.sideboard_parts(width=0.70))
    pool = ("vase", "book", "thermos", "sponge")
    room = generate(42, fixtures={"store": model, "linen": ra.dishwasher()}, item_kinds=pool)
    assert all(o.asset.name in pool for o in room.objects)
    assert next(p for p in room.furniture if p.name == "store").asset is model
    world = room.world()
    world.step({world.key("store.right_door", "effort"): 12}, steps=160)
    assert [t.component for t in room.tasks if t.success(world)] == ["store.right_door"]
    world.reset()
    assert not any(t.success(world) for t in room.tasks)


def test_reject_invalid_customizations():
    import roboassets as ra

    for fixtures in ({"misc": ra.oven()}, {"bank": ra.item("can")}):
        with pytest.raises(ValueError, match="fixture"):
            generate(fixtures=fixtures)
    for pool in ((), ("unknown",)):
        with pytest.raises(ValueError, match="item kinds"):
            generate(item_kinds=pool)
    with pytest.raises(ValueError, match="clearance|bounds"):
        generate(fixtures={"store": ra.sideboard(width=1.24)})


def test_named_catalog_room():
    import roboassets as ra

    pool = ("apple", "tea_tin", "honey_jar", "soup_bowl")
    fixtures = {"store": "split_locker", "linen": "parts_drawers"}
    room = generate(7, fixtures=fixtures, item_kinds=pool)
    assert all(p.asset == ra.load(p.asset.name) for p in room.objects)
    assert {p.name: p.asset.name for p in room.furniture if p.name in fixtures} == fixtures
    world = room.world()
    world.step({world.key("store.door_1", "effort"): 15}, steps=180)
    assert [t.component for t in room.tasks if t.success(world)] == ["store.door_1"]
    for invalid in ({"store": "pear"}, {"store": "not_in_catalog"}, ["store"]):
        with pytest.raises(ValueError, match="fixture"):
            generate(7, fixtures=invalid)


def test_local_collision_detail_and_functional_fixture():
    import roboassets as ra

    options = dict(
        count=3, fixtures={"cold": ra.load("refrigerator", fidelity="L2")}, item_kinds=("cup",)
    )
    room = generate(42, **options, detail_near=("item_0", 0.20))
    assert [p.asset.fidelity for p in room.objects] == ["L1", "L0", "L0"]
    assert [p.center for p in room.objects] == [p.center for p in generate(42, **options).objects]
    world = room.world(fixture_contacts=True)
    before = world.observe()
    goal = next(t for t in room.tasks if t.name == "lift_item_0")
    assert goal.goal == pytest.approx(before[world.key("item_0.body", "position")][2] + 0.10)
    temp = world.key("cold.inside", "temperature")
    assert world.step(steps=2)[temp] < before[temp]
    world.reset()
    assert world.observe()[temp] == before[temp]


def test_explicit_models_and_bad_detail_options():
    import roboassets as ra

    model = ra.load("tumbler", fidelity="L1")
    assert generate(6, count=1, item_kinds=(model,)).objects[0].asset is model
    for arg in ("item_0", ("unknown", 1), ("item_0", -1)):
        with pytest.raises(ValueError, match="detail_near"):
            generate(6, detail_near=arg)
    for model in (ra.load("napkin", fidelity="L3"), ra.load("oven")):
        with pytest.raises(ValueError, match="item kinds"):
            generate(6, item_kinds=(model,))


def test_size_transfer_and_hinged_chest():
    import roboassets as ra

    capacities = []
    centers = []
    for entry in ra.search("salad_bowl", family="mixing_bowls"):
        room = generate(
            42,
            count=1,
            item_kinds=(entry.name,),
            fixtures={"store": "toy_chest_420mm"},
            detail_near=("item_0", 0.2),
        )
        centers.append(room.objects[0].center)
        capacities.append(room.objects[0].asset.radial.capacity)
    assert len(capacities) == 5 and min(np.diff(capacities)) > 0
    np.testing.assert_allclose(np.ptp(centers, axis=0), 0, atol=1e-12)
    world = room.world()
    lid = next(task for task in room.tasks if task.component == "store.open")
    world.step({world.key("store.open", "effort"): 12.0}, steps=60)
    assert lid.success(world)
    world.reset()
    assert not lid.success(world)


def test_nearby_compound_pin_and_paired_drive():
    import roboassets as ra

    room = generate(
        42,
        count=3,
        item_kinds=("fork_pin",),
        fixtures={"store": ra.load("parallel_gripper", fidelity="L2")},
        detail_near=("item_0", 0.20),
    )
    assert [p.asset.compound for p in room.objects] == [True, False, False]
    world = room.world()
    position = world.key("item_0.body", "position")
    start = world.observe()[position].copy()
    lift = next(t for t in room.tasks if t.name == "lift_item_0")
    assert lift.goal == pytest.approx(start[2] + 0.10)
    state = world.step({world.key("store.left", "effort"): 1.0}, steps=30)
    assert state[world.key("store.right", "q")] > 0
    assert state[world.key("store.right", "q")] == pytest.approx(
        state[world.key("store.left", "q")]
    )
    np.testing.assert_allclose(state[position], start, atol=5e-4)
    world.reset()
    assert world.observe()[world.key("store.right", "q")] == 0
    for item in (ra.load("fork_pin"), "fruit"):
        scene = generate(2, count=1, item_kinds=(item,), detail_near=("item_0", 1))
        assert scene.objects[0].asset.fidelity == "L0"


def test_reference_sites_follow_fixture_and_free_body():
    import roboassets as ra

    carton = ra.reference("milk_carton", texts={"label": "LAIT"})
    room = generate(42, count=2, item_kinds=(carton,), fixtures={"store": ra.reference("drawer")})
    world = room.world()
    initial = room.interaction_points()
    assert room.objects[0].asset is carton
    assert "item_1.fold" in initial
    world.step({world.key("store.drawer_0", "effort"): 25}, steps=100)
    moved = room.interaction_points(world)
    np.testing.assert_allclose(moved["item_0.body"], initial["item_0.body"], atol=2e-4)
    travel = world.observe()[world.key("store.drawer_0", "q")]
    assert travel > 0.3
    np.testing.assert_allclose(
        moved["store.handle"] - initial["store.handle"], [0, -travel, 0], atol=1e-8
    )


def test_selective_camera_detail():
    import roboassets as ra

    for dep in ("robographics", "PIL", "qrcode", "barcode"):
        pytest.importorskip(dep)
    room = generate(42, count=2, item_kinds=(ra.reference("milk_carton"),))
    world = room.world()
    view = room.visuals(background=("item_1",), label_resolution=256, wear=0.1, seed=3)
    view.update(world)
    assert "item_0.print.label" in view.markings
    assert "item_1.print.label" not in view.markings
    assert not room.visuals(label_resolution=0).markings


def test_component_transfer_and_moving_storage_site():
    import roboassets as ra

    spans = []
    for grip in ("palm", "tee", "loop", "raised"):
        tool = ra.load("dough_scraper_" + grip, fidelity="L1")
        room = generate(42, count=1, item_kinds=(tool,), fixtures={"store": "cutlery_feet_pullout"})
        world = room.world()
        before = room.interaction_points(world)
        world.step({world.key("store.drawer", "effort"): 18}, steps=160)
        points = room.interaction_points(world)
        np.testing.assert_allclose(
            points["store.floor"] - before["store.floor"], [0, -0.208, 0], atol=1e-7
        )
        span = np.linalg.norm(points["item_0.grip"] - points["item_0.tip"])
        assert span == pytest.approx(np.linalg.norm(before["item_0.grip"] - before["item_0.tip"]))
        spans.append(span)
        assert next(t for t in room.tasks if t.component == "store.drawer").success(world)
    assert np.ptp(spans) > 0.02


def test_appliance_action_in_room(tmp_path):
    from roboassets import ggg

    dest = tmp_path / "catalog"
    ggg.build_catalog(
        dest,
        [
            ("home/fan", ggg.recipe(reference="cooling_fan")),
            ("home/filter", ggg.recipe(reference="air_purifier")),
            ("home/prop", ggg.recipe(design="cooling_fan")),
        ],
    )
    with ggg.Catalog(dest) as library:
        (key,) = library.search("cool air", interaction="turn")
        assert key == "home/fan"
        fan = library[key]

    room = generate(
        42,
        count=1,
        item_kinds=("custard_flan",),
        fixtures={"store": fan},
    )
    world = room.world()
    power = world.key("store.control", "effort")
    dial = world.key("store.dial", "effort")
    flow = world.key("store.air", "flow")
    target = world.key("store.target", "temperature")
    baseline = world.step(steps=150)
    world.reset()
    world.step({power: 4, dial: 2}, steps=10)
    world.step({power: 0}, steps=80)
    state = world.step({dial: 0}, steps=60)
    assert state[flow] > 0 == baseline[flow]
    assert state[target] < baseline[target]
    assert world.reset()[flow] == 0
