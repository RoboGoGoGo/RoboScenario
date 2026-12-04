"""Scene authoring must be bounded, reproducible and preserve native contracts."""

import copy
from dataclasses import replace

import pytest

from roboscenario.catalog import catalog
from roboscenario.scenario import Scenario
from roboscenario.workcell import make_adapter
from roboscenario.world import ASSETS, World, default_world


def test_world_roundtrip_and_seed_variation_do_not_mutate_source():
    source = default_world()
    original = copy.deepcopy(source)
    world = World.from_dict(source)
    assert World.from_dict(world.to_dict()) == world
    assert world.sample(17) == world.sample(17)
    assert world.sample(17) != world.sample(18)
    assert source == original
    for obj, sampled in zip(source["objects"], world.sample(17), strict=True):
        assert all(
            abs(a - b) <= world.variation
            for a, b in zip(obj["position"], sampled["position"], strict=True)
        )


@pytest.mark.parametrize(
    "change",
    [
        {"room": "unknown"},
        {"schema": "mesh-attachment"},
        {"variation": float("nan")},
        {"variation": True},
        {"variation": 0.1},
        {"unknown": 1},
        {"objects": "not-a-list"},
    ],
)
def test_world_rejects_unsupported_inputs(change):
    with pytest.raises(ValueError):
        World.from_dict({**default_world(), **change})


@pytest.mark.parametrize(
    "change",
    [
        {"id": "../file"},
        {"kind": "download-mesh"},
        {"color": "<script>"},
        {"position": [0, 0]},
        {"position": [0.38, 0.38]},
        {"position": [float("inf"), 0]},
        {"mass": 0},
        {"mass": True},
        {"mass": 2},
        {"extra": "x"},
    ],
)
def test_assets_reject_out_of_bounds_or_ambiguous_properties(change):
    obj = {**default_world()["objects"][0], **change}
    with pytest.raises(ValueError):
        World.from_dict({"objects": [obj]})


def test_collisions_include_shape_and_variation_margins():
    obj = default_world()["objects"][0]
    with pytest.raises(ValueError, match="overlap"):
        World.from_dict({"objects": [obj, {**obj, "id": "second"}]})
    # Its centre alone is outside the reservation, but the tray overlaps it.
    with pytest.raises(ValueError, match="reserved"):
        World.from_dict({"objects": [{**obj, "kind": "tray", "position": [0.23, 0]}]})
    with pytest.raises(ValueError, match="distinct"):
        World.from_dict({"objects": [obj, obj]})


def test_each_palette_asset_fits_a_valid_corner():
    for kind in ASSETS:
        World.from_dict(
            {"objects": [{"id": "prop", "kind": kind, "color": "blue", "position": [0.29, -0.29]}]}
        )


def test_recipe_contracts_are_explicit_and_original_is_preserved():
    original = Scenario().task_config()
    assert original.backend == "robosuite" and original.task == "Lift"
    for recipe, arms, cameras in [
        ("workcell-pick-place-v1", 1, 3),
        ("dual-panda-pot-lift-v1", 2, 4),
    ]:
        config = Scenario(recipe=recipe).task_config()
        assert config.backend == "roboscenario"
        assert len(config.robots) == arms and len(config.cameras) == cameras
        assert config.kwargs["world"]["schema"] == "roboscenario-world-v1"
        with pytest.raises(ValueError, match="embodiment"):
            make_adapter(replace(config, robots=("Sawyer",)))
        with pytest.raises(ValueError, match="options"):
            make_adapter(replace(config, kwargs={**config.kwargs, "policy_profile": "libero-osc"}))
    assert len(catalog()["assets"]) == 11
