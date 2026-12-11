"""Native mobile room model and measurements, shared by the environment adapter."""

import copy
import math
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
from robosuite.controllers import load_composite_controller_config, load_part_controller_config
from robosuite.environments.manipulation.manipulation_env import ManipulationEnv
from robosuite.models.arenas import EmptyArena
from robosuite.models.tasks import ManipulationTask
from robosuite.utils.observables import Observable, sensor
from robosuite.utils.robot_composition_utils import create_composite_robot

from .domestic_model import ROOMS, build

_robot_model = None


class Measurements:
    """Contact, full-geometry bounds and finite-floor integrity for one episode."""

    def __init__(self, env, asset):
        self.env = env
        self.model, self.data = model, data = env.sim.model._model, env.sim.data._data
        robot = env.robots[0]
        self.target = target = model.body(asset).id
        bodies = {target}
        for body in range(1, model.nbody):
            if model.body_parentid[body] in bodies:
                bodies.add(body)
        self.geoms = {
            g
            for g in range(model.ngeom)
            if model.geom_bodyid[g] in bodies
            and (model.geom_contype[g] or model.geom_conaffinity[g])
        }
        self.pads = [
            {model.geom(n).id for n in robot.gripper["right"].important_geoms[k]}
            for k in ("left_fingerpad", "right_fingerpad")
        ]
        self.receiver = model.geom("woven-basket_floor").id
        self.chassis = model.geom(robot.robot_model.base.correct_naming("pedestal_feet_col")).id
        self.floor = model.geom("floor").id
        self.base_site = model.site(robot.robot_model.base.correct_naming("center")).id
        self.start_base = data.site_xpos[self.base_site].copy()
        self.start_position = data.xipos[target].copy()
        self.start_low = self.bounds()[0][2]
        self.grasp_ticks = self.lift_ticks = self.place_ticks = 0
        self.ever_lifted = self.ever_transported = False
        self.valid = True

    @property
    def success(self):
        return self.valid and self.ever_transported and self.place_ticks >= 20

    def update(self):
        sample = self.evidence()
        self.valid &= (
            not sample["robot_room_penetration"]
            and not sample["robot_self_penetration"]
            and sample["base_inside_floor"]
        )
        grasped = all(sample["gripper_contacts"])
        self.grasp_ticks = self.grasp_ticks + 1 if grasped else 0
        lifted = (
            self.grasp_ticks >= 4
            and sample["position_m"][2] - self.start_position[2] > 0.04
            and sample["clearance_m"] - self.start_low > 0.035
            and not sample["external_support"]
        )
        self.lift_ticks = self.lift_ticks + 1 if lifted else 0
        self.ever_lifted |= self.lift_ticks >= 8
        self.ever_transported |= bool(
            self.ever_lifted
            and lifted
            and sample["base_displacement_m"] > 0.5
            and np.linalg.norm(np.asarray(sample["position_m"])[:2] - self.start_position[:2]) > 0.5
        )
        placed = (
            self.ever_transported
            and sample["inside"]
            and sample["receiver_floor_supported"]
            and sample["released"]
            and sample["speed_m_s"] < 0.05
        )
        self.place_ticks = self.place_ticks + 1 if placed else 0

    def bounds(self, frame=None):
        model, data, geoms = self.model, self.data, self.geoms
        lows, highs = [], []
        origin = np.zeros(3) if frame is None else data.geom_xpos[frame]
        basis = np.eye(3) if frame is None else data.geom_xmat[frame].reshape(3, 3).T
        for g in geoms:
            rot = basis @ data.geom_xmat[g].reshape(3, 3)
            size = model.geom_size[g]
            aabb = model.geom_aabb[g]
            center = basis @ (data.geom_xpos[g] - origin) + rot @ aabb[:3]
            half = abs(rot) @ aabb[3:]
            kind = model.geom_type[g]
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
            lows.append(center - half)
            highs.append(center + half)
        return np.min(lows, 0), np.max(highs, 0)

    def evidence(self):
        model, data = self.model, self.data
        target, geoms, pads = self.target, self.geoms, self.pads
        receiver, chassis, floor, base_site = (
            self.receiver,
            self.chassis,
            self.floor,
            self.base_site,
        )
        hits = [False, False]
        support = False
        floor_support = False
        robot_contact = False
        collision = []
        self_collision = []
        force = np.empty(6)
        for i, c in enumerate(data.contact[: data.ncon]):
            a, b = c.geom1, c.geom2
            other = b if a in geoms else a if b in geoms else -1
            mujoco.mj_contactForce(model, data, i, force)
            if other >= 0 and other not in geoms:
                for side, p in enumerate(pads):
                    hits[side] |= other in p and force[0] > 0.05
                robot_other = (model.geom(other).name or "").startswith(
                    ("robot0_", "gripper0_", "mobilebase0_")
                )
                robot_contact |= robot_other and force[0] > 0.05
                if not robot_other:
                    support |= (-1 if a in geoms else 1) * c.frame[2] * force[0] > 0.02
                if other == receiver:
                    floor_support |= (-1 if a in geoms else 1) * (
                        c.frame[:3] @ data.geom_xmat[receiver].reshape(3, 3)[:, 2]
                    ) * force[0] > 0.02
            robot_flags = [
                (model.geom(g).name or "").startswith(("robot0_", "gripper0_", "mobilebase0_"))
                for g in (a, b)
            ]
            if sum(robot_flags) == 2 and c.dist < -0.004:
                self_collision.append(
                    {
                        "geoms": [model.geom(g).name for g in (a, b)],
                        "penetration_m": -float(c.dist),
                    }
                )
            if sum(robot_flags) == 1 and a not in geoms and b not in geoms and c.dist < -0.003:
                collision.append(
                    {
                        "geoms": [model.geom(g).name for g in (a, b)],
                        "penetration_m": -float(c.dist),
                    }
                )
        lo, hi = self.bounds(receiver)
        half = model.geom_size[receiver]
        inside = bool(
            np.all(lo[:2] > -half[:2] + 0.02)
            and np.all(hi[:2] < half[:2] - 0.02)
            and lo[2] > half[2] - 0.006
            and hi[2]
            < 2
            * next(p for p in ROOMS["living-room"]["props"] if p["id"] == "woven-basket")["half"][2]
            - model.geom_pos[receiver, 2]
            + 0.015
        )
        velocity = np.empty(6)
        mujoco.mj_objectVelocity(model, data, mujoco.mjtObj.mjOBJ_BODY, target, velocity, 0)
        chassis_half = abs(data.geom_xmat[chassis].reshape(3, 3)) @ model.geom_size[chassis]
        chassis_center = data.geom_xpos[chassis] - data.geom_xpos[floor]
        base_on_floor = bool(
            np.all(chassis_center[:2] - chassis_half[:2] > -model.geom_size[floor, :2] + 0.005)
            and np.all(chassis_center[:2] + chassis_half[:2] < model.geom_size[floor, :2] - 0.005)
        )
        return {
            "inside": inside,
            "receiver_bounds_m": [lo.tolist(), hi.tolist()],
            "receiver_floor_supported": bool(floor_support),
            "released": not bool(robot_contact),
            "speed_m_s": float(np.linalg.norm(velocity[3:])),
            "base_inside_floor": base_on_floor,
            "robot_self_penetration": self_collision,
            "base_displacement_m": float(
                np.linalg.norm(data.site_xpos[base_site, :2] - self.start_base[:2])
            ),
            "time_s": float(data.time),
            "position_m": data.xipos[target].tolist(),
            "clearance_m": float(self.bounds()[0][2]),
            "gripper_contacts": [bool(h) for h in hits],
            "external_support": bool(support),
            "base_position_m": data.site_xpos[base_site].tolist(),
            "robot_room_penetration": collision,
        }


def make_native(*, asset, seed, reward_shaping=True, **options):
    if asset not in ("toy-car", "toy-train"):
        raise ValueError("Choose a supported mobile toy asset")
    xml, _ = build("living-room")
    authored = mujoco.MjModel.from_xml_string(xml)
    spec = next(p for p in ROOMS["living-room"]["props"] if p["id"] == asset)
    yaw = np.pi / 4
    stance = np.asarray(spec["pos"], dtype=float).copy()
    stance[:2] -= 0.46 * np.array([np.cos(yaw), np.sin(yaw)])
    stance[2] = 0.0

    class MobileRoom(ManipulationEnv):
        def __init__(self, **options):
            self.household_seed = seed
            self.camera_sample_times, self.camera_sample_counts = {}, {}
            super().__init__(**options)

        def _load_model(self):
            super()._load_model()
            self.robots[0].robot_model.set_base_xpos(stance)
            self.robots[0].robot_model.set_base_ori([0, 0, yaw])
            arena = EmptyArena()
            for parent in (arena.worldbody, arena.asset):
                for child in list(parent):
                    parent.remove(child)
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
                        body = authored.body(node.get("name")).id
                        ET.SubElement(
                            node,
                            "inertial",
                            mass=str(authored.body_mass[body]),
                            pos=" ".join(map(str, authored.body_ipos[body])),
                            quat=" ".join(map(str, authored.body_iquat[body])),
                            diaginertia=" ".join(map(str, authored.body_inertia[body])),
                        )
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
            self.model = ManipulationTask(
                mujoco_arena=arena, mujoco_robots=[self.robots[0].robot_model], mujoco_objects=[]
            )

        def _reset_internal(self):
            self.camera_sample_times, self.camera_sample_counts = {}, {}
            super()._reset_internal()
            if self.sim._render_context_offscreen is not None:
                # Panda's 10 m grip-site cylinder is a debugging aid, not
                # scene content or a policy observation. Keep native site
                # transforms for control while hiding their render overlays.
                self.sim._render_context_offscreen.vopt.sitegroup[:] = 0
            model, data = self.sim.model._model, self.sim.data._data
            q = int(model.joint(asset + "_free").qposadr[0])
            data.qpos[q : q + 2] += np.random.default_rng(self.household_seed).uniform(
                -0.012, 0.012, 2
            )
            self.sim.forward()
            self.household = Measurements(self, asset)

        def _post_action(self, action):
            self.household.update()
            # Counters change after the last physics substep. Refresh this
            # sensor alone so policy state matches the returned transition;
            # camera streams retain their declared 4 Hz sample-and-hold.
            self._observables["mobile_household_state"].update(0, self._obs_cache, force=True)
            return super()._post_action(action)

        def _check_success(self):
            return self.household.success

        def reward(self, action=None):
            if self._check_success():
                return 1.0
            if not reward_shaping:
                return 0.0
            state = self.household
            sample = state.evidence()
            return float(
                0.15 * all(sample["gripper_contacts"])
                + 0.35 * state.ever_lifted
                + 0.20
                * min(1.0, sample["base_displacement_m"] / 0.5)
                * (state.ever_lifted and all(sample["gripper_contacts"]))
                + 0.30
                * (sample["inside"] and sample["receiver_floor_supported"] and sample["released"])
            )

        def _setup_observables(self):
            observables = super()._setup_observables()
            for name, observable in observables.items():
                if name.endswith("_image"):

                    def sampled_image(cache, read=observable._sensor, key=name):
                        pixels = read(cache)
                        self.camera_sample_times[key] = float(self.sim.data._data.time)
                        self.camera_sample_counts[key] = self.camera_sample_counts.get(key, 0) + 1
                        return pixels

                    observable.set_sensor(sensor(modality=observable.modality)(sampled_image))
                    observable.set_sampling_rate(4)

            @sensor(modality="object")
            def mobile_household_state(cache):
                state = self.household
                data = self.sim.data._data
                point = data.xipos[state.target]
                site = data.site_xpos[self.robots[0].eef_site_id["right"]]
                sample = state.evidence()
                return np.r_[
                    point,
                    data.xquat[state.target],
                    data.cvel[state.target],
                    point - site,
                    data.geom_xpos[state.receiver] - site,
                    data.site_xpos[state.base_site],
                    state.start_base,
                    sample["gripper_contacts"],
                    state.grasp_ticks,
                    state.lift_ticks,
                    state.place_ticks,
                    state.ever_lifted,
                    state.ever_transported,
                    state.valid,
                ]

            observables["mobile_household_state"] = Observable(
                name="mobile_household_state",
                sensor=mobile_household_state,
                sampling_rate=self.control_freq,
            )
            return observables

    name = "HouseholdUR5eOmronCarryProbe"
    global _robot_model
    if _robot_model is None:
        _robot_model = create_composite_robot(
            name, robot="UR5e", base="OmronMobileBase", grippers="PandaGripper"
        )
    cls = _robot_model
    cls.init_torso_qpos = property(lambda self: np.zeros(1))
    config = load_composite_controller_config(controller="HYBRID_MOBILE_BASE", robot=name)
    arm = load_part_controller_config(default_controller="JOINT_POSITION")
    arm.update(
        input_type="delta", kp=300, output_max=0.12, output_min=-0.12, gripper={"type": "GRIP"}
    )
    # Its axis-aware transform handles the Omron XML's forward-X joint after
    # yaw changes. The stock controller uses the opposite rotation convention.
    # Use the existing native implementation without changing vendor code.
    config["body_parts"]["base"]["type"] = "JOINT_VELOCITY_LEGACY"
    config["body_parts"] = {
        "right": arm,
        "base": config["body_parts"]["base"],
        "torso": config["body_parts"]["torso"],
    }

    return MobileRoom(
        robots=name,
        controller_configs=config,
        initialization_noise=None,
        hard_reset=False,
        render_camera="play",
        seed=seed,
        **options,
    )
