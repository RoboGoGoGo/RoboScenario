"""Procedural physical workcells on robosuite's existing MuJoCo execution boundary."""

import xml.etree.ElementTree as ET
from dataclasses import replace

import numpy as np

from .assets import asset_provenance, make_object
from .world import ASSETS, COLORS, TARGETS, World


def numbers(values):
    return " ".join(str(float(v)) for v in values)


def geom(body, name, kind, size, position, color, *, mass=None):
    attrs = {
        "name": name,
        "type": kind,
        "size": numbers(size),
        "pos": numbers(position),
        "rgba": numbers(color),
        "group": "1",
        "friction": "1 0.005 0.0001",
    }
    if mass is not None:
        attrs["mass"] = str(mass)
    return ET.SubElement(body, "geom", attrs)


def tray(body, name, xy, color):
    b = ET.SubElement(body, "body", name=name, pos=numbers([*xy, 0.805]))
    geom(b, name + "_floor", "box", [0.073, 0.073, 0.005], [0, 0, 0], color)
    for i, (x, y, sx, sy) in enumerate(
        [
            (-0.073, 0, 0.004, 0.077),
            (0.073, 0, 0.004, 0.077),
            (0, -0.073, 0.073, 0.004),
            (0, 0.073, 0.073, 0.004),
        ]
    ):
        geom(b, name + str(i), "box", [sx, sy, 0.022], [x, y, 0.022], color)


def author_world(native, world, seed, dual):
    """Add physical bodies before compilation; never move objects during a rollout."""
    plan = world.sample(seed)
    root = native.model.worldbody
    # More useful overview than the close task camera, while retaining all original streams.
    eye = np.array([1.25, -1.5, 1.65])
    target = np.array([-0.12, 0, 0.7])
    z = (eye - target) / np.linalg.norm(eye - target)
    x = np.cross([0, 0, 1], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    ET.SubElement(
        root, "camera", name="overview", pos=numbers(eye), xyaxes=numbers([*x, *y]), fovy="48"
    )
    # Shared workcell fixtures have collision geometry and remain fixed in the world.
    room = ET.SubElement(root, "body", name="rs_room")
    wall_color = [0.19, 0.23, 0.29, 1] if world.room == "lab" else [0.37, 0.32, 0.25, 1]
    geom(room, "rs_backwall", "box", [1.5, 0.025, 0.9], [0, 1.05, 0.9], wall_color)
    for index, level in enumerate([0.12, 0.65, 1.2]):
        geom(
            room,
            f"rs_shelf_{index}",
            "box",
            [0.45, 0.15, 0.025],
            [0.2, 0.78, level],
            [0.32, 0.39, 0.46, 1],
        )
    for index, xpos in enumerate([-0.25, 0.65]):
        geom(
            room,
            f"rs_shelf_post_{index}",
            "box",
            [0.018, 0.15, 0.62],
            [xpos, 0.78, 0.62],
            [0.12, 0.17, 0.22, 1],
        )
    # A small rack of visible stock objects makes the world legible in the overview.
    for i in range(4):
        geom(
            room,
            f"rs_stock_{i}",
            "box",
            [0.045, 0.055, 0.06],
            [-0.12 + i * 0.15, 0.78, 0.735],
            list(COLORS.values())[i],
        )
    for asset in plan:
        name = "rs_" + asset["id"]
        kind = asset["kind"]
        size = ASSETS[kind]["size"]
        xy = asset["position"]
        color = COLORS[asset["color"]]
        if kind == "tray":
            tray(root, name, xy, color)
            continue
        if ASSETS[kind].get("provider") == "ycb":
            obj = make_object(kind, name)
            native.model.merge_assets(obj)
            body = obj.get_obj()
            body.set("pos", numbers([*xy, 0.8 + size[2] + 0.002]))
            root.append(body)
            asset["provenance"] = asset_provenance(kind)
        elif ASSETS[kind].get("native"):
            from robosuite.models import objects

            obj = getattr(objects, ASSETS[kind]["native"])(name=name)
            native.model.merge_assets(obj)
            body = obj.get_obj()
            body.set("pos", numbers([*xy, 0.8 - obj.bottom_offset[2] + 0.002]))
            root.append(body)
        else:
            body = ET.SubElement(root, "body", name=name, pos=numbers([*xy, 0.8 + size[2] + 0.002]))
        if ASSETS[kind]["dynamic"]:
            if not (ASSETS[kind].get("native") or ASSETS[kind].get("provider") == "ycb"):
                ET.SubElement(body, "freejoint", name=name + "_joint")
            mass = asset["mass"]
            sx, sy, sz = size
            inertia = (
                [2 * mass * sx * sx / 5] * 3
                if kind == "sphere"
                else [mass * (3 * sx * sx + 4 * sz * sz) / 12] * 2 + [mass * sx * sx / 2]
                if kind == "cylinder"
                else [
                    mass * (sy * sy + sz * sz) / 3,
                    mass * (sx * sx + sz * sz) / 3,
                    mass * (sx * sx + sy * sy) / 3,
                ]
            )
            ET.SubElement(
                body, "inertial", pos="0 0 0", mass=str(mass), diaginertia=numbers(inertia)
            )
        if ASSETS[kind].get("native") or ASSETS[kind].get("provider") == "ycb":
            continue
        shape = "box" if kind in ("block", "brick", "barrier") else kind
        dimensions = (
            size if shape == "box" else [size[0], size[2]] if shape == "cylinder" else [size[0]]
        )
        geom(
            body,
            name + "_geom",
            shape,
            dimensions,
            [0, 0, 0],
            color,
            mass=asset["mass"] if ASSETS[kind]["dynamic"] else None,
        )
    native.authored_assets = plan
    if not dual:
        tray(root, "rs_goal", native.goal, COLORS["blue"])
        # Use a clean target color, preserving the native collision shape and free joint.
        for node in root.iter("geom"):
            if native.target_asset == "block" and (node.get("name") or "").startswith("cube_"):
                node.attrib.pop("material", None)
                node.set("rgba", numbers(COLORS["red"]))


def native_task(dual, world, scene_seed, target_asset="block", **kwargs):
    from robosuite.environments.manipulation.lift import Lift
    from robosuite.environments.manipulation.two_arm_lift import TwoArmLift

    class AuthoredLift(Lift):
        def _load_model(self):
            super()._load_model()
            self.target_asset = target_asset
            if target_asset != "block":
                previous = self.cube
                self.cube = make_object(target_asset, "cube")
                self.model.worldbody.remove(
                    self.model.worldbody.find(f"./body[@name='{previous.root_body}']")
                )
                self.model.merge_assets(self.cube)
                self.model.worldbody.append(self.cube.get_obj())
                self.model.mujoco_objects = [self.cube]
                mass = ASSETS[target_asset]["default_mass"]
                sx, sy, sz = self.cube.size
                ET.SubElement(
                    self.cube.get_obj(),
                    "inertial",
                    pos="0 0 0",
                    mass=str(mass),
                    diaginertia=numbers(
                        [
                            mass * (sy * sy + sz * sz) / 3,
                            mass * (sx * sx + sz * sz) / 3,
                            mass * (sx * sx + sy * sy) / 3,
                        ]
                    ),
                )
                self.placement_initializer.reset()
                self.placement_initializer.add_objects(self.cube)
            self.goal = np.array([0.13, 0.12])
            self.placement_initializer.x_range = [-0.09, -0.03]
            self.placement_initializer.y_range = [-0.12, -0.05]
            author_world(self, world, scene_seed, False)

        def _check_success(self):
            pos = self.sim.data.body_xpos[self.cube_body_id]
            grip = self._check_grasp(self.robots[0].gripper["right"], self.cube.contact_geoms)
            resting = 0.81 + float(self.cube.size[2])
            height_ok = (
                0.815 < pos[2] < 0.855 if target_asset == "block" else abs(pos[2] - resting) < 0.013
            )
            return bool(np.max(np.abs(pos[:2] - self.goal)) < 0.04 and height_ok and not grip)

    class AuthoredDualLift(TwoArmLift):
        def _load_model(self):
            super()._load_model()
            author_world(self, world, scene_seed, True)

    return (AuthoredDualLift if dual else AuthoredLift)(**kwargs)


def make_adapter(config):
    """Public RoboGoGoGo environment entry point for saved scenario configurations."""
    if config.backend == "roboscenario" and config.task == "HouseholdMobileToyDelivery":
        from .household_mobile_task import make_adapter as make_mobile_household_adapter

        return make_mobile_household_adapter(config)
    if config.backend == "roboscenario" and config.task == "HouseholdPickPlace":
        from .household_robot import make_adapter as make_household_adapter

        return make_household_adapter(config)
    if config.backend == "roboscenario" and config.task == "WorkcellProgram":
        from .composition_backend import make_adapter as make_program_adapter

        return make_program_adapter(config)
    from robogogogo.workbench.contracts import EEF_STATE_NAMES, Observation, eef_state
    from robogogogo.workbench.robosuite_backend import RobosuiteEnvironment

    if (
        config.task not in ("WorkcellPickPlace", "DualPandaLift")
        or config.backend != "roboscenario"
    ):
        raise ValueError("Unsupported RoboScenario native task")
    dual = config.task == "DualPandaLift"
    if config.robots != (("Panda", "Panda") if dual else ("Panda",)):
        raise ValueError("This recipe requires its declared Panda embodiment")
    expected_state = "proprio" if dual else "eef"
    if (
        set(config.kwargs) - {"world", "state_mode", "target", "asset_lock"}
        or config.kwargs.get("state_mode", expected_state) != expected_state
    ):
        raise ValueError("Unsupported controller or state options for this recipe")
    target_asset = config.kwargs.get("target", "block")
    if target_asset not in TARGETS or (dual and target_asset != "block"):
        raise ValueError("Choose a supported target for this robot/task")
    world = World.from_dict(config.kwargs.get("world", {}))
    expected_locks = {
        key: ASSETS[key]["archive_sha256"]
        for key in sorted({obj["kind"] for obj in world.objects} | {target_asset})
        if key in ASSETS and ASSETS[key].get("provider") == "ycb"
    }
    if config.kwargs.get("asset_lock", expected_locks) != expected_locks:
        raise ValueError(
            "Saved asset pins differ from this installed provider; use its recorded provider revision"
        )

    class Adapter(RobosuiteEnvironment):
        def _make_native(self, seed):
            from robosuite.controllers import load_composite_controller_config

            controllers = []
            for _ in config.robots:
                c = load_composite_controller_config(controller="BASIC", robot="Panda")
                c["body_parts"] = {"right": c["body_parts"]["right"]}
                c["body_parts"]["right"].update(input_ref_frame="world", input_type="delta")
                controllers.append(c)
            self.dual_ready = False
            return native_task(
                dual,
                world,
                seed,
                target_asset=target_asset,
                robots=list(config.robots),
                seed=seed,
                controller_configs=controllers,
                horizon=config.max_steps,
                control_freq=config.control_hz,
                has_renderer=False,
                has_offscreen_renderer=bool(config.cameras),
                use_camera_obs=bool(config.cameras),
                use_object_obs=False,
                camera_names=list(config.cameras),
                camera_heights=config.camera_size[0],
                camera_widths=config.camera_size[1],
                ignore_done=False,
                renderer="mujoco",
                **({"env_configuration": "parallel"} if dual else {}),
            )

        def _observation(self, raw):
            self.raw = raw
            if dual and getattr(self, "dual_ready", False):
                from robosuite import macros

                values = []
                for index in range(2):
                    values.extend(
                        eef_state(
                            {
                                "robot0_" + k: raw[f"robot{index}_" + k]
                                for k in ("eef_pos", "eef_quat", "gripper_qpos")
                            }
                        )
                    )
                result = Observation(
                    np.array(values, dtype=np.float32),
                    {
                        name: np.asarray(raw[name + "_image"])[
                            :: (-1 if macros.IMAGE_CONVENTION == "opengl" else 1)
                        ].copy()
                        for name in config.cameras
                    },
                    self.steps / config.control_hz,
                )
                result.validate(self.spec)
                return result
            return super()._observation(raw)

        def step(self, action):
            return self.validator.observe(super().step(action), action)

        def reset(self, seed):
            result = super().reset(seed)
            if dual:
                self.spec = replace(
                    self.spec,
                    state_names=tuple(
                        f"arm{index}.{name}" for index in range(2) for name in EEF_STATE_NAMES
                    ),
                )
                self.dual_ready = True
                result = self._observation(self.raw)
            from .validators import WorkcellValidator

            self.validator = WorkcellValidator(self, dual)
            self.spec = replace(
                self.spec,
                task_metadata={
                    **self.spec.task_metadata,
                    "generator": "roboscenario",
                    "validator": self.validator.descriptor,
                    "privileged_state": False,
                    "execution_fidelity": "native physics and controller actions",
                    "state_representation": "dual_eef_pos_axisangle_grippers"
                    if dual
                    else "eef_pos_axisangle_gripper",
                    "world": world.to_dict(),
                    "authored_assets": self.env.authored_assets,
                    "target_asset": "native-pot" if dual else target_asset,
                    "external_assets": {
                        key: asset_provenance(key)
                        for key in sorted({obj["kind"] for obj in world.objects} | {target_asset})
                        if key in ASSETS and ASSETS[key].get("provider") == "ycb"
                    },
                    "robot_bindings": [
                        {
                            "index": index,
                            "robot": "Panda",
                            "arm": "right",
                            "action_slice": [7 * index, 7 * (index + 1)],
                        }
                        for index in range(len(config.robots))
                    ],
                },
            )
            return result

    return Adapter(config)
