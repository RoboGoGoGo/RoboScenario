"""Native cloth handling in a furnished laundry with an authored controller.

The room is expressed in the folding workcell's frame. The original recorded
room and the checked standalone Panda controller remain unchanged.
"""

import copy
import math
from xml.etree import ElementTree as ET

import numpy as np

from .panda_cloth_scene import PandaClothScene
from .panda_cloth_task import ClothTaskFailure, PandaClothTask


class LaundryClothTask(PandaClothTask):
    release_target = (0.3, -1.2, 0.35)

    def emit(self, name):
        if name == "lowered":
            lowest = float(self.scene.data.flexvert_xpos[:, 2].min())
            if lowest > self.scene.floor_height + 0.004:
                raise ClothTaskFailure("The towel did not reach the laundry floor before release.")
        if name == "released":
            support = self.scene.floor_support()
            if not support["inside_floor"] or not support["above_floor"]:
                raise ClothTaskFailure("The towel overhung the room floor. Reset to try again.")
        super().emit(name)


class LaundryPandaClothScene(PandaClothScene):
    mode = "laundry-cloth"
    solver = "Panda · laundry cloth shell"
    floor_height = -0.09
    finger_force_limit = 2.0

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.task = LaundryClothTask(self)

    def initialize(self, xml):
        from .laundry_detail import model_xml

        root, room = ET.fromstring(xml), ET.fromstring(model_xml())
        world = root.find("worldbody")
        # Replace the test bench surroundings with the actual room. The
        # checked worktop replaces the folding slab at its physical height.
        for node in list(world):
            if node.tag == "light" or (node.tag == "geom" and node.get("name") != "worktop"):
                world.remove(node)
        room_world = room.find("worldbody")
        room_world.remove(room_world.find("body[@name='towel_cream']"))
        slab = room_world.find("geom[@name='folding_worktop']")
        slab_material = slab.get("material")
        room_world.remove(slab)
        names = {
            element.get("name"): "laundry_" + element.get("name")
            for element in room.find("asset")
            if element.get("name") and not element.get("name").startswith("detail_")
        }
        for element in room.iter():
            for key in ("mesh", "material", "texture", "hfield"):
                if element.get(key) in names:
                    element.set(key, names[element.get(key)])
            if element.tag in ("geom", "body", "joint", "camera", "light", "mesh"):
                for key in ("euler", "axisangle"):
                    if element.get(key):
                        values = list(map(float, element.get(key).split()))
                        if key == "axisangle":
                            values[-1] = math.radians(values[-1])
                        else:
                            values = list(map(math.radians, values))
                        element.set(key, " ".join(map(str, values)))
            if element.tag == "joint" and element.get("type", "hinge") == "hinge":
                for key in ("range", "ref", "springref"):
                    if element.get(key):
                        element.set(
                            key,
                            " ".join(str(math.radians(float(v))) for v in element.get(key).split()),
                        )
        for element in room_world.iter("geom"):
            element.set("class", "laundry_rigid")
        for asset in room.find("asset"):
            if asset.get("name") in names:
                asset.set("name", names[asset.get("name")])
            root.find("asset").append(copy.deepcopy(asset))
        worktop = world.find("geom[@name='worktop']")
        worktop.set("material", names.get(slab_material, slab_material))
        worktop.attrib.pop("rgba", None)
        defaults = root.find("default")
        if defaults is None:
            defaults = ET.SubElement(root, "default")
        rigid_defaults = ET.SubElement(defaults, "default", **{"class": "laundry_rigid"})
        rigid_defaults.extend(copy.deepcopy(list(room.find("default"))))
        frame = ET.SubElement(world, "frame", pos="-1.28 -1.25 -.09")
        frame.extend(copy.deepcopy(list(room_world)))
        # The workcell frame lies 9 cm above the room floor. Extend the
        # pedestal to that floor rather than leaving a floating robot mount.
        ET.SubElement(
            world,
            "geom",
            name="laundry_pedestal_extension",
            type="box",
            pos="-.1 -.9 -.045",
            size=".15 .15 .045",
            rgba=".25 .28 .29 1",
        )
        super().initialize(ET.tostring(root, encoding="unicode"))

    def update_camera(self):
        if self.camera_mode == "material":
            self.camera.lookat[:] = self.data.flexvert_xpos.mean(0)
            self.camera.distance, self.camera.azimuth, self.camera.elevation = 1.1, 125, -15
        else:
            self.camera.lookat[:] = [-1, -0.9, 1]
            self.camera.distance, self.camera.azimuth, self.camera.elevation = 4.2, 125, -12

    def metrics(self):
        result = super().metrics()
        result.update(
            room="laundry", floor_height_m=self.floor_height, floor_support=self.floor_support()
        )
        return result

    def floor_support(self):
        floor = self.model.geom("room_floor").id
        points = self.data.flexvert_xpos
        center, half = self.data.geom_xpos[floor], self.model.geom_size[floor]
        return dict(
            inside_floor=bool((abs(points[:, :2] - center[:2]) <= half[:2] - 0.001).all()),
            above_floor=bool(points[:, 2].min() >= self.floor_height - 0.004),
            lowest_clearance_m=float(points[:, 2].min() - self.floor_height),
        )

    def robot_step(self):
        previous = self.peak_edge_strain
        super().robot_step()
        if self.peak_edge_strain > max(previous, 0.01):
            points = self.data.flexvert_xpos
            strain = (
                np.linalg.norm(points[self.edges[:, 0]] - points[self.edges[:, 1]], axis=1)
                / self.lengths
                - 1
            )
            edge = self.edges[int(np.argmax(abs(strain)))]
            contact = self.contact_state()
            self.peak_strain_event.update(
                edge_endpoints_m=points[edge].tolist(),
                other_contact_surfaces=contact["other_contact_surfaces"],
                near_static_surfaces=contact["near_static_surfaces"],
                opposing_pad_contacts=contact["opposing_pad_contacts"],
            )


def make_laundry_panda_cloth_scene():
    from .panda_material_profile import READY_JOINTS

    return LaundryPandaClothScene(
        pad_profile="experimental", contact_mode="ipc", substep=0.001, initial_joints=READY_JOINTS
    )
