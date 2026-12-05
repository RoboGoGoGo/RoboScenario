"""Built-in components use the same provider interface as external distributions."""

from pathlib import Path

from robogogogo_sdk.scenarios import component_reference

from .scenario import MANISKILL_RECIPES, RECIPE

_BUILTIN_CARDS = [
    {
        "id": "workcell-program-v1",
        "name": "Task composer · Build a sequence",
        "robots": "Panda · single arm",
        "description": "Arrange task objects and destinations, then compose reaching, picking, placing and pushing. Each step is checked through native contact physics.",
        "stages": ["reach", "pick", "place", "push"],
        "max_steps": 1600,
        "cameras": 3,
        "world_editor": False,
        "program_editor": True,
    },
    {
        "id": "workcell-pick-place-v1",
        "name": "Workcell · Pick and place",
        "robots": "Panda · single arm",
        "description": "Grasp the red block, lift it, move it to the blue tray, release and retreat.",
        "stages": ["approach", "descend", "close", "lift", "carry", "lower", "release", "retreat"],
        "max_steps": 400,
        "cameras": 3,
        "world_editor": True,
    },
    {
        "id": "dual-panda-pot-lift-v1",
        "name": "Dual Panda · Coordinated lift",
        "robots": "2 Panda arms",
        "description": "Reach both handles, establish two grasps and lift the pot level together.",
        "stages": ["approach", "descend", "close", "lift", "hold"],
        "max_steps": 320,
        "cameras": 4,
        "world_editor": True,
    },
    {
        "id": RECIPE,
        "name": "Panda · Red block lift",
        "robots": "Panda · single arm",
        "description": "The original compact lift reference, with its unchanged episode contract.",
        "stages": ["approach", "descend", "close", "lift", "hold"],
        "max_steps": 220,
        "cameras": 2,
        "world_editor": False,
    },
]


_BUILTIN_CARDS += [
    {
        "id": key,
        "name": "ManiSkill · "
        + {"PickCube-v1": "Pick cube", "StackCube-v1": "Stack cubes", "PushCube-v1": "Push cube"}[
            task
        ],
        "robots": "Panda · single arm",
        "description": instruction + " Uses the installed upstream motion-planning teacher.",
        "stages": ["move", "grasp", "release"],
        "max_steps": 400,
        "cameras": 1,
        "world_editor": False,
        "physics": "SAPIEN / PhysX",
        "runtime": "maniskill",
    }
    for key, (task, instruction) in MANISKILL_RECIPES.items()
]


def definition(kind, identity, name, data, *, capabilities=(), requires=()):
    return dict(
        schema="roboscenario-component-v1",
        kind=kind,
        id=identity,
        version="1.0.0",
        name=name,
        capabilities=list(capabilities),
        requires=list(requires),
        data=data,
    )


def builtin_provider():
    from . import __version__
    from .composition import SKILLS, default_program
    from .drivers import LegacyDriver
    from .platform import Provider
    from .scenario import Scenario
    from .world import ASSETS, default_world

    components, lookup, drivers = [], {}, {}

    def add(kind, name, data, *, identity=None, capabilities=(), requires=()):
        identity = identity or "roboscenario/" + kind + "s/" + name.lower().replace(" ", "-")
        value = definition(kind, identity, name, data, capabilities=capabilities, requires=requires)
        components.append(value)
        lookup[(kind, identity)] = component_reference(value)
        return lookup[(kind, identity)]

    envs = {}
    for room in ["lab", "warehouse"]:
        envs[room] = add(
            "environment",
            room,
            dict(
                frames={"world": None, "table": dict(parent="world", translation_m=[0, 0, 0.8])},
                gravity_m_s2=[0, 0, -9.81],
                workspace_m=dict(min=[-0.4, -0.4, 0.8], max=[0.4, 0.4, 1.3]),
                room=room,
                native={},
            ),
            capabilities=["table", "native-physics"],
        )
    robots = {}
    for mode, dimensions, space, frame in [
        ("osc", 7, "eef-pose-delta-and-gripper", "world"),
        ("joint", 8, "joint-position-and-gripper", "joint"),
    ]:
        robots[mode] = add(
            "robot",
            "panda-" + mode,
            dict(
                arms=["right"],
                end_effectors=[dict(id="gripper", parent="right", kind="parallel-jaw")],
                controls=[
                    dict(
                        id=mode,
                        space=space,
                        frame=frame,
                        units="declared per-channel by native EnvironmentSpec",
                        dimensions=dimensions,
                        frequency_hz=20,
                    )
                ],
                native={"model": "Panda"},
            ),
            capabilities=[
                "arm",
                "gripper",
                "manipulation",
                "eef-control" if mode == "osc" else "joint-control",
            ],
        )
    rigs = {}
    for name, cameras in [
        ("workcell", ["overview", "agentview", "robot0_eye_in_hand"]),
        ("dual", ["overview", "agentview", "robot0_eye_in_hand", "robot1_eye_in_hand"]),
        ("lift", ["agentview", "robot0_eye_in_hand"]),
        ("maniskill", ["base_camera"]),
    ]:
        rigs[name] = add(
            "sensor_rig",
            name,
            dict(
                sensors=[
                    dict(
                        id=camera,
                        modality="rgb",
                        parent_frame="native:" + camera,
                        pose=None,
                        calibration=None,
                        frequency_hz=20,
                        encoding="HWC-uint8-RGB",
                    )
                    for camera in cameras
                ]
            ),
            capabilities=["rgb"],
        )
    asset_refs = {}
    for kind, item in {
        **ASSETS,
        "region": dict(name="Flat goal region", size=[0.073, 0.073, 0.0002], dynamic=False),
    }.items():
        asset_refs[kind] = add(
            "asset",
            item["name"],
            dict(
                kind=kind,
                visual={
                    key: item[key]
                    for key in ["provider", "native", "archive_sha256"]
                    if key in item
                },
                collision=dict(
                    half_extents_m=item["size"],
                    representation="native" if item.get("native") or item.get("provider") else kind,
                ),
                physics=dict(
                    dynamic=item["dynamic"], mass_kg=None, friction=None, inertia_kg_m2=None
                ),
                license=item.get("license"),
            ),
            identity="roboscenario/assets/" + kind,
            capabilities=["rigid-body"],
        )
    skill_refs = {}
    for key, skill in SKILLS.items():
        parameters = dict(
            type="object",
            properties=dict(
                object={"type": "string"},
                attempts={"type": "integer", "minimum": 1, "maximum": 3},
                timeout={"type": "integer", "minimum": 30, "maximum": 600},
            ),
            required=["object"],
            additionalProperties=False,
        )
        if skill["goal"]:
            parameters["properties"]["goal"] = {"type": "string"}
            parameters["required"].append("goal")
        skill_refs[key] = add(
            "skill",
            key,
            dict(
                parameters_schema=parameters,
                preconditions=["declared actor resources available"],
                effects=[skill["description"]],
                resources=["actor.arm", "actor.gripper"],
            ),
            identity="roboscenario/skills/" + key,
            requires=["arm", "gripper", "eef-control"],
        )
    for card in _BUILTIN_CARDS:
        recipe = card["id"]
        composer = recipe == "workcell-program-v1"
        dual = recipe == "dual-panda-pot-lift-v1"
        mani = recipe in MANISKILL_RECIPES
        if mani:
            taskname = MANISKILL_RECIPES[recipe][0]
            environment = add(
                "environment",
                taskname,
                dict(
                    frames={"world": None},
                    gravity_m_s2=[0, 0, -9.81],
                    workspace_m=None,
                    room=None,
                    native=dict(backend="maniskill", task=taskname),
                ),
                capabilities=["native-physics"],
            )
        else:
            environment = envs["lab"]
        robot = robots["joint" if mani else "osc"]
        rig = rigs[
            "maniskill"
            if mani
            else "dual"
            if dual
            else "workcell"
            if card["cameras"] == 3
            else "lift"
        ]
        sample = Scenario(recipe=recipe, max_steps=card["max_steps"])
        evaluator = (
            "ordered-physical-program-v1"
            if composer
            else "dual-contact-level-lift-v1"
            if dual
            else "grasp-lift-place-release-v2"
            if recipe == "workcell-pick-place-v1"
            else "contact-lift-hold-v1"
            if recipe == RECIPE
            else "native:" + recipe
        )
        task = add(
            "task",
            card["name"],
            dict(
                instruction=sample.instruction,
                roles={},
                success=dict(evaluator=evaluator, parameters={}),
            ),
            identity="roboscenario/tasks/" + recipe,
            requires=["manipulation", "rgb"],
        )
        steps = []
        instances = []
        parameters = {}
        if composer:
            program = default_program()
            parameters = {"variation": program["variation"]}
            for row in program["objects"] + program["goals"]:
                instances.append(
                    dict(
                        id=row["id"],
                        asset=asset_refs[row["kind"]],
                        usage="task-object" if row in program["objects"] else "goal",
                        pose=dict(
                            frame="table",
                            translation_m=[*row["position"], 0],
                            rotation_xyzw=[0, 0, 0, 1],
                        ),
                        properties={
                            key: v for key, v in row.items() if key in ("color", "mass", "friction")
                        },
                    )
                )
            steps = [
                dict(
                    skill=skill_refs[row["skill"]],
                    actor="robot0",
                    arguments={key: v for key, v in row.items() if key != "skill"},
                )
                for row in program["steps"]
            ]
        if card["world_editor"]:
            world = default_world(dual)
            parameters = {"world_variation": world["variation"]}
            for row in world["objects"]:
                instances.append(
                    dict(
                        id=row["id"],
                        asset=asset_refs[row["kind"]],
                        usage="prop",
                        pose=dict(
                            frame="table",
                            translation_m=[*row["position"], 0],
                            rotation_xyzw=[0, 0, 0, 1],
                        ),
                        properties={key: v for key, v in row.items() if key in ("color", "mass")},
                    )
                )
        prog = add(
            "program",
            card["name"],
            dict(
                task=task,
                format="roboscenario-program-v1" if composer else "native-teacher-v1",
                steps=steps,
                native={} if composer else {"recipe": recipe},
            ),
            identity="roboscenario/programs/" + recipe,
        )
        binding = add(
            "binding",
            card["name"],
            dict(
                backend="maniskill"
                if mani
                else "roboscenario"
                if recipe != RECIPE
                else "robosuite",
                runtime="maniskill" if mani else "robosuite",
                supports=dict(
                    environment=[environment] if mani or recipe == RECIPE else list(envs.values()),
                    robot=[robot],
                    sensor_rig=[rig],
                    task=[task],
                    program=[prog],
                ),
                max_robots=2 if dual else 1,
                max_steps=2400 if composer else 400,
                camera_sizes=[64, 128, 256, 512],
                native=dict(
                    program_formats=["roboscenario-program-v1"]
                    if composer
                    else ["native-teacher-v1"]
                    if recipe == "workcell-pick-place-v1"
                    else [],
                    evaluators=[evaluator]
                    if composer or recipe == "workcell-pick-place-v1"
                    else [],
                    skills=list(skill_refs.values()) if composer else [],
                ),
            ),
            identity="roboscenario/bindings/" + recipe,
        )
        drivers[binding["id"]] = LegacyDriver(recipe)
        composition = dict(
            schema="roboscenario-composition-v1",
            environment=environment,
            robots={f"robot{i}": dict(component=robot, pose=None) for i in range(2 if dual else 1)},
            sensor_rig=rig,
            task=task,
            program=prog,
            binding=binding,
            instances=instances,
            parameters=parameters,
        )
        add(
            "scenario",
            card["name"],
            dict(
                composition=composition,
                generation=dict(max_steps=card["max_steps"], camera_size=256),
                presentation=dict(
                    description=card["description"],
                    stages=card["stages"],
                    world_editor=card["world_editor"],
                    program_editor=composer,
                    target_editor=recipe == "workcell-pick-place-v1",
                ),
            ),
            identity=recipe,
        )
    root = Path(__file__).parent
    sources = {path.name: path for path in root.iterdir() if path.suffix in (".py", ".json")}
    return Provider("roboscenario.builtin", __version__, components, drivers, sources)
