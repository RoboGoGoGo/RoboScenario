"""Distinguish Tiago spawn-frame errors from collision-rejected drawer stances."""

import argparse
import importlib.util
from dataclasses import replace
from pathlib import Path

import numpy as np
from robocasa.utils.env_utils import detect_robot_collision, set_robot_to_position
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import write_json
from roboscenario.kitchen_tasks import register_tasks


def solver_tool():
    spec = importlib.util.spec_from_file_location(
        "parallel_native_body", Path(__file__).with_name("probe-kitchen-parallel-body.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(path):
    demo = Episode(path)
    config = replace(demo.spec.config, cameras=())
    if config.robots != ("Tiago",):
        raise ValueError("Use a recorded Tiago fixture configuration")
    adapter = make_environment(config)
    try:
        solver_tool().use_pgs(adapter)
        adapter.reset(demo.manifest["seed"])
        native = adapter.env
        sim = native.sim
        base = native.robots[0].part_controllers["base"]
        original, _ = base.get_base_pose()
        intended = np.asarray(native.init_robot_base_pos)
        handle = sim.data.get_geom_xpos(f"{native.drawer.name}_door_handle_reg_main")
        frame = sim.data.get_body_xmat(native.drawer.root_body)
        front, side = -frame[:2, 1], frame[:2, 0]
        state = sim.get_state()
        poses = []
        for distance in (.45, .60, .75, .92, 1.10):
            for shift in (-.29, 0., .29):
                target = np.r_[handle[:2] + front * distance + side * shift, original[2]]
                sim.set_state(state)
                set_robot_to_position(native, target)
                sim.forward()
                measured, _ = base.get_base_pose()
                collision = detect_robot_collision(native)
                pairs = []
                for contact in sim.data.contact[:sim.data.ncon]:
                    names = [sim.model.geom_id2name(i) or "" for i in (contact.geom1, contact.geom2)]
                    if sum(name.startswith(("robot0_", "gripper0_", "mobilebase0_")) for name in names) == 1:
                        pairs.append(names)
                poses.append({"requested_world_m": target.tolist(), "actual_world_m": measured.tolist(),
                              "distance_to_handle_m": distance, "side_shift_m": shift,
                              "placement_error_m": float(np.linalg.norm(target[:2] - measured[:2])),
                              "physical_collision": collision, "contacts": pairs[:10]})
        sim.set_state(state)
        return {"archive": str(path), "stock_intended_m": intended.tolist(),
                "stock_after_settle_m": original.tolist(), "grid": poses}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    register_tasks()
    write_json(args.output, {"scope": "Post-reset static simulator coordinates only, no task actions",
                             "episodes": [measure(path) for path in args.archives]})


if __name__ == "__main__":
    main()
