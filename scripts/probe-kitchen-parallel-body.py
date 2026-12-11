"""Qualify a parallel-jaw body through real native controls and public archives."""

import argparse
import json
from dataclasses import replace
from pathlib import Path
from types import FunctionType, MethodType
from xml.etree.ElementTree import SubElement, fromstring, tostring

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_navigation import fixture_footprints
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks
from roboscenario.parallel_press import (
    PanelContactDrawerTeacher,
    ParallelJawDrawerTeacher,
    ParallelJawPressTeacher,
    ProgressDrawerTeacher,
)


def use_pgs(adapter):
    import mujoco

    make_native = adapter._native_factory()

    def make(**kwargs):
        native = make_native(**kwargs)
        initialize = native._initialize_sim

        def setup(*args, **options):
            result = initialize(*args, **options)
            native.sim.model.opt.solver = mujoco.mjtSolver.mjSOL_PGS
            native.sim.model.opt.iterations = max(native.sim.model.opt.iterations, 60)
            return result

        native._initialize_sim = setup
        return native

    adapter._native_factory = lambda: make


def use_drawer_stance(adapter, *, open_handle=False):
    """Give a second body a nearby, screened stance without changing the task."""
    import mujoco

    make_native = adapter._native_factory()

    def make(**kwargs):
        native = make_native(**kwargs)
        reset = native._reset_internal

        def setup(*args, **options):
            sim = native.sim
            drawer = native.drawer
            frame = sim.data.get_body_xmat(drawer.root_body)
            handle = sim.data.get_geom_xpos(f"{drawer.name}_door_handle_reg_main")
            front, side = -frame[:2, 1], frame[:2, 0]
            if open_handle:
                limits = []
                for name in drawer._joint_infos:
                    index = sim.model.joint_name2id(name)
                    if sim.model.jnt_type[index] != mujoco.mjtJoint.mjJNT_SLIDE:
                        continue
                    low, high = sim.model.jnt_range[index]
                    q = sim.data.qpos[sim.model.jnt_qposadr[index]]
                    axis = sim.data.xaxis[index][:2]
                    limits.extend(((low - q) * axis, (high - q) * axis))
                if not limits:
                    raise ValueError("Drawer stance needs a physical slider joint")
                displacement = max(limits, key=lambda offset: float(offset @ front))
                handle = handle.copy()
                handle[:2] += displacement
            floors, obstacles = fixture_footprints(sim.model._model, sim.data._data)
            stand = None
            radius = 0.27
            for distance in (0.66, 0.76, 0.88):
                for shift in (0.0, -0.20, 0.20, -0.34, 0.34):
                    target = handle[:2] + distance * front + shift * side
                    if not any(np.all(target >= lo + radius) and np.all(target <= hi - radius)
                               for lo, hi in floors):
                        continue
                    if any(np.linalg.norm(target - np.clip(target, lo, hi)) < radius for lo, hi in obstacles):
                        continue
                    stand = target
                    break
                if stand is not None:
                    break
            if stand is None:
                raise ValueError("No geometrically screened Tiago stance near the drawer")
            previous = native.init_robot_base_pos_anchor
            policy_start = np.asarray(previous).copy()
            policy_start[:2] = stand
            native.init_robot_base_pos_anchor = policy_start
            try:
                return reset(*args, **options)
            finally:
                native.init_robot_base_pos_anchor = previous

        native._reset_internal = setup
        return native

    adapter._native_factory = lambda: make


def permits_wheel_floor(robot_geom, other_geom):
    return (other_geom.startswith("floor_")
            and robot_geom.startswith("robot0_")
            and ("wheel_" in robot_geom or "caster" in robot_geom))


def tiago_non_support_collision(native):
    from robosuite.utils.mjcf_utils import find_elements

    sim = native.sim
    if native.robot_geom_ids is None:
        tags = find_elements(root=native.robots[0].robot_model.root, tags="geom", return_first=False)
        native.robot_geom_ids = {sim.model.geom_name2id(item.get("name")) for item in tags
                                 if item.get("name") is not None}
    for contact in sim.data.contact[:sim.data.ncon]:
        first, second = contact.geom1, contact.geom2
        first_robot, second_robot = first in native.robot_geom_ids, second in native.robot_geom_ids
        if first_robot == second_robot:
            continue
        robot, other = (first, second) if first_robot else (second, first)
        if not (abs(float(contact.frame[2])) >= 0.85 and
                permits_wheel_floor(sim.model.geom_id2name(robot) or "", sim.model.geom_id2name(other) or "")):
            return True
    return False


def with_globals(fn, **values):
    return FunctionType(fn.__code__, {**fn.__globals__, **values}, fn.__name__, fn.__defaults__, fn.__closure__)


def use_wheel_floor_support(adapter):
    """Permit wheel support in this reset, without patching vendor collision checks."""
    make_native = adapter._native_factory()

    def make(**kwargs):
        native = make_native(**kwargs)
        reset = native._reset_internal.__func__
        utility = reset.__globals__["EnvUtils"]

        class TiagoResetUtilities:
            set_robot_base = staticmethod(with_globals(utility.set_robot_base,
                                                      detect_robot_collision=tiago_non_support_collision))

            def __getattr__(self, name):
                return getattr(utility, name)

        native._reset_internal = MethodType(with_globals(reset, EnvUtils=TiagoResetUtilities()), native)
        return native

    adapter._native_factory = lambda: make


def rolling_contacts_xml(xml):
    """Approximate rolling only between Tiago's rigid wheel shapes and the floor."""
    root = fromstring(xml)
    names = [geom.get("name", "") for geom in root.findall("worldbody//geom")
             if int(geom.get("contype", "1")) or int(geom.get("conaffinity", "1"))]
    floors = [name for name in names if name.startswith("floor_") and "backing" not in name]
    rolling = {(robot, floor) for robot in names for floor in floors if permits_wheel_floor(robot, floor)}
    if not rolling:
        raise ValueError("The Tiago rolling profile requires named physical wheel and floor geometry")
    contacts = root.find("contact")
    if contacts is None:
        contacts = SubElement(root, "contact")
    authored = {frozenset((pair.get("geom1"), pair.get("geom2"))) for pair in contacts.findall("pair")}
    for robot, floor in sorted(rolling):
        if frozenset((robot, floor)) in authored:
            raise ValueError("The rolling profile must not replace an authored contact pair")
        SubElement(contacts, "pair", {"geom1": robot, "geom2": floor, "condim": "3",
                                     "friction": ".055 .055 .005 .0001 .0001"})
    return tostring(root, encoding="unicode")


def use_rolling_floor_contacts(adapter):
    make_native = adapter._native_factory()

    def make(**kwargs):
        native = make_native(**kwargs)
        native.set_xml_processor(rolling_contacts_xml)
        return native

    adapter._native_factory = lambda: make


def run(group, robot, seed, output, solver, drawer_stance=False, wheel_support=False, open_handle=False,
        progress=False, rolling_contacts=False, calibrated_drive=False, measured_reach=False, panel_contact=False):
    base = TaskConfig.from_dict(group["config"])
    env, writer = make_environment(replace(base, robots=(robot,))), None
    row = {"group": group["id"], "body": robot, "seed": seed, "success": None, "error": None,
           "solver_profile": solver, "drawer_stance_profile": drawer_stance, "wheel_floor_support": wheel_support,
           "open_handle_stance": open_handle, "rolling_floor_contacts": rolling_contacts,
           "calibrated_drive": calibrated_drive, "measured_reach": measured_reach, "panel_contact": panel_contact}
    try:
        if solver == "pgs":
            use_pgs(env)
        if wheel_support:
            use_wheel_floor_support(env)
        if drawer_stance:
            use_drawer_stance(env, open_handle=open_handle)
        if rolling_contacts:
            use_rolling_floor_contacts(env)
        obs = env.reset(seed)
        row["effective_solver"] = int(env.env.sim.model.opt.solver)
        row["control_dim"] = len(env.spec.action_names)
        row["cameras"] = list(obs.images)
        controller = (ParallelJawPressTeacher(env) if base.task == "TurnOnMicrowave" else
                      PanelContactDrawerTeacher(env) if panel_contact else
                      ProgressDrawerTeacher(env, calibrated_drive=calibrated_drive,
                                            measured_reach=measured_reach) if progress
                      else ParallelJawDrawerTeacher(env))
        if isinstance(controller, ParallelJawDrawerTeacher):
            base_pos, _ = controller.base.get_base_pose()
            base_pos = base_pos.copy()
            handle = controller.sim.data.geom_xpos[controller.button]
            row["initial_base_to_handle_m"] = float(np.linalg.norm(base_pos[:2] - handle[:2]))
            row["initial_drawer_fraction"] = float(min(controller.fixture.get_door_state(controller.native).values()))
        writer = EpisodeWriter(output, env.spec, obs, seed=seed,
                               policy={"name": "parallel-jaw-body-calibration", "runtime": {"uses_privileged_state": True,
                                       "solver_profile": solver, "drawer_stance_profile": drawer_stance,
                                       "wheel_floor_support": wheel_support, "open_handle_stance": open_handle,
                                       "progress_drawer_teacher": progress, "rolling_floor_contacts": rolling_contacts,
                                       "calibrated_drive": calibrated_drive, "measured_reach": measured_reach,
                                       "panel_contact": panel_contact}})
        for index in range(base.max_steps):
            action = env.spec.validate_action(controller.action())
            result = env.step(action)
            writer.append(action, result)
            if result.terminated or result.truncated:
                break
        zip_path = output / f"{group['id']}-seed-{seed}.zip"
        writer.save(zip_path, end_reason="native_success" if result.success else "horizon")
        record = Episode(zip_path)
        if record.summary()["success"] is not result.success:
            raise ValueError("Body transfer archive and native success disagree")
        row.update({"success": result.success, "steps": index + 1,
                    "archive": zip_path.name, "archive_sha256": file_hash(zip_path)})
        if isinstance(controller, ParallelJawDrawerTeacher):
            row.update({"base_realignments": controller.moves,
                        "net_base_motion_m": float(np.linalg.norm(controller.base.get_base_pose()[0] - base_pos)),
                        "drawer_fraction": next(iter(env.env.drawer.get_door_state(env.env).values()))})
            if progress:
                row.update({"reach_corrections": controller.corrections, "lowest_drawer_fraction": controller.best})
    except Exception as error:  # Preserve failed bindings alongside rollout outcomes.
        row["error"] = f"{type(error).__name__}: {error}"[:900]
    finally:
        if writer is not None:
            writer.close()
        env.close()
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--robot", default="Tiago", choices=("Tiago", "PandaOmron"))
    p.add_argument("--room", action="append", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--solver", default="stock", choices=("stock", "pgs"))
    p.add_argument("--drawer-stance", action="store_true")
    p.add_argument("--wheel-floor-support", action="store_true")
    p.add_argument("--open-handle-stance", action="store_true")
    p.add_argument("--progress-drawer-teacher", action="store_true")
    p.add_argument("--rolling-floor-contacts", action="store_true")
    p.add_argument("--calibrated-drive", action="store_true")
    p.add_argument("--measured-reach", action="store_true")
    p.add_argument("--panel-contact", action="store_true")
    p.add_argument("--task", default="TurnOnMicrowave", choices=("TurnOnMicrowave", "CloseDrawer", STATION_CLOSE_TASK))
    args = p.parse_args()
    if args.drawer_stance and (args.robot != "Tiago" or args.task == "TurnOnMicrowave"):
        p.error("The experimental drawer stance needs a Tiago drawer task")
    if args.wheel_floor_support and args.robot != "Tiago":
        p.error("The wheel support profile is calibrated for the Tiago base")
    if args.rolling_floor_contacts and args.robot != "Tiago":
        p.error("The experimental rolling contact model is Tiago-specific")
    if args.calibrated_drive and not (args.progress_drawer_teacher and args.rolling_floor_contacts):
        p.error("Drive calibration uses the Tiago rolling model with the progress controller")
    if args.measured_reach and not args.calibrated_drive:
        p.error("Measured reach is scoped to the calibrated Tiago drawer controller")
    if args.panel_contact and not args.measured_reach:
        p.error("Panel contact builds on the calibrated lateral-and-torso reach controller")
    if args.open_handle_stance and not args.drawer_stance:
        p.error("The open-handle placement is part of the drawer stance profile")
    if args.progress_drawer_teacher and args.task == "TurnOnMicrowave":
        p.error("The progress teacher controls a drawer, not an appliance")
    plan = json.loads(args.plan.read_text())
    cases = [g for g in plan["groups"] if g["room"] in args.room and g["config"]["task"] == args.task]
    if len(cases) != len(set(args.room)):
        raise ValueError("Choose one matching native task group per room")
    if args.task == STATION_CLOSE_TASK:
        register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []
    for group in cases:
        row = run(group, args.robot, plan["suite"]["seeds"][0], args.output, args.solver,
                  args.drawer_stance, args.wheel_floor_support, args.open_handle_stance,
                  args.progress_drawer_teacher, args.rolling_floor_contacts, args.calibrated_drive, args.measured_reach,
                  args.panel_contact)
        rows.append(row)
        print(json.dumps(row), flush=True)
    write_json(args.output / "summary.json", {"scope": "Cross-body privileged teacher development",
               "body": args.robot, "successes": sum(r["success"] is True for r in rows), "episodes": rows})


if __name__ == "__main__":
    main()
