"""Qualified local elastic probe profile, with full source visuals and slow native FEM."""

from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .soft_scan_scene import SoftScanScene
from .soft_toy_scene import SoftToyScene


def elastic_displacement(before, after):
    u, _, vt = np.linalg.svd((before - before.mean(0)).T @ (after - after.mean(0)))
    rotation = u @ vt
    if np.linalg.det(rotation) <= 0:
        raise ValueError("Rigid registration must preserve orientation.")
    rigid = (before - before.mean(0)) @ rotation + after.mean(0)
    return after - rigid


class LocalSoftToyScene(SoftToyScene):
    mode = "soft-toy-local"
    solver = "Local volumetric elasticity"
    press_target = 0.235

    def __init__(self):
        folder = (
            Path(__file__).resolve().parents[2] / "runs/asset-candidates/teddy-soft-regular-grid-v1"
        )
        SoftScanScene.__init__(self, folder=folder, dof="full", timestep=0.00025)
        self.camera_mode = "scene"
        self.reset_controls()

    def build(self, source):
        root = ET.fromstring(super().build(source))
        root.find("option").set("solver", "CG")
        body = root.find(".//body[@name='platen']")
        body.set("pos", ".04 -.02 1.12")
        body.find("geom").set("size", ".025 .025 .01")
        body.find("geom").set("mass", ".05")
        root.find("actuator/position").set("forcerange", "-2 2")
        return ET.tostring(root, encoding="unicode")

    def reset_controls(self):
        super().reset_controls()
        self.reference_positions = None

    def set_reference(self, metrics):
        super().set_reference(metrics)
        self.reference_positions = self.data.flexvert_xpos.copy()

    def frame(self):
        result = super().frame()
        result["scope"] = (
            "Slow local elastic deformation under a driven probe. Material properties are authored; "
            "fur, textile layers and robot grasping remain unqualified."
        )
        if self.reference_positions is not None:
            displacement = elastic_displacement(self.reference_positions, self.data.flexvert_xpos)
            near = (abs(self.nodes[:, 0] - 0.04) < 0.035) & (abs(self.nodes[:, 1] + 0.02) < 0.035)
            far = (self.nodes[:, 0] < -0.06) & (self.nodes[:, 1] > 0.03)
            result["metrics"].update(
                local_elastic_drop_m=-float(displacement[near, 2].mean()),
                far_elastic_drop_m=-float(displacement[far, 2].mean()),
                mean_shape_change_m=float(np.linalg.norm(displacement, axis=1).mean()),
                mean_absolute_position_change_m=float(
                    np.linalg.norm(
                        self.data.flexvert_xpos - self.reference_positions, axis=1
                    ).mean()
                ),
            )
        return result
