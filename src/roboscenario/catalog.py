"""Supported, executable recipes and procedural assets, rather than unqualified demos."""

from .scenario import MANISKILL_RECIPES, RECIPE
from .world import ASSETS, COLORS, TARGETS, default_world, world_presets

RECIPES = [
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


RECIPES += [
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


def catalog():
    return {
        "recipes": RECIPES,
        "assets": ASSETS,
        "targets": TARGETS,
        "world_presets": world_presets(),
        "colors": COLORS,
        "default_world": default_world(),
        "default_recipe": "workcell-pick-place-v1",
    }
