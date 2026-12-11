#!/usr/bin/env python3
"""Retain full rover geometry/dynamics; author a visible wrist-camera mount."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from roboscenario.material_rover_scene import rover_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    parent = root / "runs/material-robots/rover-v1"
    _, recipe = rover_source(parent)
    args.output.mkdir(parents=True, exist_ok=False)
    for name in recipe["files_sha256"]:
        target = args.output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(parent / name, target)
    model = ET.parse(parent / "rover.xml").getroot()
    camera = model.find(".//camera[@name='robot0_eye_in_hand']")
    previous = dict(camera.attrib)
    position, target = np.array([0, 0.09, -0.015]), np.array([0, 0, 0.105])
    z = position - target
    z /= np.linalg.norm(z)
    x = np.cross([0, 1, 0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    camera.attrib.pop("quat")
    camera.set("pos", " ".join(format(v, ".17g") for v in position))
    camera.set("xyaxes", " ".join(format(v, ".17g") for v in np.r_[x, y]))
    # Structural proof: camera attributes are the only changed model element.
    restored = ET.fromstring(ET.tostring(model, encoding="unicode"))
    restored.find(".//camera[@name='robot0_eye_in_hand']").attrib = previous
    assert ET.tostring(restored) == ET.tostring(ET.parse(parent / "rover.xml").getroot())
    (args.output / "rover.xml").write_text(ET.tostring(model, encoding="unicode") + "\n")
    recipe["parent_source_manifest_sha256"] = hashlib.sha256((parent / "manifest.json").read_bytes()).hexdigest()
    recipe["camera_mount"] = dict(
        camera="robot0_eye_in_hand", parent_body="robot0_right_hand",
        source_attributes=previous, authored_position_m=position.tolist(),
        authored_target_m=target.tolist(),
        scope="Authored optical mount to see the native finger workspace; no measured hardware calibration",
        physical_geometry_and_dynamics_changed=False,
    )
    recipe["files_sha256"] = {
        name: hashlib.sha256((args.output / name).read_bytes()).hexdigest()
        for name in recipe["files_sha256"]
    }
    recipe["authoring_script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (args.output / "manifest.json").write_text(json.dumps(recipe, indent=2) + "\n")
    print(json.dumps(dict(files=len(recipe["files_sha256"]), physical_fields_changed=False, camera_mount=recipe["camera_mount"])), flush=True)


if __name__ == "__main__":
    main()
