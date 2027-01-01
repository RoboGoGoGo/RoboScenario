"""Use Studio kitchen stock without altering the workpiece or the recorded reset."""

import json
from dataclasses import replace

import pytest

pytest.importorskip("roboassets")

import roboassets as ra

from roboscenario import collect, tasks, workspace_runs
from roboscenario.kitchen import ingredients
from roboscenario.kitchen.station import build_station

DRAWER = "drawers__drawer_2_bottom__m124_m80"
STOCK = {DRAWER: "dinner_fork", "soup_tin": "lentil_soup_tin", "apple": "plum"}


def townhouse():
    return ra.kitchen_recipe(
        706812,
        template="townhouse_bar",
        size="standard",
        stock="breakfast",
        density="tidy",
        household=87,
        placement=19,
        produce=True,
        swaps=STOCK,
    )


def test_studio_saved_items_match_resolved_and_actual_bodies():
    kitchen = townhouse()
    kitchen["produce"]["tomato"] = "roma"
    before = json.dumps(kitchen)
    spec = tasks.resolve("lift", "tomato", 45000, kitchen=kitchen, specimen="fluted")
    design = spec["design"]
    assert design["recipe"] == {**kitchen, "robot": "mobile_panda"}
    assert design["ingredients"]["salad_tomato"]["key"] == "fluted"
    assert tasks.resolve("lift", "tomato", 45000, **ingredients.overrides(design)) == spec
    assert json.dumps(kitchen) == before

    station = build_station(45000, **spec)
    items = ingredients.placed_swaps(station.places, design)
    assert {name: info["model"] for name, info in items.items()} == STOCK
    assert items["apple"]["specimen"] == kitchen["produce"]["apple"]
    assert items[DRAWER]["mass_source"] == "estimated"
    assert items[DRAWER]["support"] == ["drawers", "drawer_2_bottom"]
    assert items[DRAWER]["carrier"] == ["drawers", "drawer_2"]
    assert items["soup_tin"]["support"] == ["wall_cabinet_3", "shelf_1"]
    assert items["soup_tin"]["carrier"] is None
    assert items["apple"]["size_mm"] == [58, 58, 57]
    for item in station.places:
        if item.name in items:
            assert items[item.name]["origin_m"] == list(item.center)
            assert items[item.name]["yaw_rad"] == item.yaw
    with pytest.raises(ValueError, match="soup_tin"):
        ingredients.check_pins(station.places, design, target="soup_tin")
    with pytest.raises(ValueError, match="apple"):
        ingredients.check_pins([p for p in station.places if p.name != "apple"], design)
    with pytest.raises(ValueError, match="apple"):
        ingredients.check_pins(
            [replace(p, asset=ra.load("plum")) if p.name == "apple" else p for p in station.places],
            design,
        )


@pytest.mark.parametrize(
    "model,sku,grip",
    [
        ("pbr_cast_iron_skillet", "L8SK3", 28),
        ("pbr_frying_pan", "605.807.08", 30),
        ("pbr_steel_wok", "705.807.17", 30),
    ],
)
def test_burner_swaps_keep_the_bowl_on_the_hob_and_carry_grip_data(model, sku, grip):
    saved = townhouse()
    options = ra.kitchen_options(**saved)
    name = next(k for k, slot in options.items() if slot["support"] == ["oven", "zone_0"])
    choice = next(q for q in options[name]["choices"] if q["model"] == model)
    requested = {"kitchen": saved, "specimen": "fluted", "swaps": {name: model}}
    spec = tasks.resolve("lift", "tomato", 45000, **requested)
    design = spec["design"]
    assert design["ingredients"]["salad_tomato"]["key"] == "fluted"
    assert design["recipe"]["produce"] == saved["produce"]
    assert design["recipe"]["swaps"] == {**STOCK, name: model}
    assert tasks.resolve("lift", "tomato", 45000, **ingredients.overrides(design)) == spec

    station = build_station(45000, **spec)
    assert ra.pans_on_hob(station.places)["front_left"] == name
    pan = ingredients.placed_swaps(station.places, design)[name]
    assert pan["model"] == model
    assert pan["cookware"]["sku"] == sku
    assert pan["grip_width_mm"] == grip
    for key in ("size_mm", "origin_m", "yaw_rad", "cookware", "grip_points_mm"):
        assert pan[key] == choice[key]


def test_scanned_table_settings_and_fresh_stock_survive_workpiece_setup():
    original = townhouse()
    choices = ra.specimen_slots(original, "gold_kiwi")
    assert any(row["slot"] == "apple" and row["model"] == "kiwi" for row in choices)
    kitchen = ra.sample_scans(ra.swap_specimen(original, "gold_kiwi", slot="apple"))
    spec = tasks.resolve("lift", "tomato", 45000, kitchen=kitchen, specimen="fluted")
    design = spec["design"]
    assert tasks.resolve("lift", "tomato", 45000, **ingredients.overrides(design)) == spec
    station = build_station(45000, **spec)
    items = ingredients.placed_swaps(station.places, design)
    assert items["apple"]["specimen"] == "gold_kiwi"
    assert design["ingredients"]["salad_tomato"]["key"] == "fluted"
    scans = {slot: obj for slot, obj in items.items() if "scan" in obj}
    assert set(scans) == {"plate_3", "plate_4", "tea_cup_4", "tea_cup_5"}
    for slot, obj in scans.items():
        assert obj["model"] == kitchen["swaps"][slot]
        assert obj["scan"]["license"] == "CC BY 4.0"
        assert obj["scan"]["credit"] == "Google LLC"
        assert obj["scan"]["contact"] == "solid_box"
        assert len(obj["scan"]["sha256"]) == 64
        assert obj["support"] == ["table", "top"]
        assert "grip_width_mm" not in obj


def test_changes_only_resample_the_affected_fruit():
    saved = townhouse()
    saved["produce"]["tomato"] = "roma"
    saved["produce"]["apple"] = "black_plum"

    def setup(**kw):
        spec = tasks.resolve("lift", "tomato", 45000, kitchen=saved, **kw)
        design = spec["design"]
        assert tasks.resolve("lift", "tomato", 45000, **ingredients.overrides(design)) == spec
        return design["recipe"]

    assert setup(swaps={"apple": "plum"})["produce"] == saved["produce"]
    updated = setup(swaps={"apple": "kiwi"})
    assert updated["swaps"] == {**STOCK, "apple": "kiwi"}
    assert updated["produce"] == {
        **saved["produce"],
        "apple": ra.pick_specimen("kiwi", saved["seed"], slot="apple").key,
    }
    assert setup(swaps={"apple": "kiwi"}, produce={"apple": "gold_kiwi"})["produce"] == {
        **saved["produce"],
        "apple": "gold_kiwi",
    }
    assert setup(swaps={"apple": "apple"}, produce={"apple": "green_apple"})["produce"] == {
        **saved["produce"],
        "apple": "green_apple",
    }
    assert saved["produce"]["apple"] == "black_plum"
    assert saved["swaps"] == STOCK
    with pytest.raises(ValueError, match="does not fit"):
        setup(swaps={"apple": "kiwi"}, produce={"apple": "green_apple"})
    with pytest.raises(ValueError, match="independent"):
        setup(swaps={"apple": "cutting_board"})


def test_overrides_change_only_the_selected_items_and_survive_collection(monkeypatch, tmp_path):
    records = []

    def record(root, seed, **options):
        assert options.pop("demo")
        records.append(tasks.shuffle(seed, **options))
        return "episode"

    monkeypatch.setattr(tasks, "record", record)
    monkeypatch.setattr(workspace_runs, "summary", lambda *args: {"vla": True})
    args = [
        "--workspace",
        str(tmp_path),
        "--task",
        "lift",
        "--object",
        "tomato",
        "--seed",
        "302",
        "--rounds",
        "1",
        "--swap",
        "apple=plum",
        "--swap",
        "soup_tin=lentil_soup_tin",
        "--produce",
        "apple=black_plum",
    ]
    assert collect.main(args) == 0
    design = records[0]["design"]
    assert design["overrides"] == {
        "swaps": {"apple": "plum", "soup_tin": "lentil_soup_tin"},
        "produce": {"apple": "black_plum"},
    }
    assert design["recipe"]["produce"]["apple"] == "black_plum"
    before = tasks.shuffle(302, object_key="tomato")["design"]
    assert design["ingredients"] == before["ingredients"]
    assert all(
        design["recipe"]["produce"][k] == v
        for k, v in before["recipe"]["produce"].items()
        if k != "apple"
    )
    for invalid in ("apple=kiwi", "soup_tin", "apple=bb", "nonexistent=apple"):
        with pytest.raises(SystemExit):
            collect.main(args + ["--swap", invalid])
    assert len(records) == 1


def test_legacy_requests_reject_stock_overrides():
    with pytest.raises(ValueError, match="Legacy"):
        tasks.shuffle(302, "lift", legacy=True, swaps=STOCK)
    with pytest.raises(ValueError, match="placements"):
        tasks.shuffle(302, "lift", swaps=["apple"])
