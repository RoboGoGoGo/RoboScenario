"""A recorded fruit remains identifiable across the kitchen, controller and replay."""

import copy
import json

import pytest

pytest.importorskip("roboassets")

import roboassets as ra

from roboscenario import scene_trials, tasks, workspace_runs
from roboscenario.kitchen import ingredients
from roboscenario.kitchen.station import build_station


def test_target_and_shelf_pins_are_independent(monkeypatch, tmp_path):
    seed = 302
    row = tasks.shuffle(seed, object_key="tomato")
    assert row["object"] == "tomato"
    start = row["design"]
    recipe = start["recipe"]
    assert recipe["produce"] == ra.kitchen(**recipe).produce
    # The board may contain the same food as the workpiece.
    changes = {"tomato": "cherry"}
    spec = tasks.resolve("lift", "tomato", seed, specimen="roma", produce=changes)
    design = spec["design"]
    assert design["recipe"] == {**recipe, "produce": {**recipe["produce"], **changes}}
    assert design["ingredients"] == {"salad_tomato": ra.specimen_info("roma").metadata()}
    assert design["overrides"] == dict(specimen="roma", produce=changes)
    station = build_station(seed, **spec)
    item = next(p for p in station.places if p.name == station.item)
    assert item.asset == ra.specimen_info("roma").build(as_name="salad_tomato")
    assert station.support and station.instruction == "Lift the tomato and keep it raised."
    saved = json.loads(json.dumps(design))
    assert tasks.resolve("lift", "tomato", seed, **ingredients.overrides(saved)) == spec

    def capture(root, scene, action, control, settings):
        assert root == tmp_path and scene == spec["room"] and action == "lift"
        assert control == "teacher" and settings["demo"] and settings["fixed_object"]
        assert settings["design"] == saved
        return "recorded"

    monkeypatch.setattr(workspace_runs, "run", capture)
    assert (
        tasks.record(tmp_path, seed, object_key="tomato", specimen="roma", produce=changes)
        == "recorded"
    )


def test_reject_incompatible_fruit_or_modified_physics():
    for key in ("green_apple", "beefsteak", "grape", "missing"):
        with pytest.raises(ValueError):
            tasks.shuffle(307, "lift", object_key="tomato", specimen=key)
    with pytest.raises(ValueError):
        tasks.resolve("lift", "mug", 302, specimen="roma")
    with pytest.raises(ValueError):
        tasks.shuffle(302, produce={"tomato": "eureka"})
    with pytest.raises(ValueError):
        tasks.resolve("lift", "tomato", 302, legacy=True, specimen="roma")
    with pytest.raises(ValueError):
        ingredients.overrides({"overrides": {"legacy": True}})
    with pytest.raises(ValueError):
        tasks.resolve("put", "lime", 302, specimen="persian")
    request = tasks.shuffle(302, "lift", object_key="tomato", specimen="vine")
    invalid = copy.deepcopy(request)
    invalid["design"]["ingredients"]["salad_tomato"]["mass_g"] = 6
    with pytest.raises(ValueError, match="Stale"):
        ingredients.load(invalid["design"], "salad_tomato")
    with pytest.raises(ValueError, match="disagree"):
        scene_trials.execute(
            task="lift", control="teacher", cooking=True, fixed_object=True, **invalid
        )


def test_all_lift_targets_vary_within_native_gripper_limits():
    for name in ("salad_tomato", "lime", "plum"):
        allowed = ingredients.target_specimens("lift", name)
        assert len(allowed) >= 3
        choices = []
        for seed in range(len(allowed)):
            key = "tomato" if name == "salad_tomato" else name
            row = tasks.shuffle(seed, "lift", object_key=key)
            record = row["design"]["ingredients"][name]
            assert 38 <= record["grip_width_mm"] <= 65
            assert record["source"] == "estimated"
            choices.append(record["key"])
        assert sorted(choices) == sorted(x.key for x in allowed)


def test_on_screen_setup_and_visual_geometry():
    view = tasks.setup("lift", "tomato", 305, specimen="fluted")
    record = view["design"]["ingredients"]["salad_tomato"]
    shown = next(p for p in view["instances"] if p["name"] == view["target"])
    assert shown["specimen"] == record["key"] == "fluted"
    mesh = shown["links"]["body"][0]
    assert mesh["faces"] and len(mesh["vertices"]) == len(mesh["normals"])
    assert len(mesh["colors"]) == len(mesh["vertices"])
    assert len(set(map(tuple, mesh["colors"]))) > 15


def test_old_asset_readers_resolve_the_original_recipe(monkeypatch):
    monkeypatch.delattr(ra, "pick_specimen")
    monkeypatch.delattr(ra, "alternatives")
    design = tasks.resolve("lift", "tomato", 302)["design"]
    assert "ingredients" not in design and "produce" not in design["recipe"]
    assert ingredients.load(design, "salad_tomato") == ra.load("salad_tomato", fidelity="L1")


def test_constraints_follow_the_instruction_and_each_instance():
    basket = tasks.resolve("basket_tomatoes", "tomatoes", 4300, specimen="campari")
    records = basket["design"]["ingredients"]
    assert set(records) == {"tomato_1", "tomato_2", "tomato_3"}
    assert records["tomato_1"]["key"] == "campari"
    assert len({r["key"] for r in records.values()}) == 3
    assert all(r["food"] == "tomato" and r["grip_width_mm"] <= 45 for r in records.values())
    with pytest.raises(ValueError, match="incompatible"):
        tasks.resolve("basket_tomatoes", "tomatoes", 4300, specimen="salad")
    with pytest.raises(ValueError, match="incompatible"):
        tasks.resolve("select_apple", "apple", 4201, specimen="green_apple")
    for seed in range(6):
        selected = tasks.shuffle(seed, "select_apple")["design"]["ingredients"]
        assert selected["apple"]["color"] == "red"
        assert selected["lime"]["color"] != "red"
        assert selected["pear"]["color"] != "red"
        pair = tasks.shuffle(seed, "sort_produce")["design"]["ingredients"]
        assert {k: s["food"] for k, s in pair.items()} == {"tomato": "tomato", "lime": "lime"}


@pytest.mark.parametrize(
    "action,seed",
    [
        ("put_tomato_in_bowl", 34501),
        ("select_apple", 4201),
        ("basket_tomatoes", 4300),
        ("sort_produce", 5004),
        ("wash_tomato", 33312),
        ("wash_tomato", 33313),
        ("wash_tomato", 33314),
    ],
)
def test_all_workpieces_keep_their_native_geometry(action, seed):
    request = tasks.shuffle(seed, action)
    station = build_station(seed, **tasks.resolve(action, request["object"], seed))
    placed = {p.name: p for p in station.places}
    records = request["design"]["ingredients"]
    assert station.item in records
    for role, record in records.items():
        model = placed[role].asset
        assert model.specimen == record["key"]
        spec = ra.specimen_info(model.specimen)
        assert model == spec.build(as_name=model.name)
        assert record == spec.metadata()
    assert station.torso_locked


@pytest.mark.parametrize("action", ["lift", "put"])
def test_batch_covers_allowed_tomatoes_even_when_skipping_rooms(action):
    from roboscenario.collect import collection_seeds

    choices = ingredients.target_specimens(action, "salad_tomato")
    count = len(choices)
    seeds = list(collection_seeds(29, count * 2, action, object_key="tomato"))
    rows = [tasks.shuffle(seed, action, object_key="tomato") for seed in seeds]
    assert len({row["scene"] for row in rows}) == len(rows)
    for start in (0, count):
        assert {
            r["design"]["ingredients"]["salad_tomato"]["key"] for r in rows[start : start + count]
        } == {s.key for s in choices}


def test_collect_specimen_and_shelf_pins(monkeypatch, tmp_path):
    from roboscenario import collect

    requests = []

    def record(root, seed, **options):
        assert options.pop("demo")
        requests.append(tasks.shuffle(seed, **options))
        return "recorded"

    monkeypatch.setattr(tasks, "record", record)
    monkeypatch.setattr(workspace_runs, "summary", lambda *args: {"vla": True})
    args = [
        "--task",
        "lift",
        "--object",
        "tomato",
        "--seed",
        "302",
        "--rounds",
        "1",
        "--specimen",
        "roma",
        "--produce",
        "tomato=cherry",
        "--workspace",
        str(tmp_path),
    ]
    assert collect.main(args) == 0
    assert requests[0]["design"]["overrides"] == {
        "specimen": "roma",
        "produce": {"tomato": "cherry"},
    }
    for extra in (
        ["--produce", "tomato=salad"],
        ["--produce", "apple"],
        ["--specimen", "beefsteak"],
    ):
        with pytest.raises(SystemExit):
            collect.main(args + extra)
    assert len(requests) == 1


def test_saved_townhouse_with_independent_workpiece_and_background(monkeypatch, tmp_path):
    from roboscenario import collect
    from roboscenario.kitchen.ingredients import overrides

    kitchen = ra.kitchen_recipe(
        706812,
        template="townhouse_bar",
        size="standard",
        household=87,
        placement=19,
        density="tidy",
        stock="breakfast",
        produce=True,
    )
    kitchen["produce"]["tomato"] = "roma"
    source = tmp_path / "kitchen.json"
    source.write_text(json.dumps(kitchen))
    seen = []

    def record(root, seed, **options):
        assert options.pop("demo")
        row = tasks.shuffle(seed, **options)
        seen.append(row)
        assert row["scene"] == "townhouse_bar"
        design = row["design"]
        expected = {
            **kitchen,
            "robot": "mobile_panda",
            "produce": {**kitchen["produce"], "tomato_2": "honey"},
        }
        assert design["recipe"] == expected
        assert tasks.resolve("lift", "tomato", seed, **overrides(design))["design"] == design
        assert design["ingredients"]["salad_tomato"]["key"] != "cherry"
        return "recorded"

    monkeypatch.setattr(tasks, "record", record)
    monkeypatch.setattr(workspace_runs, "summary", lambda *args: {"vla": True})
    assert (
        collect.main(
            [
                "--kitchen",
                str(source),
                "--task",
                "lift",
                "--object",
                "tomato",
                "--produce",
                "tomato_2=honey",
                "--seed",
                "302",
                "--workspace",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert (
        len(seen) == len({row["design"]["ingredients"]["salad_tomato"]["key"] for row in seen}) == 3
    )
    assert json.loads(source.read_text()) == kitchen


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"unknown": True},
        {"seed": 123, "garlic": False},
        {"seed": 20, "robot": "unsupported"},
        {"seed": 356, "finishes": ["oak"]},
        {"seed": "2"},
        {"seed": 154, "produce": {"tomato": "hass"}},
    ],
)
def test_invalid_saved_kitchens_fail_before_recording(bad, tmp_path):
    from roboscenario import collect

    source = tmp_path / "input.json"
    source.write_text(json.dumps(bad))
    with pytest.raises(SystemExit) as exc:
        collect.main(["--kitchen", str(source), "--workspace", str(tmp_path)])
    assert exc.value.code == 2
    assert not (tmp_path / "pickups").exists()


def test_work_area_replans_around_an_explicit_stock_pin():
    seed = 47576

    def setup(pins):
        spec = tasks.resolve("put", "plum", seed, produce=pins)
        st = build_station(seed, **spec)
        return st, ingredients.placed_produce(st.places, st.design)

    station, actual = setup(None)
    key = station.design["recipe"]["produce"]["tomato_2"]
    assert "tomato_2" not in actual
    moved, kept = setup({"tomato_2": key})
    assert moved.support != station.support
    assert kept["tomato_2"]["key"] == key and kept["tomato_2"]["role"] == "stock"
    assert kept["plum"]["role"] == "task"
    plum = next(p for p in moved.places if p.name == moved.item)
    assert kept["plum"]["origin_m"] == list(plum.center)
    assert kept["plum"]["yaw_rad"] == plum.yaw
    with pytest.raises(ValueError, match="tomato_2"):
        ingredients.check_pins(station.places, moved.design)


def test_explicit_stock_cannot_replace_the_robot_target():
    with pytest.raises(ValueError, match="reserved"):
        tasks.resolve("sort_produce", "produce", 302, produce={"tomato": "cherry"})
