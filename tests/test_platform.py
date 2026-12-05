"""Registry extension, exact compatibility and legacy wire-contract preservation."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest
from robogogogo_sdk.scenarios import component_reference, scenario_hash

from roboscenario.catalog import recipe_cards
from roboscenario.composition import default_program
from roboscenario.drivers import author_program
from roboscenario.platform import Registry
from roboscenario.providers import builtin_provider
from roboscenario.scenario import Scenario


@pytest.fixture
def registry():
    return Registry([builtin_provider()])


def example_provider():
    path = (
        Path(__file__).parents[1]
        / "examples/component-provider/src/roboscenario_example/__init__.py"
    )
    spec = importlib.util.spec_from_file_location("component_test_provider", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.provide()


def test_registered_components_compile_to_unchanged_legacy_configs(registry):
    for card in recipe_cards(registry):
        old = Scenario(recipe=card["id"], max_steps=card["max_steps"], camera_size=256)
        new = Scenario(
            composition=registry.template(card["id"]), max_steps=card["max_steps"], camera_size=256
        )
        assert new.task_config().to_dict() == old.task_config().to_dict()
        assert new.instruction == old.instruction
        assert (
            Scenario.from_dict(json.loads(json.dumps(new.to_dict()))).task_config()
            == new.task_config()
        )
        assert "composition" not in old.to_dict()


def test_authoring_changes_data_identity_and_keeps_native_io(registry):
    original = registry.template("workcell-program-v1")
    program = default_program()
    program["steps"].insert(0, dict(skill="reach", object="red_block"))
    authored = author_program(registry, original, program)
    assert original["program"] != authored["program"] and original["task"] != authored["task"]
    assert len(authored["definitions"]) == 2
    new = Scenario(composition=authored, max_steps=1600)
    old = Scenario(recipe="workcell-program-v1", program=program, max_steps=1600)
    assert new.task_config() == old.task_config()
    assert new.resolution_lock["composition_sha256"] == scenario_hash(authored)


@pytest.mark.parametrize(
    "fault", ["hash", "robot", "rig", "role", "pose", "program-task", "arguments", "threshold"]
)
def test_unsupported_compositions_fail_before_simulation(registry, fault):
    value = registry.template("workcell-program-v1")
    if fault == "hash":
        value["environment"]["sha256"] = "0" * 64
    if fault == "robot":
        value["robots"]["robot0"]["component"] = registry.reference(
            "robot", "roboscenario/robots/panda-joint"
        )
    if fault == "rig":
        value["sensor_rig"] = registry.reference("sensor_rig", "roboscenario/sensor_rigs/dual")
    if fault == "role":
        value["robots"]["other"] = value["robots"].pop("robot0")
    if fault == "pose":
        value["robots"]["robot0"]["pose"] = dict(
            frame="world", translation_m=[0, 0, 0], rotation_xyzw=[0, 0, 0, 1]
        )
    if fault == "program-task":
        value["task"] = registry.reference("task", "roboscenario/tasks/dual-panda-pot-lift-v1")
    if fault in ("arguments", "threshold"):
        value = author_program(registry, value, default_program())
        if fault == "arguments":
            definition = value["definitions"][1]
            definition["data"]["steps"][0]["arguments"]["injected"] = "bad"
            value["program"] = component_reference(definition)
        else:
            task = value["definitions"][0]
            task["data"]["success"]["parameters"] = {"minimum_lift": 10}
            value["task"] = component_reference(task)
            definition = value["definitions"][1]
            definition["data"]["task"] = value["task"]
            value["program"] = component_reference(definition)
    with pytest.raises(ValueError):
        registry.resolve(value)


def test_installed_provider_contributes_real_templates_without_central_edits(registry):
    extended = Registry([builtin_provider(), example_provider()])
    card = next(row for row in recipe_cards(extended) if row["id"] == "example-reach-sort-push")
    resolved = extended.resolve(extended.template(card["id"]))
    assert len(resolved.providers) == 2
    from types import SimpleNamespace

    config = resolved.driver.task_config(
        resolved,
        SimpleNamespace(
            train_seeds=(3,), validation_seeds=(100003,), max_steps=1600, camera_size=64
        ),
    )
    assert config.kwargs["world"]["room"] == "warehouse"
    assert config.kwargs["program"]["steps"][0]["skill"] == "reach"
    assert config.robots == ("Panda",)


def test_provider_and_definition_conflicts_do_not_depend_on_discovery_order():
    provider = builtin_provider()
    with pytest.raises(ValueError, match="unique"):
        Registry([provider, provider])
    extra = example_provider()
    extra.components.append(copy.deepcopy(provider.components[0]))
    with pytest.raises(ValueError, match="Duplicate component"):
        Registry([provider, extra])


def test_provider_implementation_drift_invalidates_lock(tmp_path):
    source = tmp_path / "provider.py"
    source.write_text("first")
    provider = example_provider()
    provider.implementation_files = {"provider.py": source}
    provider._sources = provider._hash_sources()
    registry = Registry([builtin_provider(), provider])
    composition = registry.template("example-reach-sort-push")
    lock = registry.resolve(composition).lock()
    registry.resolve(composition, expected_lock=lock)
    source.write_text("second")
    with pytest.raises(ValueError, match="restart"):
        registry.resolve(composition)


def test_lock_can_be_checked_by_sdk_without_provider_installation(registry):
    from robogogogo_sdk.scenarios import validate_resolution_lock

    lock = registry.resolve(registry.template("workcell-program-v1")).lock()
    assert validate_resolution_lock(lock) == lock
    for field in ["components", "providers", "schemas_sha256"]:
        bad = copy.deepcopy(lock)
        if field == "components":
            bad[field] = []
        elif field == "providers":
            bad[field][0]["source_sha256"]["injected.py"] = "0" * 64
        else:
            bad[field] = "0" * 64
        with pytest.raises(ValueError):
            validate_resolution_lock(bad)


def test_same_task_accepts_different_programs_with_explicit_outcomes():
    registry = Registry([builtin_provider(), example_provider()])
    first = registry.template("example-reach-sort-push")
    program = registry.get(first["program"])
    program["id"] = "authored/programs/alternative"
    program["data"]["steps"] = program["data"]["steps"][1:]
    second = copy.deepcopy(first)
    second["definitions"] = [program]
    second["program"] = component_reference(program)
    from types import SimpleNamespace

    request = SimpleNamespace(
        train_seeds=(0,), validation_seeds=(100000,), max_steps=1600, camera_size=64
    )
    a, b = [registry.resolve(value) for value in (first, second)]
    a, b = [value.driver.task_config(value, request) for value in (a, b)]
    assert first["task"] == second["task"] and a.instruction == b.instruction
    assert a.kwargs["task_outcomes"] == b.kwargs["task_outcomes"]
    assert len(a.kwargs["program"]["steps"]) == 4 and len(b.kwargs["program"]["steps"]) == 3


def test_world_instances_and_scanned_target_round_trip(registry):
    from roboscenario.drivers import author_world
    from roboscenario.world import default_world

    composition = registry.template("workcell-pick-place-v1")
    world = default_world()
    scanned = author_world(registry, composition, world, "ycb_lemon")
    job = Scenario(composition=scanned, max_steps=400)
    old = Scenario(recipe="workcell-pick-place-v1", world=world, target="ycb_lemon", max_steps=400)
    assert job.task_config() == old.task_config()
    assert scanned["instances"] and all(
        row["asset"]["kind"] == "asset" for row in scanned["instances"]
    )
    restored = author_world(registry, scanned, world, "block")
    assert restored["task"] == composition["task"]
    assert "definitions" not in restored
    registry.resolve(restored)
    scanned["parameters"]["target"] = "ycb_orange"
    with pytest.raises(ValueError):
        registry.resolve(scanned)


def test_browser_resolution_checks_saved_lock(tmp_path, registry):
    from fastapi import HTTPException

    from roboscenario.web import create_app

    app = create_app(tmp_path)
    try:
        resolve = next(
            route.endpoint for route in app.routes if route.path == "/api/compositions/resolve"
        )
        composition = registry.template("workcell-program-v1")
        lock = registry.resolve(composition).lock()
        assert (
            resolve(dict(composition=composition, resolution_lock=lock))["composition"]
            == composition
        )
        lock["composition_sha256"] = "0" * 64
        with pytest.raises(HTTPException) as error:
            resolve(dict(composition=composition, resolution_lock=lock))
        assert error.value.status_code == 400
    finally:
        app.state.jobs.close()
