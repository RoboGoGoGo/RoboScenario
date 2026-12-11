"""Onboard camera mount for the unrecorded household robot viewer."""

import math
from xml.etree import ElementTree as ET

FRONT_CAMERA = "rover_front"
FRONT_CAMERA_BODY = "rover_front_mount"


def install_front_camera(xml):
    """Mount a forward camera on the planar base, independent of the arm.

    The mount is visual geometry with zero mass and no contact response. It
    adds a native body-fixed camera without changing the base's dynamics.
    """
    root = ET.fromstring(xml)
    base = root.find(".//body[@name='mobilebase0_base']")
    if base is None:
        raise ValueError("The rover front camera requires the Omron mobile base.")
    if root.find(f".//camera[@name='{FRONT_CAMERA}']") is not None:
        raise ValueError("The rover front camera is already installed.")
    mount = ET.SubElement(base, "body", name=FRONT_CAMERA_BODY, pos="0.08 -0.19 0")
    common = dict(contype="0", conaffinity="0", group="1", mass="0")
    ET.SubElement(
        mount,
        "geom",
        name="rover_camera_mast",
        type="cylinder",
        pos="0 0 0.66",
        size="0.012 0.28",
        rgba="0.25 0.29 0.30 1",
        **common,
    )
    ET.SubElement(
        mount,
        "geom",
        name="rover_camera_housing",
        type="box",
        pos="0 0 0.96",
        size="0.035 0.055 0.025",
        rgba="0.12 0.16 0.18 1",
        **common,
    )
    ET.SubElement(
        mount,
        "geom",
        name="rover_camera_lens",
        type="cylinder",
        pos="0.037 0 0.96",
        size="0.016 0.004",
        quat="0.70710678 0 0.70710678 0",
        rgba="0.05 0.17 0.21 1",
        **common,
    )
    pitch = math.radians(28)
    ET.SubElement(
        mount,
        "camera",
        name=FRONT_CAMERA,
        mode="fixed",
        pos="0.045 0 0.96",
        xyaxes=f"0 -1 0 {math.sin(pitch)} 0 {math.cos(pitch)}",
        fovy="75",
    )
    return ET.tostring(root, encoding="unicode")
