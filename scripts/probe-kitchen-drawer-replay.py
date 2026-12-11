"""Trace drawer contacts by replaying public-policy archives from their exact reset."""

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_tasks import (
    STATION_CLOSE_TASK,
    STATION_DRAWER_MICROWAVE_TASK,
    STATION_OPEN_TASK,
    STATION_PANTRY_CLOSE_TASK,
    STATION_TRANSFER_CLOSE_TASK,
    register_tasks,
)


def trace(path, student_prefix=None):
    episode = Episode(path)
    config = episode.spec.config
    if (config.task not in ("OpenDrawer", "CloseDrawer", STATION_CLOSE_TASK, STATION_OPEN_TASK, STATION_TRANSFER_CLOSE_TASK,
                            STATION_DRAWER_MICROWAVE_TASK, STATION_PANTRY_CLOSE_TASK)
            or config.robots not in (("PandaOmron",), ("Tiago",))):
        raise ValueError("A recorded PandaOmron or Tiago drawer-close episode is needed")
    original = episode.observation(0)
    prefix = None
    runtime = episode.manifest["policy"]["runtime"]
    if student_prefix is not None:
        prefix = json.loads(student_prefix.read_text())
        if (file_hash(student_prefix) != runtime.get("student_prefix_sha256")
                or prefix["intervention_sha256"] != observation_hash(original)
                or len(prefix["actions"]) != runtime["prefix_steps"]):
            raise ValueError("Recovery prefix does not match its recorded expert suffix")
    elif "student_prefix_sha256" in runtime:
        raise ValueError("Recovery archive needs its separately recorded prefix to recreate the start")
    adapter = make_environment(config)
    try:
        if runtime.get("solver_profile") == "pgs" or any(runtime.get(flag) for flag in (
            "drawer_stance_profile", "wheel_floor_support", "rolling_floor_contacts",
        )):
            source = Path(__file__).with_name("probe-kitchen-parallel-body.py")
            spec = importlib.util.spec_from_file_location("parallel_native_profile", source)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if runtime.get("solver_profile") == "pgs":
                module.use_pgs(adapter)
            if runtime.get("wheel_floor_support"):
                module.use_wheel_floor_support(adapter)
            if runtime.get("drawer_stance_profile"):
                module.use_drawer_stance(adapter, open_handle=runtime.get("open_handle_stance", False))
            if runtime.get("rolling_floor_contacts"):
                module.use_rolling_floor_contacts(adapter)
        for _ in range(8):
            actual = adapter.reset(episode.manifest["seed"])
            if prefix is not None:
                if observation_hash(actual) != prefix["reset_sha256"]:
                    continue
                for action in prefix["actions"]:
                    result = adapter.step(action)
                    if result.terminated or result.truncated:
                        raise ValueError("Recorded prefix no longer reaches the intervention state")
                    actual = result.observation
            if np.array_equal(original.state, actual.state) and all(
                np.array_equal(original.images[key], actual.images[key]) for key in original.images
            ):
                break
        else:
            raise ValueError(f"The recorded native start was not reproduced for {path.name}")
        env = adapter.env
        for camera in config.cameras:
            observable = env._observables[f"{camera}_image"]
            observable.set_enabled(False)
            observable.set_active(False)
        robot = env.robots[0]
        arm = robot.part_controllers["right"]
        base = robot.part_controllers.get("base")
        drawer = env.drawer
        grab = set(robot.gripper["right"].contact_geoms)
        handle = f"{drawer.name}_door_handle_reg_main"
        sim = env.sim
        composite = config.task in (STATION_TRANSFER_CLOSE_TASK,STATION_PANTRY_CLOSE_TASK)
        appliance_program = config.task == STATION_DRAWER_MICROWAVE_TASK
        if composite:
            from robocasa.utils.object_utils import check_obj_fixture_contact

        frame = sim.data.get_body_xmat(drawer.root_body)
        axes = np.column_stack((-frame[:, 1], frame[:, 0], frame[:, 2]))
        frames, contacted_at = [], []
        open_fractions = []
        gripper_geom_ids = {sim.model.geom_name2id(name) for name in grab}
        specified = robot.gripper["right"].important_geoms
        pad_groups = [[sim.model.geom_name2id(name) for name in specified[tag]]
                      for tag in ("left_fingerpad", "right_fingerpad")]
        pads = pad_groups[0]+pad_groups[1]
        drawer_ids = {i for i, name in enumerate(sim.model.geom_names)
                      if name is not None and name.startswith(f"{drawer.name}_")}
        robot_prefixes = (robot.robot_model.naming_prefix, robot.gripper["right"].naming_prefix)
        if robot.robot_model.base is not None:
            robot_prefixes += (robot.robot_model.base.naming_prefix,)
        robot_geom_ids = {i for i, name in enumerate(sim.model.geom_names)
                          if name is not None and name.startswith(robot_prefixes)}

        def observe(tick):
            anchor = sim.data.get_geom_xpos(handle).copy()
            error = (arm.ref_pos - anchor) @ axes
            fraction = float(next(iter(drawer.get_door_state(env).values())))
            open_fractions.append(fraction)
            contacts = list({
                tuple(sim.model.geom_id2name(i) for i in sorted((item.geom1, item.geom2)))
                for item in sim.data.contact[:sim.data.ncon]
                if ((item.geom1 in gripper_geom_ids and item.geom2 in drawer_ids) or
                    (item.geom2 in gripper_geom_ids and item.geom1 in drawer_ids))
            })
            contacted_at.extend([tick] if contacts else [])
            if tick % 5 == 0 or tick == episode.steps:
                unrelated = {
                    tuple(sim.model.geom_id2name(i) for i in sorted((item.geom1, item.geom2)))
                    for item in sim.data.contact[:sim.data.ncon]
                    if (item.geom1 in gripper_geom_ids) != (item.geom2 in gripper_geom_ids)
                    and item.geom1 not in drawer_ids and item.geom2 not in drawer_ids
                }
                robot_environment = set()
                for item in sim.data.contact[:sim.data.ncon]:
                    if (item.geom1 in robot_geom_ids) == (item.geom2 in robot_geom_ids):
                        continue
                    link, outside = ((item.geom1, item.geom2) if item.geom1 in robot_geom_ids
                                     else (item.geom2, item.geom1))
                    robot_environment.add((sim.model.geom_id2name(link) or str(link),
                                           sim.model.geom_id2name(outside) or str(outside)))
                position, orientation = base.get_base_pose() if base else (None, None)
                frames.append({
                    "tick": tick, "open_fraction": fraction,
                    "tip_minus_handle_front_side_up_m": error.tolist(),
                    "pads_minus_handle_front_side_up_m": ((sim.data.geom_xpos[pads].mean(0) - anchor) @ axes).tolist(),
                    "individual_pads_minus_handle_front_side_up_m": [
                        ((sim.data.geom_xpos[ids].mean(0)-anchor)@axes).tolist() for ids in pad_groups
                    ],
                    "base_xyz_m": position.tolist() if base else None,
                    "base_yaw_rad": float(np.arctan2(orientation[1,0],orientation[0,0])) if base else None,
                    "drawer_gripper_contacts": sorted(contacts),
                    "other_gripper_contacts": sorted(unrelated),
                    "robot_environment_contacts": sorted(robot_environment),
                    **({"transfer_phase_completed": bool(env.transfer_phase_completed),
                        "mug_still_on_prep_worktop": bool(check_obj_fixture_contact(env, "obj", env.prep_counter))}
                       if composite else {}),
                    **({"drawer_phase_completed": bool(env.order.first_confirmed),
                        "microwave_on": bool(env.microwave.get_state()["turned_on"])} if appliance_program else {}),
                })

        observe(0)
        for tick, command in enumerate(episode.data["action"], 1):
            env.step(command)
            observe(tick)
        final = bool(env._check_success())
        if episode.summary()["success"] is not final:
            raise ValueError(f"Outcome diverged on replay of {path.name}")
        return {
            "archive": str(path), "archive_sha256": file_hash(path), "steps": episode.steps,
            "layout": adapter.spec.task_metadata["layout_id"],
            "style": adapter.spec.task_metadata["style_id"],
            "body": config.robots[0], "solver_profile": runtime.get("solver_profile", "stock"),
            "action_slices": {key: list(bounds) for key, bounds in
                              robot.composite_controller._action_split_indexes.items()},
            "seed": episode.manifest["seed"], "native_success": final,
            "student_prefix_steps": 0 if prefix is None else len(prefix["actions"]),
            "start_open_fraction": open_fractions[0], "min_open_fraction": min(open_fractions),
            "end_open_fraction": open_fractions[-1], "first_contact_tick": min(contacted_at, default=None),
            "contact_tick_count": len(contacted_at), "trace": frames,
        }
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--student-prefix", type=Path)
    args = parser.parse_args()
    if args.student_prefix is not None and len(args.archive) != 1:
        raise ValueError("Match one recovery prefix to one expert archive")
    register_tasks()
    write_json(args.output, {
        "scope": "Exact public reset and archived actions with privileged diagnostics after the fact",
        "episodes": [trace(path, args.student_prefix) for path in args.archive],
    })


if __name__ == "__main__":
    main()
