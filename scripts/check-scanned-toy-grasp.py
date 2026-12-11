"""Experimental native Panda grasp of one original scanned toy; no episodes.

Use the stock robosuite runtime and prepared original toy candidates. Joint
references are retained only in RAM for an optional matched open-jaw control.
This is a rigid-object contact check, not cloth/wheel or learned-policy evidence.
"""

import argparse
import copy
import json
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
import robosuite
from robosuite.controllers import load_composite_controller_config, load_part_controller_config
from robosuite.environments.manipulation.lift import Lift
from robosuite.models.objects import MujocoXMLObject
from robosuite.models.tasks import ManipulationTask
from robosuite.utils.placement_samplers import UniformRandomSampler

from roboscenario.native_mesh_grasp import NativeMeshGrasp


def make_scene(folder, robot_name="Panda", gripper_name="PandaGripper"):
    manifest = json.loads((folder / "manifest.json").read_text())

    def source_toy():
        root = ET.Element("mujoco", model="scanned_toy")
        asset = ET.SubElement(root, "asset")
        world = ET.SubElement(root, "worldbody")
        frame = ET.SubElement(world, "body")
        body = ET.SubElement(frame, "body", name="object")
        for name, position in (
            ("bottom_site", [0, 0, 0]),
            ("top_site", [0, 0, manifest["bounds_m"][2]]),
            ("horizontal_radius_site", [max(manifest["bounds_m"][:2]) / 2, 0, 0]),
        ):
            ET.SubElement(
                frame,
                "site",
                name=name,
                pos=" ".join(map(str, position)),
                size=".005",
                rgba="0 0 0 0",
            )
        ET.SubElement(
            asset, "texture", name="source_scan", type="2d", file=str(folder / "texture.png")
        )
        ET.SubElement(asset, "material", name="source_scan", texture="source_scan", specular=".1")
        for name in ["model.obj", *manifest["collision_meshes"]]:
            ET.SubElement(asset, "mesh", name="source_" + name, file=str(folder / name))
        ET.SubElement(
            body,
            "geom",
            name="source_visual",
            type="mesh",
            mesh="source_model.obj",
            material="source_scan",
            contype="0",
            conaffinity="0",
            mass="0",
            group="1",
        )
        volumes = manifest["collision_volume_m3"]
        for i, (name, volume) in enumerate(zip(manifest["collision_meshes"], volumes)):
            ET.SubElement(
                body,
                "geom",
                name=f"source_contact_{i}",
                type="mesh",
                mesh="source_" + name,
                mass=str(0.22 * volume / sum(volumes)),
                friction=".7 .015 .002",
                rgba="0 0 0 0",
                group="0",
            )
        return ET.tostring(root, encoding="unicode")

    controller = load_composite_controller_config(controller="BASIC", robot=robot_name)
    arm = load_part_controller_config(default_controller="JOINT_POSITION")
    arm.update(input_type="absolute", input_max=7, input_min=-7, kp=300, gripper={"type": "GRIP"})
    controller["body_parts"] = {"right": arm}
    placement = UniformRandomSampler(
        name="fixed_native_contact_check",
        x_range=[0, 0],
        y_range=[0, 0],
        rotation=0,
        ensure_object_boundary_in_range=False,
        ensure_valid_placement=False,
        reference_pos=(0, 0, 0.8),
        z_offset=0.01,
    )
    with tempfile.TemporaryDirectory(prefix="roboscenario-scanned-toy-") as temporary:
        source = Path(temporary) / "source.xml"
        source.write_text(source_toy())

        class ScannedToyWorkcell(Lift):
            def _load_model(self):
                super()._load_model()
                arena, robots = self.model.mujoco_arena, self.model.mujoco_robots
                self.cube = MujocoXMLObject(
                    str(source), name="cube", duplicate_collision_geoms=False
                )
                self.placement_initializer.reset()
                self.placement_initializer.add_objects(self.cube)
                self.model = ManipulationTask(
                    mujoco_arena=arena, mujoco_robots=robots, mujoco_objects=self.cube
                )

        env = ScannedToyWorkcell(
            robots=robot_name,
            gripper_types=gripper_name,
            controller_configs=controller,
            placement_initializer=placement,
            initialization_noise=None,
            seed=37,
            has_renderer=False,
            has_offscreen_renderer=False,
            use_camera_obs=False,
            control_freq=20,
            horizon=10000,
            ignore_done=True,
            hard_reset=False,
        )
        env.reset()
    return env


ContactCheck = NativeMeshGrasp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--asset",
        type=Path,
        default=Path("runs/asset-candidates/scanned-room-toys-source-v2/BABY_CAR"),
    )
    parser.add_argument("--paired", action="store_true")
    parser.add_argument("--robot", choices=("Panda", "UR5e"), default="Panda")
    parser.add_argument(
        "--gripper", choices=("PandaGripper", "Robotiq140Gripper"), default="PandaGripper"
    )
    parser.add_argument("--proposal-skip", type=int, choices=range(25), default=0)
    args = parser.parse_args()
    print(
        json.dumps(
            dict(
                runtime={"mujoco": mujoco.__version__, "robosuite": robosuite.__version__},
                recording=False,
            )
        ),
        flush=True,
    )
    env = make_scene(args.asset.resolve(), args.robot, args.gripper)
    check = ContactCheck(env, proposal_skip=args.proposal_skip)
    mass = float(check.model.body_subtreemass[check.body])
    assert abs(mass - 0.22) < 1e-8
    print(
        json.dumps(dict(native_model_mass_kg=mass, mass_measured=False, recording=False)),
        flush=True,
    )
    initial = {key: getattr(check.data, key).copy() for key in ("qpos", "qvel", "ctrl")}
    try:
        check.wait(check.data.qpos[check.qids].copy(), -1, 40)
        if args.gripper == "Robotiq140Gripper":
            centers = [check.data.geom_xpos[next(iter(p))] for p in check.pads]
            direction = centers[1] - centers[0]
            direction /= np.linalg.norm(direction)
            radii = []
            for pads in check.pads:
                geom = next(iter(pads))
                assert check.model.geom_type[geom] == mujoco.mjtGeom.mjGEOM_BOX
                axes = check.data.geom_xmat[geom].reshape(3, 3)
                radii.append(float(abs(direction @ axes) @ check.model.geom_size[geom]))
            check.proposal_opening = float(np.linalg.norm(centers[1] - centers[0]) - sum(radii))
            print(json.dumps(dict(native_opening_m=check.proposal_opening, recording=False)), flush=True)
        baseline = check.evidence()["height_m"]
        candidate, orientation, goals = check.plan()
        print(json.dumps(dict(stage="planned", candidate=candidate, recording=False)), flush=True)
        for goal in goals:
            check.move(goal, -1, checked=True)
        check.wait(goals[-1], 1, 40)
        print(json.dumps(dict(stage="closed", **check.evidence(), recording=False)), flush=True)
        lift = check.lift(orientation, baseline)
        print(json.dumps(dict(stage="lifted", **check.evidence(), recording=False)), flush=True)
        for _ in range(20):
            check.step(lift, 1)
            evidence = check.evidence()
            assert all(evidence["pads"]) and not evidence["external_supports"]
            assert evidence["height_m"] - baseline > 0.15
        held = check.evidence()
        print(
            json.dumps(
                dict(stage="held", lift_m=held["height_m"] - baseline, **held, recording=False)
            ),
            flush=True,
        )
        check.wait(lift, -1, 80)
        released = check.evidence()
        assert not any(released["pads"]) and released["external_supports"]
        assert held["height_m"] - released["height_m"] > 0.15
        references = copy.deepcopy(check.references)
        print(json.dumps(dict(stage="released", **released, recording=False)), flush=True)
    finally:
        env.close()
    if args.paired:
        env = make_scene(args.asset.resolve(), args.robot, args.gripper)
        control = ContactCheck(env)
        try:
            for key, value in initial.items():
                np.testing.assert_array_equal(value, getattr(control.data, key))
            peak = -np.inf
            for joints, _ in references:
                control.step(joints, -1, remember=False)
                peak = max(peak, control.evidence()["height_m"] - baseline)
            assert peak < 0.06
            print(
                json.dumps(
                    dict(
                        open_jaw_control_passed=True,
                        exact_initial_state_match=True,
                        peak_lift_m=peak,
                        recording=False,
                    )
                ),
                flush=True,
            )
        finally:
            env.close()
    print(json.dumps(dict(passed=True, paired=args.paired, recording=False)), flush=True)


if __name__ == "__main__":
    main()
