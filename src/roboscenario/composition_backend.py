"""Native multi-object scenes and the independent program-outcome boundary."""

import xml.etree.ElementTree as ET
from dataclasses import replace

import numpy as np

from .assets import asset_provenance, make_object
from .composition import Program
from .workcell import author_world, geom, numbers, tray
from .world import ASSETS, COLORS, World


def make_adapter(config):
    from robogogogo.workbench.robosuite_backend import RobosuiteEnvironment

    if (
        config.backend != "roboscenario"
        or config.task != "WorkcellProgram"
        or config.robots != ("Panda",)
    ):
        raise ValueError("Program execution requires its declared single Panda binding")
    if (
        set(config.kwargs) - {"program", "world", "state_mode", "asset_lock", "task_outcomes"}
        or config.kwargs.get("state_mode") != "eef"
    ):
        raise ValueError("Unsupported program controller/state options")
    program = Program(config.kwargs["program"])
    if config.kwargs.get("task_outcomes"):
        from .composition_monitor import validate_task_outcomes

        validate_task_outcomes(config.kwargs["task_outcomes"], program.to_dict())
    world = World.from_dict(config.kwargs.get("world", {}))
    program.check_world(world)
    locks = {
        **program.asset_locks,
        **{
            obj["kind"]: ASSETS[obj["kind"]]["archive_sha256"]
            for obj in world.objects
            if ASSETS[obj["kind"]].get("provider") == "ycb"
        },
    }
    if config.kwargs.get("asset_lock", locks) != locks:
        raise ValueError("Saved asset pins differ from this program provider")

    class Adapter(RobosuiteEnvironment):
        def _make_native(self, seed):
            from robosuite.controllers import load_composite_controller_config
            from robosuite.environments.manipulation.lift import Lift
            from robosuite.models.objects import BoxObject, CylinderObject

            sampled = program.sample(seed)

            class NativeProgram(Lift):
                def _load_model(self):
                    super()._load_model()
                    previous = self.cube
                    self.model.worldbody.remove(
                        self.model.worldbody.find(f"./body[@name='{previous.root_body}']")
                    )
                    self.task_objects = {}
                    for row in sampled["objects"]:
                        kind, name = row["kind"], "task_" + row["id"]
                        size = ASSETS[kind]["size"]
                        if ASSETS[kind].get("provider") == "ycb":
                            obj = make_object(kind, name)
                        else:
                            obj = (CylinderObject if kind == "cylinder" else BoxObject)(
                                name=name,
                                size=[size[0], size[2]] if kind == "cylinder" else size,
                                rgba=COLORS[row["color"]],
                                friction=[row["friction"], 0.005, 0.0001],
                            )
                        self.model.merge_assets(obj)
                        body = obj.get_obj()
                        for node in body.findall("inertial"):
                            body.remove(node)
                        mass = row["mass"]
                        sx, sy, sz = size
                        ET.SubElement(
                            body,
                            "inertial",
                            pos="0 0 0",
                            mass=str(mass),
                            diaginertia=numbers(
                                [
                                    mass * (3 * sx * sx + 4 * sz * sz) / 12
                                    if kind == "cylinder"
                                    else mass * (sy * sy + sz * sz) / 3,
                                    mass * (3 * sx * sx + 4 * sz * sz) / 12
                                    if kind == "cylinder"
                                    else mass * (sx * sx + sz * sz) / 3,
                                    mass * sx * sx / 2
                                    if kind == "cylinder"
                                    else mass * (sx * sx + sy * sy) / 3,
                                ]
                            ),
                        )
                        for node in body.iter("geom"):
                            if node.get("contype") != "0":
                                node.set("friction", numbers([row["friction"], 0.005, 0.0001]))
                        self.model.worldbody.append(body)
                        self.task_objects[row["id"]] = obj
                    self.cube = next(iter(self.task_objects.values()))
                    self.model.mujoco_objects = list(self.task_objects.values())
                    # Reuse existing room/overview authoring, without a hidden fixed goal tray.
                    author_world(self, world, seed, True)
                    for row in sampled["goals"]:
                        color = COLORS[row["color"]]
                        if row["kind"] == "tray":
                            tray(self.model.worldbody, "goal_" + row["id"], row["position"], color)
                        else:
                            body = ET.SubElement(
                                self.model.worldbody,
                                "body",
                                name="goal_" + row["id"],
                                pos=numbers([*row["position"], 0.8005]),
                            )
                            marker = geom(
                                body,
                                "goal_" + row["id"] + "_marker",
                                "box",
                                [0.073, 0.073, 0.0002],
                                [0, 0, 0],
                                [*color[:3], 0.6],
                            )
                            marker.set("contype", "0")
                            marker.set("conaffinity", "0")
                    visuals = sampled["sampled_visuals"]
                    for light in self.model.worldbody.iter("light"):
                        if light.get("diffuse"):
                            light.set(
                                "diffuse",
                                numbers(
                                    np.clip(
                                        np.fromstring(light.get("diffuse"), sep=" ")
                                        * visuals["light_scale"],
                                        0,
                                        1,
                                    )
                                ),
                            )
                    for camera in self.model.worldbody.iter("camera"):
                        if camera.get("name") in config.cameras and camera.get("pos"):
                            camera.set(
                                "pos",
                                numbers(
                                    np.fromstring(camera.get("pos"), sep=" ")
                                    + visuals["camera_offset"]
                                ),
                            )

                def _reset_internal(self):
                    # Robot reset only, then declare the episode's initial object poses.
                    # No object placement or state writes occur during a rollout.
                    super(Lift, self)._reset_internal()
                    if not self.deterministic_reset:
                        for row in sampled["objects"]:
                            obj = self.task_objects[row["id"]]
                            height = ASSETS[row["kind"]]["size"][2]
                            self.sim.data.set_joint_qpos(
                                obj.joints[0],
                                np.array([*row["position"], 0.8 + height + 0.002, 1, 0, 0, 0]),
                            )

                def _check_success(self):
                    return False  # The external physical monitor evaluates the authored sequence.

                def reward(self, action=None):
                    return 0.0

            controller = load_composite_controller_config(controller="BASIC", robot="Panda")
            controller["body_parts"] = {"right": controller["body_parts"]["right"]}
            controller["body_parts"]["right"].update(input_ref_frame="world", input_type="delta")
            self.sampled = sampled
            return NativeProgram(
                robots=["Panda"],
                seed=seed,
                controller_configs=controller,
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
            )

        def _observation(self, raw):
            self.raw = raw
            return super()._observation(raw)

        def reset(self, seed):
            result = super().reset(seed)
            from .composition_monitor import ProgramMonitor

            self.monitor = ProgramMonitor(program, self)
            self.task_streak = 0
            self.spec = replace(
                self.spec,
                task_metadata={
                    **self.spec.task_metadata,
                    "generator": "roboscenario",
                    "privileged_state": False,
                    "execution_fidelity": "native physics and controller actions",
                    "state_representation": "eef_pos_axisangle_gripper",
                    **(
                        {
                            "task_validator": dict(
                                id="physical-task-outcomes-v1",
                                outcomes=config.kwargs["task_outcomes"],
                                consecutive_steps=5,
                            )
                        }
                        if config.kwargs.get("task_outcomes")
                        else {}
                    ),
                    "program": program.to_dict(),
                    "sampled_scene": self.sampled,
                    "validator": {
                        "id": "ordered-physical-program-v1",
                        "consecutive_steps": 5,
                        "minimum_pick_lift_m": 0.10,
                        "minimum_push_distance_m": 0.06,
                        "requires_contact": True,
                        "requires_surface_contact": True,
                        "requires_release_clearance_m": 0.075,
                    },
                    "world": world.to_dict(),
                    "authored_assets": self.env.authored_assets,
                    "external_assets": {key: asset_provenance(key) for key in locks},
                    "capabilities": ["reach", "pick", "place", "push"],
                },
            )
            return result

        def scene_state(self):
            native = self.env
            states = {}
            for row in self.sampled["objects"]:
                obj = native.task_objects[row["id"]]
                body_id = native.sim.model.body_name2id(obj.root_body)
                gripper = native.robots[0].gripper["right"]
                states[row["id"]] = dict(
                    position=native.sim.data.body_xpos[body_id].copy(),
                    speed=float(np.linalg.norm(native.sim.data.get_body_xvelp(obj.root_body))),
                    grasp=bool(native._check_grasp(gripper, obj.contact_geoms)),
                    contact=bool(native.check_contact(gripper, obj.contact_geoms)),
                    rotation=native.sim.data.body_xmat[body_id].reshape(3, 3).copy(),
                    supports={
                        goal["id"]: bool(
                            native.check_contact(
                                obj.contact_geoms,
                                ["goal_" + goal["id"] + "_floor"]
                                if goal["kind"] == "tray"
                                else ["table_collision"],
                            )
                        )
                        for goal in self.sampled["goals"]
                    },
                )
            return dict(eef=np.asarray(self.raw["robot0_eef_pos"]).copy(), objects=states)

        def step(self, action):
            result = super().step(action)
            from .composition_monitor import observe_task_outcomes

            scene = self.scene_state()
            result = self.monitor.observe(result, action, scene)
            return observe_task_outcomes(self, result, action, scene)

    return Adapter(config)
