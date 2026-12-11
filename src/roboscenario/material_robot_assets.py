"""Read isolated native robot exports without importing a second sim profile."""

import hashlib
import json
import os
from pathlib import Path
from xml.etree import ElementTree as ET


def panda_source(folder=None, *, gripper="PandaGripper"):
    if gripper not in ("PandaGripper", "Robotiq140Gripper"):
        raise ValueError("Choose a prepared native Panda gripper profile.")
    folder = Path(
        folder
        or os.environ.get("ROBOSCENARIO_MATERIAL_ROBOT_ASSETS")
        or Path(__file__).resolve().parents[2]
        / "runs/material-robots"
        / ("panda" if gripper == "PandaGripper" else "panda-robotiq140")
    ).resolve()
    manifest = folder / "manifest.json"
    if not manifest.is_file():
        raise ValueError(
            "Prepare the robot with scripts/prepare-material-robot.py in the household "
            "robosuite 1.5.2 environment before opening the experimental material robot."
        )
    receipt = json.loads(manifest.read_text())
    if (
        receipt.get("format") != "roboscenario-native-robot-v1"
        or receipt.get("robot") != "Panda"
        or receipt.get("gripper") != gripper
        or receipt.get("source_version") != "1.5.2"
        or receipt.get("visual_decimation") is not False
    ):
        raise ValueError("Choose a full-detail robosuite 1.5.2 Panda export.")
    files = receipt.get("files_sha256", {})
    if not {"panda.xml", "LICENSE.robosuite"}.issubset(files):
        raise ValueError("The native robot export is missing its model or license.")
    for name, digest in files.items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder):
            raise ValueError("Robot assets must stay within their exported directory.")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Native robot asset checksum mismatch: " + name)
    root = ET.fromstring((folder / "panda.xml").read_text())
    for asset in root.findall("./asset/*[@file]"):
        name = asset.get("file")
        if name not in files:
            raise ValueError("The robot model references an unverified native asset.")
        asset.set("file", str(folder / name))
    return root
