#!/usr/bin/env python3
"""Export the full native household rover for isolated material workers.

Run in the existing robosuite profile. This exports a model, not robot episodes.
"""

import argparse
import copy
import hashlib
import json
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import robosuite

from roboscenario.household_cameras import install_front_camera
from roboscenario.household_mobile_env import make_native


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if robosuite.__version__ != "1.5.2":
        raise ValueError("Export from the retained robosuite 1.5.2 environment")
    args.output.mkdir(parents=True, exist_ok=False)
    env = make_native(
        asset="toy-car",
        seed=4101,
        has_renderer=False,
        has_offscreen_renderer=False,
        use_camera_obs=False,
        control_freq=20,
        horizon=1000,
        ignore_done=True,
        load_model_on_init=False,
    )
    env.set_xml_processor(install_front_camera)
    try:
        env.reset()
        native = env.sim.model._model
        canonical = args.output / "source-model.xml"
        mujoco.mj_saveLastXML(str(canonical), native)
        source = ET.parse(canonical).getroot()
        root = ET.Element("mujoco", model="Household UR5e Omron Panda-gripper")
        ET.SubElement(root, "compiler", angle="radian")
        robot = copy.deepcopy(source.find("./worldbody/body[@name='robot0_base']"))
        if robot is None:
            raise ValueError("The export is missing the complete mobile robot")
        world = ET.SubElement(root, "worldbody")
        world.append(robot)
        for name in ("actuator", "sensor", "equality", "contact", "tendon"):
            section = source.find(name)
            if section is not None:
                # The authored source room contributes no items to these
                # sections. Refuse any future room-specific addition.
                for node in section:
                    for key in (
                        "joint",
                        "joint1",
                        "joint2",
                        "body",
                        "body1",
                        "body2",
                        "site",
                        "site1",
                        "site2",
                        "tendon",
                    ):
                        if node.get(key) and not node.get(key).startswith(
                            ("robot0_", "gripper0_", "mobilebase0_", "rover_")
                        ):
                            raise ValueError(
                                "Nonrobot native reference in export: " + node.get(key)
                            )
                root.append(copy.deepcopy(section))
        needed = {
            node.get(key)
            for node in root.iter()
            for key in ("mesh", "material", "texture", "hfield")
            if node.get(key)
        }
        assets = {node.get("name"): node for node in source.find("asset")}
        pending = list(needed)
        while pending:
            node = assets[pending.pop()]
            for key in ("material", "texture"):
                name = node.get(key)
                if name and name not in needed:
                    needed.add(name)
                    pending.append(name)
        asset = ET.SubElement(root, "asset")
        files, originals = {}, {}
        for name, original in assets.items():
            if name not in needed:
                continue
            node = copy.deepcopy(original)
            if node.get("file"):
                # Use the compiled model's source path, never a canonical
                # meshdir-relative path resolved against the export folder.
                original_node = ET.fromstring(env.model.get_xml()).find(
                    "./asset/*[@name='" + name + "']"
                )
                path = Path(original_node.get("file")).resolve()
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                relative = Path("assets") / (digest + path.suffix.lower())
                (args.output / relative).parent.mkdir(exist_ok=True)
                shutil.copy2(path, args.output / relative)
                node.set("file", relative.as_posix())
                files[relative.as_posix()] = digest
                originals[relative.as_posix()] = str(path)
            asset.append(node)
        license_path = Path(robosuite.__file__).resolve().parents[1] / "LICENSE"
        shutil.copy2(license_path, args.output / "LICENSE.robosuite")
        (args.output / "rover.xml").write_text(ET.tostring(root, encoding="unicode") + "\n")
        for name in ("rover.xml", "LICENSE.robosuite", "source-model.xml"):
            files[name] = hashlib.sha256((args.output / name).read_bytes()).hexdigest()
        joints = {
            native.joint(i).name: float(env.sim.data._data.qpos[native.jnt_qposadr[i]])
            for i in range(native.njnt)
            if native.joint(i).name.startswith(("robot0_", "mobilebase0_", "gripper0_"))
        }
        receipt = dict(
            format="roboscenario-native-rover-v1",
            source_version=robosuite.__version__,
            source_mujoco_version=mujoco.__version__,
            robot="UR5e",
            base="OmronMobileBase",
            gripper="PandaGripper",
            visual_decimation=False,
            files_sha256=files,
            source_files=originals,
            initial_joint_positions=joints,
            cameras={"front": "rover_front", "wrist": "robot0_eye_in_hand"},
            dynamics_scope="Native planar slide/slide/yaw base; no wheel dynamics or tipping. No material grasp qualification.",
            generated_episodes=0,
            recording=False,
        )
        (args.output / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(
            json.dumps(dict(output=str(args.output), files=len(files), generated_episodes=0)),
            flush=True,
        )
    finally:
        env.close()


if __name__ == "__main__":
    main()
