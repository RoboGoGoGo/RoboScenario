"""Native robot tasks in the authored rooms; no object-assistance forces."""

import copy
import hashlib
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .domestic_model import ROOMS, build

TASK = "HouseholdPickPlace"
CAMERA_HZ = 4
PLACEMENT_MARGIN_M = 0.02


def fixture_camera(model, data, focus, outward, fixture, goal, gripper_site):
    """Frame the handle throughout its swing, checking actual room sight lines."""
    import mujoco

    mujoco.mj_forward(model, data)
    group = np.ones(6, dtype=np.uint8)
    hit = np.empty(1, dtype=np.int32)
    # Future arm poses come from control, not this view check. Inspect the
    # room throughout the swing without the ready arm hiding a future handle.
    view_model = copy.copy(model)
    for geom in range(view_model.ngeom):
        if (view_model.geom(geom).name or "").startswith(("robot0_", "gripper0_")):
            view_model.geom_group[geom] = 5
    room_group = group.copy()
    room_group[5] = 0
    joint = view_model.joint(fixture["joint"])
    handle = view_model.geom(fixture["handle"]).id
    start = float(data.qpos[joint.qposadr[0]])
    end = float(joint.range[1 if goal == "open" else 0])
    states = []
    for value in np.linspace(start, end, 5):
        state = mujoco.MjData(view_model)
        state.qpos[:] = data.qpos
        initialize_storage(view_model, state, fixture, value)
        states.append(state)

    def visibility_cost(scene_model, scene_data, point, mask):
        delta = point - eye
        length = np.linalg.norm(delta)
        distance = mujoco.mj_ray(scene_model, scene_data, eye, delta / length, mask, True, -1, hit)
        blocked = 0 <= distance < length - 0.075
        depth = -delta @ z
        framed = (
            depth > 0
            and max(abs(delta @ x), abs(delta @ y)) < 0.9 * np.tan(np.deg2rad(22.5)) * depth
        )
        return int(blocked) + int(not framed)

    best = None
    for height in (1.15, 0.85, 1.45):
        for angle in (0, -30, 30, -60, 60, -90, 90, 180):
            theta = np.deg2rad(angle)
            turn = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
            eye = focus + np.r_[1.65 * (turn @ outward[:2]), height]
            z = eye - focus
            z /= np.linalg.norm(z)
            x = np.cross([0.0, 0, 1.0], z)
            x /= np.linalg.norm(x)
            y = np.cross(z, x)
            cost = abs(angle) / 360 + abs(height - 1.15) / 3
            cost += sum(
                10 * visibility_cost(view_model, state, state.geom_xpos[handle], room_group)
                for state in states
            )
            cost += 3 * visibility_cost(model, data, data.geom_xpos[handle], group)
            cost += visibility_cost(model, data, data.site_xpos[gripper_site], group)
            if best is None or cost < best[0]:
                best = cost, eye, np.r_[x, y]
    return best[1:]


def initialize_storage(model, data, fixture, value):
    """Initialize storage and carried contents before simulation begins."""
    import mujoco

    joint = model.joint(fixture["joint"])
    data.qpos[joint.qposadr[0]] = value
    mujoco.mj_forward(model, data)
    if joint.type[0] == mujoco.mjtJoint.mjJNT_SLIDE:
        offset = data.xaxis[joint.id] * (value - joint.range[0])
        for name in fixture.get("contents", ()):
            q = int(model.joint(name + "_free").qposadr[0])
            data.qpos[q : q + 3] = model.qpos0[q : q + 3] + offset
        mujoco.mj_forward(model, data)


def revision():
    names = (
        "household_robot.py",
        "household_pick_controller.py",
        "household_stances.py",
        "household_ik.py",
        "household_move_controller.py",
        "household_fixture_controller.py",
        "domestic_model.py",
        "domestic_geometry.py",
        "domestic_assets.py",
        "laundry_assets.py",
        "textures/linen-weave.png",
    )
    return hashlib.sha256(
        json.dumps(
            {
                name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                for name in names
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def task_config(room="living-room", asset="robot-toy", goal="lift", *, cameras=(), lid_open=False):
    from robogogogo.workbench.contracts import TaskConfig

    return TaskConfig(
        backend="roboscenario",
        task=TASK,
        robots=("Panda",),
        instruction=f"{'Lift' if goal == 'lift' else 'Move' if goal == 'move' else goal.capitalize() if goal in ('open', 'close') else 'Pick up and place'} {asset.replace('-', ' ')} in the {room.replace('-', ' ')}.",
        control_hz=20,
        max_steps=500
        if goal == "lift"
        else 600
        if goal == "move"
        else 800
        if goal in ("open", "close")
        else 2000,
        cameras=tuple(cameras),
        camera_size=(384, 576),
        kwargs=dict(
            room=room,
            asset=asset,
            goal=goal,
            lid_open=lid_open,
            state_mode="object",
            reset_mode="reuse",
            reward_shaping=True,
            task_revision=revision(),
        ),
    )


def make_adapter(config):
    from dataclasses import replace

    from robogogogo.workbench.robosuite_backend import RobosuiteEnvironment

    if config.backend != "roboscenario" or config.task != TASK or config.robots != ("Panda",):
        raise ValueError("This household robot profile requires its declared Panda embodiment")
    if set(config.kwargs) - {
        "room",
        "asset",
        "goal",
        "lid_open",
        "state_mode",
        "reset_mode",
        "reward_shaping",
        "task_revision",
    }:
        raise ValueError("Unsupported household robot options")
    if config.kwargs.get("task_revision") != revision():
        raise ValueError(
            "The household robot implementation changed; use its recorded revision or regenerate the task configuration"
        )
    if config.kwargs.get("state_mode") != "object" or config.kwargs.get("reset_mode") != "reuse":
        raise ValueError("Use the household native object-state and reusable reset profile")

    class Adapter(RobosuiteEnvironment):
        def _make_native(self, seed):
            from robosuite.controllers import load_composite_controller_config

            control = load_composite_controller_config(controller="BASIC", robot="Panda")
            control["body_parts"] = {"right": control["body_parts"]["right"]}
            control["body_parts"]["right"].update(input_ref_frame="world", input_type="delta")
            if config.kwargs["goal"] == "move":
                control["body_parts"]["right"]["goal_update_mode"] = "desired"
            if config.kwargs["goal"] in ("open", "close"):
                from robosuite.controllers import load_part_controller_config

                gripper = control["body_parts"]["right"]["gripper"]
                part = load_part_controller_config(default_controller="JOINT_POSITION")
                part.update(
                    input_type="delta", kp=300, output_max=0.12, output_min=-0.12, gripper=gripper
                )
                control["body_parts"]["right"] = part
            options = {
                k: v
                for k, v in config.kwargs.items()
                if k not in ("state_mode", "reset_mode", "task_revision")
            }
            return make_native(
                **options,
                robots=["Panda"],
                base_types="NullMount",
                controller_configs=control,
                seed=seed,
                horizon=config.max_steps,
                control_freq=config.control_hz,
                has_renderer=False,
                has_offscreen_renderer=bool(config.cameras),
                use_camera_obs=bool(config.cameras),
                use_object_obs=True,
                camera_names=list(config.cameras),
                camera_heights=config.camera_size[0],
                camera_widths=config.camera_size[1],
                hard_reset=False,
                ignore_done=False,
                renderer="mujoco",
                initialization_noise=None,
            )

        def _task_metadata(self):
            xml, _ = build(self.env.room_kind)
            return dict(
                asset_source="Original RoboScenario household geometry with a native robosuite Panda",
                room=self.env.room_kind,
                target=self.env.asset_name,
                goal=self.env.goal_kind,
                scene_sha256=hashlib.sha256(xml.encode()).hexdigest(),
                task_revision=revision(),
                compiled_model_sha256=hashlib.sha256(self.env.model.get_xml().encode()).hexdigest(),
                robot_stance_m=self.env.robot_stance.tolist(),
                stationary_robot=True,
                initial_robot_furniture_collision_check=True,
                initial_arm_joints_rad=self.env.robots[0].init_qpos.tolist(),
                controller_goal_mode="joint_position_delta"
                if self.env.goal_kind in ("open", "close")
                else "desired"
                if self.env.goal_kind == "move"
                else "achieved",
                controller_target_in_state=self.env.goal_kind == "move",
                camera_sampling_hz=CAMERA_HZ if config.cameras else 0,
                camera_sample_hold=bool(config.cameras),
                camera_max_sample_age_seconds=1 / CAMERA_HZ if config.cameras else 0,
                fixture_grip_plan=self.env.fixture_plan,
                fixture_initialization="preset open" if self.env.goal_kind == "close" else "closed",
                lid_initialization="preset open" if config.kwargs.get("lid_open") else "closed",
                manual_object_assistance=False,
                success=(
                    "4 handle-contact ticks, over 65% joint travel, at least 85% open or at most 5% open when closing; released, hand 8 cm clear of the handle, and settled for 20 ticks"
                    if self.env.goal_kind in ("open", "close")
                    else "4 robot contact ticks, 15 cm forward with under 8 cm lateral error, upright and externally supported, released below 0.05 m/s for 20 ticks"
                    if self.env.goal_kind == "move"
                    else "4 contact ticks, 8 sustained grasped lift ticks over 4 cm with the whole object clear and no external support; placement additionally requires released floor support for 20 ticks"
                ),
            )

        def step(self, action):
            import mujoco

            data = self.env.sim.data._data
            before_time = float(data.time)
            bad_warnings = [
                mujoco.mjtWarning.mjWARN_BADQPOS,
                mujoco.mjtWarning.mjWARN_BADQVEL,
                mujoco.mjtWarning.mjWARN_BADQACC,
                mujoco.mjtWarning.mjWARN_BADCTRL,
                mujoco.mjtWarning.mjWARN_CONTACTFULL,
                mujoco.mjtWarning.mjWARN_CNSTRFULL,
            ]
            before_warnings = [int(data.warning[w].number) for w in bad_warnings]
            result = super().step(action)
            sample = self.env.evidence()
            invalid = (
                any(
                    int(data.warning[w].number) > count
                    for w, count in zip(bad_warnings, before_warnings)
                )
                or float(data.time) - before_time
                < 1 / config.control_hz - 2 * self.env.sim.model._model.opt.timestep
            )
            if invalid:
                self.ended = True
                result = replace(
                    result, reward=0.0, success=False, terminated=False, truncated=True
                )
            if np.any(self.env.sim.data._data.xfrc_applied) or np.any(
                self.env.sim.data._data.qfrc_applied
            ):
                raise RuntimeError("Robot task forbids external object or joint assistance forces")
            return replace(
                result,
                diagnostics={
                    "household": {
                        **sample,
                        "grasp_ticks": self.env.grasp_ticks,
                        "lift_ticks": self.env.lift_ticks,
                        "place_ticks": self.env.place_ticks,
                        "ever_grasped": self.env.ever_grasped,
                        "ever_lifted": self.env.ever_lifted,
                        "peak_lift_m": self.env.peak_lift,
                        "fixture_ticks": self.env.fixture_ticks,
                        "handle_contact_ticks": self.env.handle_contact_ticks,
                        "ever_handle_contact": self.env.ever_handle_contact,
                        "manual_assistance": False,
                        "physics_valid": not invalid,
                        "native_time_s": float(data.time),
                        "camera_sample_times_s": dict(self.env.camera_sample_times),
                        "camera_sample_counts": dict(self.env.camera_sample_counts),
                        "camera_frame_age_s": {
                            name: float(data.time) - timestamp
                            for name, timestamp in self.env.camera_sample_times.items()
                        },
                    }
                },
            )

    return Adapter(config)


def make_native(
    *,
    room="living-room",
    asset="robot-toy",
    goal="lift",
    lid_open=False,
    reward_shaping=True,
    **kwargs,
):
    """Compose an existing robosuite robot with the actual household scene."""
    from robosuite.environments.manipulation.manipulation_env import ManipulationEnv
    from robosuite.models.arenas import EmptyArena
    from robosuite.models.tasks import ManipulationTask
    from robosuite.utils.observables import Observable, sensor

    if room not in ROOMS or goal not in ("lift", "move", "basket", "toy-chest", "open", "close"):
        raise ValueError("Choose a supported household room and native goal")
    props = {item["id"]: item for item in ROOMS[room]["props"]}
    xml, fixtures = build(room)
    fixture = (
        next((f for f in fixtures if f["id"] == asset and f.get("joint")), None)
        if goal in ("open", "close")
        else None
    )
    if goal in ("open", "close"):
        if fixture is None:
            raise ValueError("Choose an articulated household storage fixture")
        fixture = {
            **fixture,
            "contents": [p["id"] for p in props.values() if p.get("gate") == asset],
        }
        import mujoco

        authored = mujoco.MjModel.from_xml_string(xml)
        authored_data = mujoco.MjData(authored)
        joint = authored.joint(fixture["joint"])
        handle_name = fixture["handle"]
        handle_id = authored.geom(handle_name).id
        fixture_path = []
        for fraction in np.linspace(0.0, 0.92, 9):
            initialize_storage(
                authored,
                authored_data,
                fixture,
                joint.range[0] + fraction * np.diff(joint.range)[0],
            )
            fixture_path.append(authored_data.geom_xpos[handle_id].copy())
        fixture_path = np.asarray(fixture_path)
        handle_position = (fixture_path[0] + fixture_path[-1]) / 2
        parent = authored.body_parentid[authored.body(fixture["body"]).id]
        fixture_normal = authored_data.xmat[parent].reshape(3, 3) @ [
            0.0,
            -1.0,
            0,
        ]
        if abs(authored_data.xaxis[joint.id, 2]) < 0.5 and joint.type[0] != 2:
            fixture_normal = np.cross(authored_data.xaxis[joint.id], [0.0, 0, 1.0])
            fixture_normal = np.array([1.0, 0, 0]) if asset == "toy-chest" else fixture_normal
        # Keep the upper arm above a rising lid instead of installing the
        # robot at the average handle height and sweeping the lid into it.
        fixture_base_height = max(0.0, float(fixture_path[:, 2].max()) - 0.50)
        props[asset] = dict(id=asset, kind="fixture", station=fixture["view"], pos=handle_position)
    elif asset not in props or props[asset].get("gate"):
        raise ValueError("Choose a loose household asset outside closed storage")
    if goal == "toy-chest" and room != "living-room":
        raise ValueError("The toy chest belongs to the living room")
    if type(lid_open) is not bool:
        raise ValueError("Choose an explicit initial lid state")

    class HouseholdNative(ManipulationEnv):
        def __init__(self, **options):
            self.room_kind, self.asset_name, self.goal_kind = room, asset, goal
            self.use_object_obs = options.pop("use_object_obs", True)
            self.reward_shaping = reward_shaping
            self.objects = []
            self._reset_evidence()
            super().__init__(**options)

        def _reset_evidence(self):
            self.camera_sample_times = {}
            self.camera_sample_counts = {}
            self.grasp_ticks = self.lift_ticks = self.place_ticks = 0
            self.robot_contact_ticks = self.move_ticks = 0
            self.fixture_ticks = 0
            self.handle_contact_ticks = 0
            self.ever_handle_contact = False
            self.ever_robot_contact = False
            self.ever_grasped = self.ever_lifted = False
            self.peak_lift = 0.0

        def _load_model(self):
            super()._load_model()
            import mujoco

            if goal in ("lift", "move", "open", "close"):
                self.robots[0].init_qpos = np.array(
                    [0.0, -np.pi / 4, 0.0, -3 * np.pi / 4, 0.0, np.pi / 2, np.pi / 4]
                )
            authored_model = mujoco.MjModel.from_xml_string(xml)
            target = np.asarray(props[asset]["pos"])
            # This is a declared stationary stance, not navigation evidence.
            station = props[asset]["station"]
            outward = (
                np.array([1.0, 0, 0])
                if station == "desk"
                else np.array([-1.0, 0, 0])
                if station in ("dresser", "media")
                else np.array([0.0, -1.0, 0])
            )
            self.robot_stance = target + outward * 0.72
            self.robot_stance[2] = max(0.0, target[2] - 0.01)
            if goal in ("lift", "move", "open", "close"):
                from .household_stances import choose_stance

                stance_options = (
                    {"distances": (0.52, 0.62, 0.72, 0.82, 0.90), "push_asset": asset}
                    if goal == "move"
                    else {}
                )
                if goal == "lift" and props[asset]["kind"] == "clock":
                    # Approach perpendicular to the thin face being pinched.
                    angle = np.deg2rad(props[asset].get("yaw", 0))
                    angle -= np.pi / 4
                    stance_options["preferred_direction"] = [np.cos(angle), np.sin(angle), 0]
                if goal == "lift" and props[asset]["kind"] == "basket":
                    angle = np.deg2rad(props[asset].get("yaw", 0))
                    stance_options["preferred_direction"] = [-np.cos(angle), -np.sin(angle), 0]
                    stance_options["distances"] = (0.82, 0.90)
                if fixture:
                    angle = np.deg2rad(0 if asset == "toy-chest" else 35)
                    normal = np.r_[
                        np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
                        @ fixture_normal[:2],
                        0.0,
                    ]
                    stance_options.update(
                        base_height=fixture_base_height,
                        preferred_direction=normal,
                        distances=(0.62, 0.64, 0.72, 0.52, 0.82, 0.90),
                    )
                self.robot_stance, outward = choose_stance(
                    authored_model, target, station, **stance_options
                )
            if goal not in ("lift", "move", "open", "close"):
                receiver = np.asarray(
                    (-1.86, 0.50, 0)
                    if goal == "toy-chest"
                    else props["woven-basket" if room == "living-room" else "bedroom-basket"]["pos"]
                )
                self.robot_stance[:2] = (target[:2] + receiver[:2]) / 2 + outward[:2] * 0.48
                if np.linalg.norm(target[:2] - receiver[:2]) > 1.80:
                    raise ValueError(
                        "This source/receiver pair requires mobile manipulation; the fixed Panda trial does not qualify navigation"
                    )
            self.robots[0].robot_model.set_base_xpos(self.robot_stance)
            yaw = math.atan2(-outward[1], -outward[0])
            self.robots[0].robot_model.set_base_ori([0, 0, yaw])
            arena = EmptyArena()
            for child in list(arena.worldbody):
                arena.worldbody.remove(child)
            for child in list(arena.asset):
                arena.asset.remove(child)
            source = ET.fromstring(xml)
            for child in source.find("asset"):
                arena.asset.append(copy.deepcopy(child))
            for original in source.find("worldbody"):
                child = copy.deepcopy(original)
                for node in child.iter():
                    if (
                        node.tag == "body"
                        and (node.find("joint") is not None or node.find("freejoint") is not None)
                        and node.find("inertial") is None
                    ):
                        # robosuite infers inertia only from collision group 0.
                        # Keep the original wheel inertia when room geometry
                        # is placed in its visible group, instead of changing
                        # global inertia inference for the robot meshes.
                        body = authored_model.body(node.get("name")).id
                        ET.SubElement(
                            node,
                            "inertial",
                            mass=str(authored_model.body_mass[body]),
                            pos=" ".join(map(str, authored_model.body_ipos[body])),
                            quat=" ".join(map(str, authored_model.body_iquat[body])),
                            diaginertia=" ".join(map(str, authored_model.body_inertia[body])),
                        )
                    # robosuite compiles in radians; the room author uses degrees.
                    if node.get("euler"):
                        node.set(
                            "euler",
                            " ".join(
                                str(math.radians(float(v))) for v in node.get("euler").split()
                            ),
                        )
                    if (
                        node.tag == "joint"
                        and node.get("range")
                        and node.get("type", "hinge") == "hinge"
                    ):
                        node.set(
                            "range",
                            " ".join(
                                str(math.radians(float(v))) for v in node.get("range").split()
                            ),
                        )
                    if node.tag == "geom":
                        if node.get("group", "0") != "3":
                            node.set("group", "1")
                        node.attrib.setdefault("friction", ".85 .015 .002")
                        node.attrib.setdefault("solref", ".012 1")
                arena.worldbody.append(child)
            if self.robot_stance[2] > 0.02:
                ET.SubElement(
                    arena.worldbody,
                    "geom",
                    name="robot_station_pedestal",
                    type="box",
                    pos=" ".join(map(str, [*self.robot_stance[:2], self.robot_stance[2] / 2])),
                    size=f".12 .12 {self.robot_stance[2] / 2}",
                    rgba=".28 .30 .29 1",
                    group="1",
                )
            camera_target = (target + self.robot_stance) / 2
            camera_target[2] = target[2] + 0.30
            camera_eye = camera_target + [1.05, -1.4, 1.15]
            camera_z = camera_eye - camera_target
            camera_z /= np.linalg.norm(camera_z)
            camera_x = np.cross([0.0, 0, 1.0], camera_z)
            camera_x /= np.linalg.norm(camera_x)
            camera_y = np.cross(camera_z, camera_x)
            ET.SubElement(
                arena.worldbody,
                "camera",
                name="manipulation",
                fovy="45",
                pos=" ".join(map(str, camera_eye)),
                xyaxes=" ".join(map(str, np.r_[camera_x, camera_y])),
            )
            self.model = ManipulationTask(
                mujoco_arena=arena,
                mujoco_robots=[robot.robot_model for robot in self.robots],
                mujoco_objects=[],
            )
            # Check the entire initial robot, not just the pedestal footprint.
            # A shoulder overhang can otherwise begin inside a tall wardrobe.
            scratch_model = self.model.get_model()
            scratch = mujoco.MjData(scratch_model)
            robot = self.robots[0]
            base_id = scratch_model.body(robot.robot_model.root_body).id
            base_offset = scratch_model.body_pos[base_id] - self.robot_stance
            for name, value in zip(robot.robot_model.joints, robot.init_qpos):
                scratch.qpos[scratch_model.joint(name).qposadr[0]] = value
            for gripper in robot.gripper.values():
                for name, value in zip(gripper.joints, gripper.init_qpos):
                    scratch.qpos[scratch_model.joint(name).qposadr[0]] = value
            if fixture and goal == "close":
                joint = scratch_model.joint(fixture["joint"])
                initialize_storage(
                    scratch_model,
                    scratch,
                    fixture,
                    joint.range[0]
                    + (1.0 if asset == "toy-chest" else 0.92) * (joint.range[1] - joint.range[0]),
                )
            initial_qpos = scratch.qpos.copy()
            self.fixture_plan = None

            def initial_clear(position, direction):
                if fixture:
                    reaches = np.linalg.norm(fixture_path[:, :2] - position[:2], axis=1)
                    # Height and orientation determine the true reachable
                    # workspace. Let the checked joint path qualify folded
                    # poses instead of rejecting them by a radial heuristic.
                    if np.any(reaches > 0.95) or np.any(reaches < 0.10):
                        return False
                scratch_model.body_pos[base_id] = position + base_offset
                if self.robot_stance[2] > 0.02:
                    scratch_model.geom_pos[scratch_model.geom("robot_station_pedestal").id, :2] = (
                        position[:2]
                    )
                yaw = math.atan2(-direction[1], -direction[0])
                scratch_model.body_quat[base_id] = [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
                ready = [robot.init_qpos.copy()]
                if fixture:
                    ready.extend(
                        robot.init_qpos + np.array([0, 0, sign * 0.65, 0, sign * 0.45, 0, 0])
                        for sign in (1.0, -1.0)
                    )
                for joints in ready:
                    scratch.qpos[:] = initial_qpos
                    for name, value in zip(robot.robot_model.joints, joints):
                        scratch.qpos[scratch_model.joint(name).qposadr[0]] = value
                    mujoco.mj_forward(scratch_model, scratch)
                    clear = True
                    for contact in scratch.contact[: scratch.ncon]:
                        names = [
                            scratch_model.geom(g).name or "" for g in (contact.geom1, contact.geom2)
                        ]
                        is_robot = [n.startswith(("robot0_", "gripper0_")) for n in names]
                        if sum(is_robot) == 1 and contact.dist < -0.001:
                            other = names[1 if is_robot[0] else 0]
                            if other not in ("floor", "robot_station_pedestal"):
                                clear = False
                                break
                    if not clear:
                        continue
                    if not fixture:
                        return True
                    from .household_fixture_controller import plan_fixture_grip

                    plan = plan_fixture_grip(scratch_model, scratch, robot, fixture, goal)
                    if plan is not None:
                        robot.init_qpos = joints.copy()
                        self.fixture_plan = plan
                        return True
                return False

            if goal in ("lift", "move", "open", "close"):
                self.robot_stance, outward = choose_stance(
                    authored_model, target, station, accept=initial_clear, **stance_options
                )
            else:
                from .household_stances import choose_stance

                midpoint = (target + receiver) / 2
                midpoint[2] = target[2]

                def pair_clear(position, direction):
                    return max(
                        np.linalg.norm(target[:2] - position[:2]),
                        np.linalg.norm(receiver[:2] - position[:2]),
                    ) <= 0.90 and initial_clear(position, direction)

                self.robot_stance, outward = choose_stance(
                    authored_model,
                    midpoint,
                    station,
                    # Wider spans need a setup near the midpoint; a large
                    # perpendicular offset wastes the arm's remaining reach.
                    distances=(0.18, 0.28, 0.08, 0.38, 0.48, 0.58, 0.0)
                    if np.linalg.norm(target[:2] - receiver[:2]) > 1.0
                    else (0.48, 0.58, 0.38),
                    preferred_direction=outward,
                    accept=pair_clear,
                )
            robot.robot_model.set_base_xpos(self.robot_stance)
            robot.robot_model.set_base_ori([0, 0, math.atan2(-outward[1], -outward[0])])
            pedestal = arena.worldbody.find("geom[@name='robot_station_pedestal']")
            if pedestal is not None:
                pedestal.set(
                    "pos",
                    " ".join(map(str, [*self.robot_stance[:2], self.robot_stance[2] / 2])),
                )
            camera = arena.worldbody.find("camera[@name='manipulation']")
            if fixture:
                focus = (target + self.robot_stance) / 2
                focus[2] = target[2] + 0.30
                gripper_site = scratch_model.site(
                    robot.gripper["right"].important_sites["grip_site"]
                ).id
                eye, axes = fixture_camera(
                    scratch_model,
                    scratch,
                    focus,
                    outward,
                    fixture,
                    goal,
                    gripper_site,
                )
                camera.set("pos", " ".join(map(str, eye)))
                camera.set("xyaxes", " ".join(map(str, axes)))
            else:
                camera.set(
                    "pos", " ".join(map(str, (target + self.robot_stance) / 2 + [1.05, -1.4, 1.45]))
                )

        def _setup_references(self):
            super()._setup_references()
            self.target_body = self.sim.model.body_name2id(fixture["body"] if fixture else asset)
            native = self.sim.model._model
            bodies = {self.target_body}
            for body in range(1, native.nbody):
                if int(native.body_parentid[body]) in bodies:
                    bodies.add(body)
            self.target_geoms = {
                i
                for i in range(native.ngeom)
                if int(native.geom_bodyid[i]) in bodies
                and (native.geom_contype[i] or native.geom_conaffinity[i])
            }
            gripper = self.robots[0].gripper["right"]
            self.pads = [
                {native.geom(name).id for name in gripper.important_geoms[key]}
                for key in ("left_fingerpad", "right_fingerpad")
            ]
            self.goal_floor = (
                "toy_chest_floor"
                if goal == "toy-chest"
                else "woven-basket_floor"
                if room == "living-room"
                else "bedroom-basket_floor"
            )
            self.floor_id = native.geom(self.goal_floor).id
            if fixture:
                self.fixture_joint_name = fixture["joint"]
                self.fixture_joint = native.joint(fixture["joint"]).id
                self.fixture_range = float(np.diff(native.jnt_range[self.fixture_joint])[0])
                self.fixture_is_slide = native.jnt_type[self.fixture_joint] == 2
                self.fixture_goal = (
                    native.jnt_range[self.fixture_joint, 0]
                    + (0.92 if goal == "open" else 0.0) * self.fixture_range
                )
                self.handle_id = native.geom(handle_name).id

        def _reset_internal(self):
            super()._reset_internal()
            self._reset_evidence()
            native, data = self.sim.model._model, self.sim.data._data
            if fixture:
                joint = native.joint(fixture["joint"])
                initialize_storage(
                    native,
                    data,
                    fixture,
                    joint.range[0]
                    + ((1.0 if asset == "toy-chest" else 0.92) if goal == "close" else 0.0)
                    * self.fixture_range,
                )
                self.fixture_start = self.fixture_position()
            else:
                q = int(native.joint(asset + "_free").qposadr[0])
                data.qpos[q : q + 2] += self.rng.uniform(-0.012, 0.012, 2)
            if lid_open and room == "living-room":
                joint = native.joint("toy-chest_joint")
                data.qpos[int(joint.qposadr[0])] = joint.range[1] * 0.97
            self.sim.forward()
            self.start_position = data.xipos[self.target_body].copy()
            self.start_low = float(self.bounds()[0][2])
            self.start_up = data.xmat[self.target_body].reshape(3, 3)[:, 2].copy()
            self.move_direction = self.start_position - self.robot_stance
            self.move_direction[2] = 0
            self.move_direction /= np.linalg.norm(self.move_direction)
            self.move_goal = self.start_position + self.move_direction * 0.18
            if goal == "move":
                self.robots[0].part_controllers["right"].set_goal_update_mode("desired")

        def fixture_position(self):
            native = self.sim.model._model
            return float(self.sim.data._data.qpos[native.jnt_qposadr[self.fixture_joint]])

        def contacts(self):
            import mujoco

            native, data = self.sim.model._model, self.sim.data._data
            hits = [False, False]
            force = np.empty(6)
            for i, contact in enumerate(data.contact[: data.ncon]):
                a, b = contact.geom1, contact.geom2
                other = b if a in self.target_geoms else a if b in self.target_geoms else -1
                if other < 0:
                    continue
                if fixture and self.handle_id not in (a, b):
                    continue
                mujoco.mj_contactForce(native, data, i, force)
                if force[0] > 0.05:
                    for side, pads in enumerate(self.pads):
                        if other in pads:
                            hits[side] = True
            return hits

        def evidence(self):
            import mujoco

            native, data = self.sim.model._model, self.sim.data._data
            position = data.xipos[self.target_body].copy()
            speed = np.empty(6)
            mujoco.mj_objectVelocity(
                native, data, mujoco.mjtObj.mjOBJ_BODY, self.target_body, speed, 0
            )
            hits = self.contacts()
            half = native.geom_size[self.floor_id]
            # Score in the receiver's own frame: a loose basket can rotate or tip.
            # Use complete physical bounds, not just the object's centre.
            rotation = data.geom_xmat[self.floor_id].reshape(3, 3)
            low, high = self.bounds(frame=self.floor_id)
            inside = bool(
                np.all(low[:2] > -half[:2] + PLACEMENT_MARGIN_M)
                and np.all(high[:2] < half[:2] - PLACEMENT_MARGIN_M)
            )
            wall_top = (
                0.51
                if goal == "toy-chest"
                else 2
                * props["woven-basket" if room == "living-room" else "bedroom-basket"]["half"][2]
            )
            wall_top -= native.geom_pos[self.floor_id, 2]
            inside = inside and low[2] > half[2] - 0.006 and high[2] < wall_top + 0.015
            supported = False
            external_support = False
            robot_contact = False
            handle_contact = False
            force = np.empty(6)
            for i, contact in enumerate(data.contact[: data.ncon]):
                a, b = contact.geom1, contact.geom2
                other = b if a in self.target_geoms else a if b in self.target_geoms else -1
                if other >= 0 and native.geom(other).name.startswith(("robot0_", "gripper0_")):
                    mujoco.mj_contactForce(native, data, i, force)
                    robot_contact |= force[0] > 0.05
                    if fixture and self.handle_id in (a, b):
                        handle_contact |= force[0] > 0.05
                elif other >= 0 and other not in self.target_geoms:
                    mujoco.mj_contactForce(native, data, i, force)
                    sign_on_target = -1 if a in self.target_geoms else 1
                    external_support |= sign_on_target * contact.frame[2] * force[0] > 0.02
                if a in self.target_geoms and b == self.floor_id:
                    sign = -1
                elif b in self.target_geoms and a == self.floor_id:
                    sign = 1
                else:
                    continue
                mujoco.mj_contactForce(native, data, i, force)
                if sign * (contact.frame[:3] @ rotation[:, 2]) * force[0] > 0.02:
                    supported = True
            result = dict(
                position=position.tolist(),
                gripper_contacts=hits,
                grasped=all(hits),
                lift_m=float(position[2] - self.start_position[2]),
                clearance_m=float(self.bounds()[0][2] - self.start_low),
                external_support=bool(external_support),
                robot_contact=bool(robot_contact),
                move_progress_m=float((position - self.start_position) @ self.move_direction),
                move_side_error_m=float(
                    np.linalg.norm(
                        (position - self.start_position)[:2]
                        - self.move_direction[:2]
                        * ((position - self.start_position) @ self.move_direction)
                    )
                ),
                upright_cos=float(data.xmat[self.target_body].reshape(3, 3)[:, 2] @ self.start_up)
                if props[asset]["kind"] != "ball"
                else 1.0,
                inside=bool(inside),
                supported=supported,
                released=not bool(robot_contact),
                speed_m_s=float(np.linalg.norm(speed[3:])),
            )
            if fixture:
                position = self.fixture_position()
                result.update(
                    fixture_position=position,
                    fixture_fraction=float(
                        (position - native.jnt_range[self.fixture_joint, 0]) / self.fixture_range
                    ),
                    fixture_travel=abs(position - self.fixture_start),
                    fixture_unit="m" if self.fixture_is_slide else "rad",
                    fixture_velocity=float(data.qvel[native.jnt_dofadr[self.fixture_joint]]),
                    handle_contact=bool(handle_contact),
                    handle_distance_m=float(
                        np.linalg.norm(
                            data.geom_xpos[self.handle_id]
                            - data.site_xpos[self.robots[0].eef_site_id["right"]]
                        )
                    ),
                )
            return result

        def bounds(self, frame=None):
            native, data = self.sim.model._model, self.sim.data._data
            low, high = [], []
            import mujoco

            origin = np.zeros(3) if frame is None else data.geom_xpos[frame]
            basis = np.eye(3) if frame is None else data.geom_xmat[frame].reshape(3, 3).T
            for i in self.target_geoms:
                rot = basis @ data.geom_xmat[i].reshape(3, 3)
                size = native.geom_size[i]
                aabb = native.geom_aabb[i]
                center = basis @ (data.geom_xpos[i] - origin) + rot @ aabb[:3]
                half = abs(rot) @ aabb[3:]
                kind = native.geom_type[i]
                if kind == mujoco.mjtGeom.mjGEOM_SPHERE:
                    half = np.full(3, size[0])
                elif kind == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
                    half = np.sqrt(((rot * size) ** 2).sum(1))
                elif kind == mujoco.mjtGeom.mjGEOM_CAPSULE:
                    half = size[0] + size[1] * abs(rot[:, 2])
                elif kind == mujoco.mjtGeom.mjGEOM_CYLINDER:
                    half = size[0] * np.sqrt(np.maximum(0, 1 - rot[:, 2] ** 2)) + size[1] * abs(
                        rot[:, 2]
                    )
                low.append(center - half)
                high.append(center + half)
            return np.min(low, 0), np.max(high, 0)

        def _post_action(self, action):
            sample = self.evidence()
            self.robot_contact_ticks = (
                self.robot_contact_ticks + 1 if sample["robot_contact"] else 0
            )
            self.ever_robot_contact |= self.robot_contact_ticks >= 4
            self.move_ticks = (
                self.move_ticks + 1
                if (
                    self.ever_robot_contact
                    and sample["move_progress_m"] >= 0.15
                    and sample["move_side_error_m"] < 0.08
                    and abs(sample["position"][2] - self.start_position[2]) < 0.06
                    and sample["upright_cos"] > 0.906
                    and sample["external_support"]
                    and sample["released"]
                    and sample["speed_m_s"] < 0.05
                )
                else 0
            )
            self.grasp_ticks = self.grasp_ticks + 1 if sample["grasped"] else 0
            self.lift_ticks = (
                self.lift_ticks + 1
                if sample["grasped"]
                and sample["lift_m"] > 0.04
                and sample["clearance_m"] > 0.035
                and not sample["external_support"]
                else 0
            )
            self.ever_grasped |= self.grasp_ticks >= 4
            self.ever_lifted |= self.lift_ticks >= 8
            self.peak_lift = max(self.peak_lift, sample["lift_m"])
            self.place_ticks = (
                self.place_ticks + 1
                if self.ever_lifted
                and sample["inside"]
                and sample["supported"]
                and sample["released"]
                and sample["speed_m_s"] < 0.05
                else 0
            )
            if fixture:
                self.handle_contact_ticks = (
                    self.handle_contact_ticks + 1 if sample["handle_contact"] else 0
                )
                self.ever_handle_contact |= self.handle_contact_ticks >= 4
                self.fixture_ticks = (
                    self.fixture_ticks + 1
                    if (
                        self.ever_handle_contact
                        and (
                            sample["fixture_fraction"] >= 0.85
                            if goal == "open"
                            else sample["fixture_fraction"] <= 0.05
                        )
                        and sample["handle_distance_m"] >= 0.08
                        and sample["fixture_travel"] > 0.65 * self.fixture_range
                        and abs(sample["fixture_velocity"])
                        < (0.02 if self.fixture_is_slide else 0.10)
                        and sample["released"]
                    )
                    else 0
                )
            return super()._post_action(action)

        def _check_success(self):
            if fixture:
                return self.fixture_ticks >= 20
            if goal == "move":
                return self.move_ticks >= 20
            return self.ever_lifted if goal == "lift" else self.place_ticks >= 20

        def reward(self, action=None):
            if self._check_success():
                return 1.0
            if not self.reward_shaping:
                return 0.0
            sample = self.evidence()
            if fixture:
                point = self.sim.data._data.geom_xpos[self.handle_id]
                eef = self.sim.data.site_xpos[self.robots[0].eef_site_id["right"]]
                completion = 1 - min(
                    1.0, abs(sample["fixture_position"] - self.fixture_goal) / self.fixture_range
                )
                return float(
                    0.15 * (1 - np.tanh(6 * np.linalg.norm(point - eef)))
                    + 0.25 * sample["grasped"]
                    + 0.5 * completion
                )
            if goal == "move":
                return float(
                    0.15
                    * (
                        1
                        - np.tanh(
                            6
                            * np.linalg.norm(
                                self.sim.data.site_xpos[self.robots[0].eef_site_id["right"]]
                                - sample["position"]
                            )
                        )
                    )
                    + 0.15 * sample["robot_contact"]
                    + 0.5 * np.clip(sample["move_progress_m"] / 0.18, 0, 1)
                )
            point = np.asarray(sample["position"])
            eef = self.sim.data.site_xpos[self.robots[0].eef_site_id["right"]]
            reaching = 0.15 * (1 - np.tanh(6 * np.linalg.norm(eef - point)))
            grip = 0.25 * float(sample["grasped"])
            lifting = 0.35 * np.clip(sample["lift_m"] / 0.12, 0, 1) * float(sample["grasped"])
            carrying = 0.0
            if goal != "lift" and self.ever_lifted:
                dest = self.sim.data.geom_xpos[self.floor_id] + [0, 0, 0.2]
                carrying = 0.20 * (1 - np.tanh(3 * np.linalg.norm(point - dest)))
            return float(reaching + grip + lifting + carrying)

        def _setup_observables(self):
            observables = super()._setup_observables()
            for name, observable in observables.items():
                if not name.endswith("_image"):
                    continue

                def sampled_image(cache, read=observable._sensor, key=name):
                    pixels = read(cache)
                    self.camera_sample_times[key] = float(self.sim.data._data.time)
                    self.camera_sample_counts[key] = self.camera_sample_counts.get(key, 0) + 1
                    return pixels

                observable.set_sensor(sensor(modality=observable.modality)(sampled_image))
                observable.set_sampling_rate(CAMERA_HZ)
            if self.use_object_obs:

                @sensor(modality="object")
                def household_state(obs_cache):
                    data = self.sim.data._data
                    point = data.xipos[self.target_body]
                    eef = self.sim.data.site_xpos[self.robots[0].eef_site_id["right"]]
                    destination = (
                        self.move_goal if goal == "move" else data.geom_xpos[self.floor_id]
                    )
                    values = np.r_[
                        point,
                        data.xquat[self.target_body],
                        data.cvel[self.target_body],
                        point - eef,
                        destination - eef,
                        self.contacts(),
                    ]
                    if goal == "move":
                        arm = self.robots[0].part_controllers["right"]
                        position_goal = arm.goal_pos if arm.goal_pos is not None else eef
                        orientation_goal = (
                            arm.goal_ori
                            if arm.goal_ori is not None
                            else data.site_xmat[self.robots[0].eef_site_id["right"]].reshape(3, 3)
                        )
                        values = np.r_[values, position_goal, orientation_goal.reshape(-1)]
                    if fixture:
                        values = np.r_[
                            values,
                            self.fixture_position(),
                            data.qvel[self.sim.model._model.jnt_dofadr[self.fixture_joint]],
                            self.fixture_goal,
                        ]
                    return values

                observables["household_state"] = Observable(
                    name="household_state", sensor=household_state, sampling_rate=self.control_freq
                )
            return observables

    return HouseholdNative(**kwargs)
