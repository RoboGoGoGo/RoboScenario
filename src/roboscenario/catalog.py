"""The browser catalog is projected from installed component providers."""

from .world import ASSETS, COLORS, TARGETS, default_world, world_presets


def recipe_cards(registry=None):
    from .platform import get_registry

    registry = registry or get_registry()
    result = []
    for value in registry.definitions.values():
        if value["kind"] != "scenario":
            continue
        composition = registry.template(value["id"])
        resolved = registry.resolve(composition)
        binding = resolved.component(composition["binding"])["data"]
        rigs = resolved.component(composition["sensor_rig"])["data"]["sensors"]
        robots = [resolved.component(row["component"]) for row in composition["robots"].values()]
        presentation = value["data"]["presentation"]
        item = dict(
            id=value["id"],
            name=value["name"],
            robots=" + ".join(v["data"]["native"].get("model", v["name"]) for v in robots),
            description=presentation["description"],
            stages=presentation["stages"],
            world_editor=presentation["world_editor"],
            program_editor=presentation["program_editor"],
            target_editor=presentation["target_editor"],
            max_steps=value["data"]["generation"]["max_steps"],
            cameras=len(rigs),
            runtime=binding["runtime"],
            physics=binding["native"].get(
                "physics",
                "SAPIEN / PhysX" if binding["runtime"] == "maniskill" else "MuJoCo physics",
            ),
            composition=composition,
        )
        if item["program_editor"]:
            item["default_program"] = resolved.driver.editor_program(resolved)
        result.append(item)
    return result


def catalog():
    from .composition import OBJECTS, SKILLS, default_program, program_presets
    from .platform import get_registry

    registry = get_registry()
    return dict(
        recipes=recipe_cards(registry),
        components=registry.catalog(),
        program_assets={key: ASSETS[key] for key in OBJECTS},
        program_skills=SKILLS,
        default_program=default_program(),
        program_presets=program_presets(),
        assets=ASSETS,
        targets=TARGETS,
        world_presets=world_presets(),
        colors=COLORS,
        default_world=default_world(),
        default_recipe="workcell-program-v1",
    )
