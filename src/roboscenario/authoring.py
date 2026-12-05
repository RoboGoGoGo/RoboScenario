"""One pure path for browser draft validation and queued generation."""

from .scenario import Scenario


def build_scenario(value, *, preview=False):
    from .catalog import recipe_cards
    from .world import World, default_world

    common = {
        "camera_size",
        "recipe",
        "world",
        "seed",
        "target",
        "program",
        "composition",
        "max_steps",
    }
    allowed = common if preview else common | {"train_count", "validation_count"}
    if set(value) - allowed:
        raise ValueError("Unsupported generation options")
    train, validation = value.get("train_count", 2), value.get("validation_count", 1)
    if any(type(n) is not int or not 1 <= n <= 128 for n in (train, validation)):
        raise ValueError("Choose 1–128 training and validation episodes (256 total maximum)")
    recipe = value.get("recipe", "workcell-pick-place-v1")
    definition = next((item for item in recipe_cards() if item["id"] == recipe), None)
    if definition is None:
        raise ValueError("Choose a supported scenario")
    seed = value.get("seed", 0)
    if type(seed) is not int or not 0 <= seed < 90000:
        raise ValueError("Layout seed must be an integer in [0, 90000)")
    world = (
        World.from_dict(value.get("world", default_world())).to_dict()
        if definition["world_editor"]
        else None
    )
    composition = value.get("composition")
    if composition is not None:
        from .drivers import author_program, author_world
        from .platform import get_registry

        registry = get_registry()
        if composition.get("template") != registry.reference("scenario", recipe):
            raise ValueError("Selected template and component composition differ")
        if definition["program_editor"] and value.get("program") is not None:
            composition = author_program(registry, composition, value["program"])
        elif definition["world_editor"]:
            composition = author_world(registry, composition, world, value.get("target", "block"))
    scenario = Scenario(
        train_seeds=tuple(range(seed, seed + train)),
        validation_seeds=tuple(range(100000 + seed, 100000 + seed + validation)),
        camera_size=value.get("camera_size", 256),
        recipe=recipe,
        world=world,
        max_steps=value.get("max_steps", definition["max_steps"]),
        target=value.get("target", "block"),
        program=value.get("program") if composition is None else None,
        composition=composition,
    )
    return scenario


def upgrade_scenario(scenario):
    """Produce new component data without rewriting legacy files or contract identities."""
    if scenario.composition is not None:
        return scenario
    from .catalog import recipe_cards
    from .composition import default_program
    from .drivers import author_program, author_world
    from .platform import get_registry
    from .world import default_world

    registry = get_registry()
    composition = registry.template(scenario.recipe)
    card = next(row for row in recipe_cards(registry) if row["id"] == scenario.recipe)
    if card["program_editor"]:
        if scenario.world is not None:
            raise ValueError(
                "Keep this legacy composer job: custom decorative worlds need a component binding"
            )
        composition = author_program(registry, composition, scenario.program or default_program())
    elif card["world_editor"]:
        composition = author_world(
            registry,
            composition,
            scenario.world or default_world(scenario.recipe == "dual-panda-pot-lift-v1"),
            scenario.target,
        )
    result = Scenario(
        composition=composition,
        train_seeds=scenario.train_seeds,
        validation_seeds=scenario.validation_seeds,
        max_steps=scenario.max_steps,
        camera_size=scenario.camera_size,
    )
    if result.task_config() != scenario.task_config():
        raise ValueError("Conversion would change the native contract; keep the legacy job")
    return result
