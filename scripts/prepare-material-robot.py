"""Export the existing robosuite Panda into an isolated, attributed asset cache.

Run in the household robot environment. No physics environment is upgraded and
no robot episodes are created. The material runtime need not import robosuite.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import robosuite
from robosuite.models.grippers import gripper_factory
from robosuite.models.robots import Panda


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gripper", choices=("PandaGripper", "Robotiq140Gripper"), default="PandaGripper"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )
    args = parser.parse_args()
    if robosuite.__version__ != "1.5.2":
        raise ValueError("Export with the qualified robosuite==1.5.2 profile.")
    output = (
        args.output
        or Path(__file__).resolve().parents[1]
        / "runs/material-robots"
        / ("panda" if args.gripper == "PandaGripper" else "panda-robotiq140")
    ).resolve()
    existing = output / "manifest.json"
    if existing.exists() and json.loads(existing.read_text()).get("gripper") != args.gripper:
        raise ValueError("Preserve the existing robot export; choose a separate gripper cache.")
    output.mkdir(parents=True, exist_ok=True)
    robot = Panda(idn=0)
    gripper = gripper_factory(args.gripper, idn=0)
    robot.add_gripper(gripper)
    robot.set_base_xpos(np.array([0, 0, 0]))
    robot.set_base_ori(np.array([0, 0, np.pi / 2]))
    root = ET.fromstring(robot.get_xml())
    files, sources = {}, {}
    for asset in root.findall("./asset/*[@file]"):
        original = Path(asset.get("file")).resolve()
        digest = hashlib.sha256(original.read_bytes()).hexdigest()
        relative = Path("assets") / (digest[:16] + original.suffix)
        target = output / relative
        target.parent.mkdir(exist_ok=True)
        if not target.exists():
            shutil.copyfile(original, target)
        elif hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError("Existing asset cache has changed: " + str(target))
        asset.set("file", relative.as_posix())
        files[relative.as_posix()] = digest
        sources[relative.as_posix()] = str(original)
    license_path = Path(robosuite.__file__).resolve().parents[1] / "LICENSE"
    if not license_path.is_file():
        raise ValueError("The source distribution must include its robosuite LICENSE.")
    license_data = license_path.read_bytes()
    (output / "LICENSE.robosuite").write_bytes(license_data)
    files["LICENSE.robosuite"] = hashlib.sha256(license_data).hexdigest()
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    (output / "panda.xml").write_bytes(xml)
    files["panda.xml"] = hashlib.sha256(xml).hexdigest()
    manifest = dict(
        format="roboscenario-native-robot-v1",
        robot="Panda",
        gripper=args.gripper,
        source="https://github.com/ARISE-Initiative/robosuite/tree/v1.5.2/robosuite/models/assets",
        source_version=robosuite.__version__,
        visual_decimation=False,
        robot_manipulation_qualified=False,
        files_sha256=files,
        source_files=sources,
    )
    if args.gripper != "PandaGripper":
        manifest.update(
            gripper_joint_names=gripper.joints,
            gripper_init_qpos=gripper.init_qpos.tolist(),
            gripper_actuators=gripper.actuators,
            gripper_important_geoms=gripper.important_geoms,
        )
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(dict(output=str(output), files=len(files), recording=False)))


if __name__ == "__main__":
    main()
