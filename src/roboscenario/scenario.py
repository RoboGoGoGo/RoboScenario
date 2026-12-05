"""Bounded recipe inputs; scene and behavior sampling share an explicit seed."""

from dataclasses import asdict, dataclass

import numpy as np

SCHEMA = "roboscenario-job-v1"
RECIPE = "panda-red-block-lift-v1"
INSTRUCTION = "Pick up and hold the red block above the table."
MANISKILL_RECIPES = {
    "maniskill-pick-cube-v1": ("PickCube-v1", "Pick up the cube and move it to the green goal."),
    "maniskill-stack-cube-v1": (
        "StackCube-v1",
        "Stack the red cube on the green cube and release it.",
    ),
    "maniskill-push-cube-v1": ("PushCube-v1", "Push the cube into the goal region."),
}


@dataclass(frozen=True)
class Scenario:
    train_seeds: tuple[int, ...] = (0, 1)
    validation_seeds: tuple[int, ...] = (100000,)
    max_steps: int = 220
    camera_size: int = 128
    schema: str = SCHEMA
    recipe: str = RECIPE
    world: dict | None = None
    target: str = "block"
    program: dict | None = None

    composition: dict | None = None
    resolution_lock: dict | None = None

    def __post_init__(self):
        if self.composition is not None:
            from robogogogo_sdk.scenarios import validate_generation_job

            from .platform import get_registry

            resolved = get_registry().resolve(self.composition, expected_lock=self.resolution_lock)
            definition = resolved.component(resolved.composition["binding"])["data"]
            validate_generation_job(
                dict(
                    schema="roboscenario-generation-v1",
                    composition=resolved.composition,
                    train_seeds=list(self.train_seeds),
                    validation_seeds=list(self.validation_seeds),
                    max_steps=self.max_steps,
                    camera_size=self.camera_size,
                )
            )
            if (
                self.max_steps > definition["max_steps"]
                or self.camera_size not in definition["camera_sizes"]
            ):
                raise ValueError("Generation settings exceed the selected native binding")
            object.__setattr__(self, "_resolved", resolved)
            object.__setattr__(
                self,
                "recipe",
                resolved.composition.get("template", resolved.composition["binding"])["id"],
            )
            object.__setattr__(self, "resolution_lock", resolved.lock())
            return
        if self.resolution_lock is not None:
            raise ValueError("Resolution locks require a component composition")
        if self.schema != SCHEMA or self.recipe not in (
            RECIPE,
            "workcell-pick-place-v1",
            "dual-panda-pot-lift-v1",
            *MANISKILL_RECIPES,
            "workcell-program-v1",
        ):
            raise ValueError("Unsupported scenario schema or recipe")
        from .world import TARGETS

        if self.target not in TARGETS or (
            self.recipe != "workcell-pick-place-v1" and self.target != "block"
        ):
            raise ValueError("Target selection is supported only for workcell pick and place")
        if self.recipe in MANISKILL_RECIPES and self.world is not None:
            raise ValueError(
                "ManiSkill recipes use their native scenes; world editing is not supported"
            )
        if self.program is not None and self.recipe != "workcell-program-v1":
            raise ValueError("Program authoring requires the task composer recipe")
        if self.recipe == "workcell-program-v1":
            from .composition import Program, default_program

            Program(self.program if self.program is not None else default_program())
        if self.world is not None:
            from .world import World

            World.from_dict(self.world)
        seeds = (*self.train_seeds, *self.validation_seeds)
        if not self.train_seeds or not self.validation_seeds or not 2 <= len(seeds) <= 256:
            raise ValueError("Provide nonempty train/validation seeds, at most 256 attempts total")
        if any(type(seed) is not int or not 0 <= seed < 1000000 for seed in seeds):
            raise ValueError("Seeds must be integers in [0, 1000000)")
        if len(set(seeds)) != len(seeds):
            raise ValueError("Train/validation seeds must be distinct and disjoint")
        limit = 2400 if self.recipe == "workcell-program-v1" else 400
        if type(self.max_steps) is not int or not 1 <= self.max_steps <= limit:
            raise ValueError(f"max_steps must be an integer in [1, {limit}]")
        if type(self.camera_size) is not int or self.camera_size not in (64, 128, 256, 512):
            raise ValueError("camera_size must be 64, 128, 256 or 512")

    @classmethod
    def from_dict(cls, value):
        value = dict(value)
        if value.get("schema") == "roboscenario-generation-v1":
            from robogogogo_sdk.scenarios import validate_generation_job

            value = validate_generation_job(value)
            value.pop("schema")
        for key in ("train_seeds", "validation_seeds"):
            if key in value:
                if not isinstance(value[key], list):
                    raise ValueError(f"{key} must be a list")
                value[key] = tuple(value[key])
        return cls(**value)

    def to_dict(self):
        if self.composition is not None:
            return dict(
                schema="roboscenario-generation-v1",
                composition=self._resolved.composition,
                train_seeds=list(self.train_seeds),
                validation_seeds=list(self.validation_seeds),
                max_steps=self.max_steps,
                camera_size=self.camera_size,
                resolution_lock=self._resolved.lock(),
            )
        return {
            key: value
            for key, value in asdict(self).items()
            if key not in ("composition", "resolution_lock")
        }

    def attempts(self):
        for split, seeds in (("train", self.train_seeds), ("validation", self.validation_seeds)):
            for seed in seeds:
                yield split, seed

    @property
    def runtime(self):
        if self.composition is not None:
            return self._resolved.component(self.composition["binding"])["data"]["runtime"]
        return "maniskill" if self.recipe in MANISKILL_RECIPES else "robosuite"

    def behavior_parameters(self, seed):
        if self.composition is not None:
            return self._resolved.driver.behavior_parameters(self._resolved, seed)
        return {} if self.recipe in MANISKILL_RECIPES else sample_behavior(seed)

    @property
    def instruction(self):
        if self.composition is not None:
            return self.task_config().instruction
        if self.recipe == "workcell-program-v1":
            from .composition import Program, default_program

            return Program(
                self.program if self.program is not None else default_program()
            ).instruction
        if self.recipe in MANISKILL_RECIPES:
            return MANISKILL_RECIPES[self.recipe][1]
        from .world import TARGETS

        return {
            RECIPE: INSTRUCTION,
            "workcell-pick-place-v1": "Pick up the "
            + (
                "red block"
                if self.target == "block"
                else TARGETS[self.target]["name"].replace("YCB · ", "").lower()
            )
            + " and place it inside the blue tray.",
            "dual-panda-pot-lift-v1": "Use both Panda arms to lift and hold the two-handled pot level.",
        }[self.recipe]

    def task_config(self):
        if self.composition is not None:
            return self._resolved.driver.task_config(self._resolved, self)
        from robogogogo.workbench.contracts import TaskConfig

        if self.recipe == "workcell-program-v1":
            from .composition import Program, default_program
            from .world import ASSETS, World

            program = Program(self.program if self.program is not None else default_program())
            world = World.from_dict(
                self.world
                if self.world is not None
                else {
                    "schema": "roboscenario-world-v1",
                    "objects": [],
                    "room": program.value["room"],
                }
            )
            locks = {
                **program.asset_locks,
                **{
                    obj["kind"]: ASSETS[obj["kind"]]["archive_sha256"]
                    for obj in world.objects
                    if ASSETS[obj["kind"]].get("provider") == "ycb"
                },
            }
            return TaskConfig(
                "roboscenario",
                "WorkcellProgram",
                self.instruction,
                robots=("Panda",),
                control_hz=20,
                max_steps=self.max_steps,
                cameras=("overview", "agentview", "robot0_eye_in_hand"),
                camera_size=(self.camera_size, self.camera_size),
                kwargs={
                    "state_mode": "eef",
                    "program": program.to_dict(),
                    "world": world.to_dict(),
                    **({"asset_lock": locks} if locks else {}),
                },
            )
        if self.recipe in MANISKILL_RECIPES:
            return TaskConfig(
                "maniskill",
                MANISKILL_RECIPES[self.recipe][0],
                self.instruction,
                robots=("panda",),
                control_hz=20,
                max_steps=self.max_steps,
                cameras=("base_camera",),
                camera_size=(self.camera_size, self.camera_size),
                kwargs={"control_mode": "pd_joint_pos", "sim_backend": "physx_cpu"},
            )
        if self.recipe == RECIPE:
            return TaskConfig(
                "robosuite",
                "Lift",
                self.instruction,
                robots=("Panda",),
                control_hz=20,
                max_steps=self.max_steps,
                cameras=("agentview", "robot0_eye_in_hand"),
                camera_size=(self.camera_size, self.camera_size),
                kwargs={"state_mode": "eef", "policy_profile": "libero-osc"},
            )
        from .world import ASSETS, World, default_world

        dual = self.recipe == "dual-panda-pot-lift-v1"
        world = World.from_dict(self.world if self.world is not None else default_world(dual))
        locks = {
            key: ASSETS[key]["archive_sha256"]
            for key in sorted({obj["kind"] for obj in world.objects} | {self.target})
            if key in ASSETS and ASSETS[key].get("provider") == "ycb"
        }
        return TaskConfig(
            "roboscenario",
            "DualPandaLift" if dual else "WorkcellPickPlace",
            self.instruction,
            robots=("Panda", "Panda") if dual else ("Panda",),
            control_hz=20,
            max_steps=self.max_steps,
            cameras=("overview", "agentview", "robot0_eye_in_hand", "robot1_eye_in_hand")
            if dual
            else ("overview", "agentview", "robot0_eye_in_hand"),
            camera_size=(self.camera_size, self.camera_size),
            kwargs={
                "state_mode": "proprio" if dual else "eef",
                "world": world.to_dict(),
                **({"target": self.target} if self.target != "block" else {}),
                **({"asset_lock": locks} if locks else {}),
            },
        )


def sample_behavior(seed):
    rng = np.random.default_rng(seed)
    return {
        "gain": float(rng.uniform(9, 13)),
        "approach_height": float(rng.uniform(0.12, 0.16)),
        "lift_height": float(rng.uniform(0.17, 0.21)),
        "close_steps": int(rng.integers(18, 25)),
    }


class LiftProgram:
    """Feedback-controlled stages; receives ground truth only as a declared teacher."""

    def __init__(self, cube_position, parameters):
        self.origin = np.asarray(cube_position, dtype=float).copy()
        self.parameters = parameters
        self.stage = "approach"
        self.stage_steps = 0

    def act(self, state):
        target = self.origin.copy()
        height = {
            "approach": self.parameters["approach_height"],
            "descend": 0.005,
            "close": 0.005,
            "lift": self.parameters["lift_height"],
            "hold": self.parameters["lift_height"],
        }[self.stage]
        target[2] += height
        grip = 1 if self.stage in ("close", "lift", "hold") else -1
        action = np.r_[
            np.clip((target - state[:3]) * self.parameters["gain"], -0.5, 0.5), 0, 0, 0, grip
        ]
        stage = self.stage
        self.stage_steps += 1
        # The emitted action belongs to the old stage; transitions affect the next action.
        distance = np.linalg.norm(target - state[:3])
        if self.stage == "approach" and distance < 0.012:
            self.stage, self.stage_steps = "descend", 0
        elif self.stage == "descend" and distance < 0.008:
            self.stage, self.stage_steps = "close", 0
        elif self.stage == "close" and self.stage_steps >= self.parameters["close_steps"]:
            self.stage, self.stage_steps = "lift", 0
        elif self.stage == "lift" and distance < 0.015:
            self.stage, self.stage_steps = "hold", 0
        return action, stage
