"""Native bindings implement data contracts; legacy adaptation retains exact I/O hashes."""

from robogogogo_sdk.scenarios import scenario_hash


class LegacyDriver:
    def __init__(self, recipe):
        self.recipe = recipe

    def validate(self, resolved):
        composition = resolved.composition
        expected = ["robot0", "robot1"] if self.recipe == "dual-panda-pot-lift-v1" else ["robot0"]
        if set(composition["robots"]) != set(expected):
            raise ValueError("Native binding requires declared arm-ordered robot0/robot1 roles")
        if any(row["pose"] is not None for row in composition["robots"].values()):
            raise ValueError("This native binding owns robot mounting poses")
        if set(composition["parameters"]) - {"variation", "world", "target", "world_variation"}:
            raise ValueError("Unsupported native binding parameters")
        task = resolved.component(composition["task"])["data"]
        outcome_parameters = task["success"]["parameters"]
        if outcome_parameters and (
            self.recipe != "workcell-program-v1" or set(outcome_parameters) != {"outcomes"}
        ):
            raise ValueError("This binding uses its declared native outcome thresholds")
        environment = resolved.component(composition["environment"])["data"]
        if environment["gravity_m_s2"] != [0, 0, -9.81]:
            raise ValueError("This binding does not implement a custom gravity model")
        if "table" in environment["frames"] and environment["frames"]["table"] != dict(
            parent="world", translation_m=[0, 0, 0.8]
        ):
            raise ValueError("Table frame needs its own native scene implementation")
        rig = resolved.component(composition["sensor_rig"])["data"]["sensors"]
        if any(
            sensor["pose"] is not None
            or sensor["calibration"] is not None
            or sensor["modality"] != "rgb"
            or sensor["encoding"] != "HWC-uint8-RGB"
            or sensor["frequency_hz"] != 20
            for sensor in rig
        ):
            raise ValueError(
                "This binding publishes its native RGB rig; custom sensors need a binding"
            )
        for robot in composition["robots"].values():
            model = resolved.component(robot["component"])["data"]
            if (
                model["native"] != {"model": "Panda"}
                or model["arms"] != ["right"]
                or model.get("joints")
            ):
                raise ValueError("Robot geometry/joints need their own native binding")
        fields = self._fields(resolved)
        if outcome_parameters:
            from .composition_monitor import validate_task_outcomes

            validate_task_outcomes(outcome_parameters["outcomes"], fields["program"])
        if self.recipe != "workcell-program-v1":
            from .scenario import Scenario

            if Scenario(**fields).instruction != task["instruction"]:
                raise ValueError("Task meaning differs from this native teacher binding")

    def _fields(self, resolved):
        from .composition import Program
        from .world import ASSETS

        comp = resolved.composition
        env = resolved.component(comp["environment"])["data"]
        program = resolved.component(comp["program"])["data"]
        fields = dict(recipe=self.recipe)
        if self.recipe == "workcell-program-v1":
            objects, goals = [], []
            for instance in comp["instances"]:
                if instance["usage"] == "prop":
                    raise ValueError("Composer props require a world component binding")
                pose = instance["pose"]
                if (
                    pose["frame"] != "table"
                    or pose["translation_m"][2] != 0
                    or pose["rotation_xyzw"] != [0, 0, 0, 1]
                ):
                    raise ValueError(
                        "Panda composer uses upright objects on the declared table frame"
                    )
                asset = resolved.component(instance["asset"])
                kind = asset["data"]["kind"]
                # Only registered geometry supported by this installed binding may be constructed.
                if asset["id"] != "roboscenario/assets/" + kind or (
                    kind not in ASSETS and kind != "region"
                ):
                    raise ValueError("Asset needs a native geometry implementation in this binding")
                row = dict(
                    id=instance["id"],
                    kind=kind,
                    position=pose["translation_m"][:2],
                    **instance["properties"],
                )
                (goals if instance["usage"] == "goal" else objects).append(row)
            steps = []
            for step in program["steps"]:
                if step["actor"] != "robot0":
                    raise ValueError("This composer binding implements one Panda actor")
                skill = resolved.component(step["skill"])
                steps.append(dict(skill=skill["id"].rsplit("/", 1)[-1], **step["arguments"]))
            value = Program(
                dict(
                    schema="roboscenario-program-v1",
                    objects=objects,
                    goals=goals,
                    steps=steps,
                    room=env["room"],
                    variation=comp["parameters"].get("variation", {}),
                )
            )
            if (
                not resolved.component(comp["task"])["data"]["success"]["parameters"]
                and value.instruction != resolved.component(comp["task"])["data"]["instruction"]
            ):
                raise ValueError("Task instruction must match its grounded program")
            fields["program"] = value.to_dict()
        elif self.recipe in ("workcell-pick-place-v1", "dual-panda-pot-lift-v1"):
            if program["steps"] or program["native"].get("recipe") != self.recipe:
                raise ValueError("Native teacher program differs from installed implementation")
            from .world import World

            objects = []
            for instance in comp["instances"]:
                pose = instance["pose"]
                if (
                    instance["usage"] != "prop"
                    or pose["frame"] != "table"
                    or pose["translation_m"][2] != 0
                    or pose["rotation_xyzw"] != [0, 0, 0, 1]
                ):
                    raise ValueError("Native world props need the supported upright table binding")
                asset = resolved.component(instance["asset"])
                kind = asset["data"]["kind"]
                if asset["id"] != "roboscenario/assets/" + kind:
                    raise ValueError("Prop geometry needs its own native asset binding")
                objects.append(
                    dict(
                        id=instance["id"],
                        kind=kind,
                        position=pose["translation_m"][:2],
                        **instance["properties"],
                    )
                )
            world = comp["parameters"].get(
                "world",
                dict(
                    schema="roboscenario-world-v1",
                    objects=objects,
                    variation=comp["parameters"].get("world_variation", 0.015),
                ),
            )
            fields["world"] = World.from_dict(dict(world, room=env["room"])).to_dict()
            fields["target"] = comp["parameters"].get("target", "block")
        elif comp["instances"] or comp["parameters"]:
            raise ValueError("Native benchmark binding does not expose scene editing")
        if self.recipe == "workcell-pick-place-v1":
            target = fields["target"]
            expected = resolved.component(comp["program"])["data"]["native"].get("target_asset")
            actual = resolved.component(expected)["data"]["kind"] if expected else "block"
            if actual != target:
                raise ValueError("Task target differs from its native program asset")
        return fields

    def legacy(self, resolved, request):
        from .scenario import Scenario

        return Scenario(
            **self._fields(resolved),
            train_seeds=request.train_seeds,
            validation_seeds=request.validation_seeds,
            max_steps=request.max_steps,
            camera_size=request.camera_size,
        )

    def editor_program(self, resolved):
        return self._fields(resolved)["program"]

    def task_config(self, resolved, request):
        config = self.legacy(resolved, request).task_config()
        task = resolved.component(resolved.composition["task"])["data"]
        if task["success"]["parameters"].get("outcomes"):
            from dataclasses import replace

            from .composition_monitor import validate_task_outcomes

            outcomes = validate_task_outcomes(
                task["success"]["parameters"]["outcomes"], config.kwargs["program"]
            )
            config = replace(
                config,
                instruction=task["instruction"],
                kwargs={**config.kwargs, "task_outcomes": outcomes},
            )
        sensors = resolved.component(resolved.composition["sensor_rig"])["data"]["sensors"]
        if tuple(row["id"] for row in sensors) != config.cameras:
            raise ValueError("Sensor rig does not match this native controller/environment binding")
        return config

    def make_binding(self, resolved, request):
        from .bindings import make_binding

        binding = make_binding(self.legacy(resolved, request))
        if resolved.component(resolved.composition["task"])["data"]["success"]["parameters"].get(
            "outcomes"
        ):
            from .composition_backend import make_adapter

            binding.adapter.close()
            binding.adapter = make_adapter(self.task_config(resolved, request))
        return binding

    def behavior_parameters(self, resolved, seed):
        from .scenario import MANISKILL_RECIPES, sample_behavior

        return {} if self.recipe in MANISKILL_RECIPES else sample_behavior(seed)


def author_program(registry, composition, value):
    """Convert the existing table editor into immutable task/program/instance data."""
    from robogogogo_sdk.scenarios import component_reference

    from .composition import Program

    value = Program(value)
    composition = dict(composition)
    composition["environment"] = environment_for_room(registry, composition, value.value["room"])
    task = authored_definition(registry, composition, composition["task"])
    explicit = bool(task["data"]["success"]["parameters"].get("outcomes"))
    if not explicit:
        task["data"]["instruction"] = value.instruction
    if not explicit:
        task["data"]["roles"] = {
            row["id"]: "object" for row in value.value["objects"] + value.value["goals"]
        }
    if not explicit:
        task["id"] = "authored/tasks/" + scenario_hash(task["data"])[:24]
    program = authored_definition(registry, composition, composition["program"])
    program["data"]["task"] = component_reference(task)
    program["data"]["steps"] = [
        dict(
            skill=registry.reference("skill", "roboscenario/skills/" + row["skill"]),
            actor="robot0",
            arguments={key: v for key, v in row.items() if key != "skill"},
        )
        for row in value.value["steps"]
    ]
    program["id"] = "authored/programs/" + scenario_hash(program["data"])[:24]
    composition.update(
        task=component_reference(task),
        program=component_reference(program),
        definitions=([task] if not explicit or task["id"].startswith("authored/") else [])
        + [program],
        instances=[],
        parameters={"variation": value.value["variation"]},
    )
    for row in value.value["objects"] + value.value["goals"]:
        usage = "task-object" if row in value.value["objects"] else "goal"
        composition["instances"].append(
            dict(
                id=row["id"],
                asset=registry.reference("asset", "roboscenario/assets/" + row["kind"]),
                usage=usage,
                pose=dict(
                    frame="table", translation_m=[*row["position"], 0], rotation_xyzw=[0, 0, 0, 1]
                ),
                properties={
                    key: v for key, v in row.items() if key in ("color", "mass", "friction")
                },
            )
        )
    return composition


def author_world(registry, composition, world, target="block"):
    """Place older world-editor controls into asset instances and immutable task data."""
    from robogogogo_sdk.scenarios import component_reference

    from .scenario import Scenario
    from .world import World

    value = World.from_dict(world).to_dict()
    composition = dict(composition)
    composition["environment"] = environment_for_room(registry, composition, value["room"])
    composition["instances"] = [
        dict(
            id=row["id"],
            asset=registry.reference("asset", "roboscenario/assets/" + row["kind"]),
            usage="prop",
            pose=dict(
                frame="table", translation_m=[*row["position"], 0], rotation_xyzw=[0, 0, 0, 1]
            ),
            properties={key: v for key, v in row.items() if key in ("color", "mass")},
        )
        for row in value["objects"]
    ]
    composition["parameters"] = {"target": target, "world_variation": value["variation"]}
    template = registry.get(composition["template"])
    base = template["data"]["composition"]
    composition.update(task=base["task"], program=base["program"])
    composition.pop("definitions", None)
    if target != "block":
        template = registry.get(composition["template"])
        recipe = template["id"]
        task = registry.get(template["data"]["composition"]["task"])
        task["data"]["instruction"] = Scenario(recipe=recipe, target=target).instruction
        task["id"] = "authored/tasks/" + scenario_hash(task["data"])[:24]
        program = registry.get(template["data"]["composition"]["program"])
        program["data"]["task"] = component_reference(task)
        program["data"]["native"]["target_asset"] = registry.reference(
            "asset", "roboscenario/assets/" + target
        )
        program["id"] = "authored/programs/" + scenario_hash(program["data"])[:24]
        composition.update(
            task=component_reference(task),
            program=component_reference(program),
            definitions=[task, program],
        )
    return composition


def authored_definition(registry, composition, reference):
    import copy

    from robogogogo_sdk.scenarios import component_reference

    for definition in composition.get("definitions", []):
        if component_reference(definition) == reference:
            return copy.deepcopy(definition)
    return registry.get(reference)


def environment_for_room(registry, composition, room):
    if registry.get(composition["environment"])["data"]["room"] == room:
        return composition["environment"]
    binding = registry.get(composition["binding"])
    for reference in binding["data"]["supports"]["environment"]:
        if registry.get(reference)["data"]["room"] == room:
            return reference
    raise ValueError("Selected native binding has no environment for this room")
