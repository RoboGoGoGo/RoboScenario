"""Recipe-specific physical outcome checks; programs do not label themselves successful."""

from .native import PandaLift
from .programs import DualLiftProgram, WorkcellProgram
from .scenario import MANISKILL_RECIPES, RECIPE, LiftProgram
from .workcell import make_adapter


class WorkcellBinding:
    def __init__(self, scenario):
        self.scenario = scenario
        self.dual = scenario.recipe == "dual-panda-pot-lift-v1"
        self.adapter = make_adapter(scenario.task_config())

    def reset(self, seed):
        observation = self.adapter.reset(seed)
        n = self.adapter.env
        self.spec = self.adapter.spec
        self.initial_cube = self.position().copy()
        self.half_height = 0.07 if self.dual else float(n.cube.size[2])
        self.parameters = {
            "target_position_m": self.initial_cube.tolist(),
            "assets": n.authored_assets,
            "robot_state": observation.state.tolist(),
            "goal_xy": None if self.dual else n.goal.tolist(),
            "world": self.spec.task_metadata["world"],
            "target_asset": self.spec.task_metadata["target_asset"],
            "external_assets": self.spec.task_metadata["external_assets"],
        }
        return observation

    def position(self):
        n = self.adapter.env
        return n.sim.data.body_xpos[n.pot_body_id if self.dual else n.cube_body_id].copy()

    def program(self, parameters):
        return (DualLiftProgram if self.dual else WorkcellProgram)(self, parameters)

    def step(self, action):
        return self.adapter.step(action)

    def close(self):
        self.adapter.close()


def make_binding(scenario):
    if scenario.composition is not None:
        return scenario._resolved.driver.make_binding(scenario._resolved, scenario)
    if scenario.recipe == "workcell-program-v1":
        from .skills import ProgramBinding

        return ProgramBinding(scenario)
    if scenario.recipe in MANISKILL_RECIPES:
        from .maniskill import ManiSkillBinding

        return ManiSkillBinding(scenario)
    if scenario.recipe == RECIPE:
        return PandaLift(scenario)
    return WorkcellBinding(scenario)


def make_program(binding, parameters):
    return (
        binding.program(parameters)
        if hasattr(binding, "program")
        else LiftProgram(binding.initial_cube, parameters)
    )
