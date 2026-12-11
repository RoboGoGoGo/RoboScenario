"""Original countertop bread boxes with a working lid and a usable interior."""

from dataclasses import dataclass
from math import pi
from xml.etree.ElementTree import Element, SubElement, tostring

from .kitchen_cookware import number_list


@dataclass(frozen=True)
class Breadbox:
    name: str
    width_m: float
    depth_m: float
    height_m: float
    wall_m: float
    handle_width_m: float
    finish: tuple[float, float, float, float]

    def __post_init__(self):
        if (not self.name.replace("_", "").isalnum()
                or not 0.29 <= self.width_m <= 0.56 or not .19 <= self.depth_m <= .35
                or not .12 <= self.height_m <= .26 or not .006 <= self.wall_m <= .014
                or not .085 <= self.handle_width_m <= self.width_m * .65
                or len(self.finish) != 4 or not all(0 <= x <= 1 for x in self.finish)):
            raise ValueError("Breadbox needs plausible dimensions, handle span, and finish")


def breadboxes():
    tones = ((.63, .41, .23, 1.), (.24, .35, .40, 1.), (.77, .71, .60, 1.),
             (.47, .33, .33, 1.), (.44, .55, .42, 1.), (.60, .51, .35, 1.))
    return tuple(Breadbox(f"breadbox_{i+1:02d}", .30 + .019*i, .215 + .012*((i*5) % 10),
                          .127 + .010*((i*3) % 10), .0075 + .0005*(i % 6), .09 + .007*i,
                          tones[i % len(tones)]) for i in range(10))


def breadbox_model(design, *, bench=False, native=False):
    """Return XML for a non-actuated object, or a driven physical test fixture."""
    if bench and native:
        raise ValueError("The native object does not include a test actuator")
    w, d, h, t = design.width_m, design.depth_m, design.height_m, design.wall_m
    x, y = w / 2, d / 2
    model = Element("mujoco", {"model": design.name})
    SubElement(model, "compiler", {"angle": "radian"})
    SubElement(model, "option", {"timestep": ".002", "integrator": "implicitfast"})
    materials = SubElement(model, "asset")
    SubElement(materials, "material", {"name": "body_finish", "rgba": number_list(design.finish),
                                       "specular": ".21", "shininess": ".31"})
    SubElement(materials, "material", {"name": "pull_finish", "rgba": ".23 .24 .25 1",
                                       "specular": ".51", "shininess": ".61"})
    world = SubElement(model, "worldbody")
    root = SubElement(world, "body") if native else world
    obj = SubElement(root, "body", {"name": "object" if native else design.name})

    def panel(parent, name, center, half, material="body_finish", density=650):
        shape = {
            "name": name, "type": "box", "material": material,
            "pos": number_list(center), "size": number_list(half), "density": str(density),
            "friction": ".78 .008 .0003", "condim": "4", "solref": ".009 1",
        }
        SubElement(parent, "geom", {**shape, "group": "0"})
        if native:
            SubElement(parent, "geom", {**shape, "name": name+"_visual", "group": "1",
                                        "contype": "0", "conaffinity": "0", "mass": "0"})

    panel(obj, "bottom", (0, 0, t / 2), (x, y, t / 2))
    for name, side in (("left", -1), ("right", 1)):
        panel(obj, name, (side*(x-t/2), 0, (h+t)/2), (t/2, y, (h-t)/2))
    for name, side in (("front", -1), ("back", 1)):
        panel(obj, name, (0, side*(y-t/2), (h+t)/2), (x-t, t/2, (h-t)/2))

    # The bearing is outside and above the back lip, so the lid swings up
    # away from the cavity. Leave a real manufacturing gap above the rim.
    pitch = h + .0015 + t / 2
    lid = SubElement(obj, "body", {"name": "lid", "pos": number_list((0, y+.004, pitch))})
    SubElement(lid, "joint", {"name": "lid_hinge", "type": "hinge", "axis": "-1 0 0",
                              "limited": "true", "range": number_list((0., .55*pi)),
                              "armature": ".002", "damping": ".10", "frictionloss": ".025"})
    panel(lid, "lid_panel", (0, -y-.004, 0), (x+.002, y+.002, t/2), density=440)
    grip_y = -d + .040
    span = design.handle_width_m / 2
    panel(lid, "grip_bar", (0, grip_y, .033), (span+.006, .007, .006), "pull_finish", 1050)
    for name, side in (("left", -1), ("right", 1)):
        panel(lid, f"grip_post_{name}", (side*span, grip_y, .016), (.007, .007, .015), "pull_finish", 1050)
    for parent, name, point in ((lid, "grip_center", (0, grip_y, .033)),
                                (obj, "cavity_center", (0, 0, t + .020))):
        SubElement(parent, "site", {"name": name, "pos": number_list(point), "size": ".003",
                                    "rgba": "0 0 0 0"})

    if native:
        top = pitch + .039
        SubElement(obj, "geom", {"name": "reg_bbox", "type": "box", "group": "0", "mass": "0",
                                 "rgba": "0 0 0 0", "contype": "0", "conaffinity": "0",
                                 "pos": number_list((0, 0, top/2)), "size": number_list((x+.002, y+.002, top/2))})
        for name, point in (("bottom_site", (0, 0, 0)), ("top_site", (0, 0, top)),
                            ("horizontal_radius_site", (x+.002, y+.002, 0))):
            SubElement(root, "site", {"name": name, "pos": number_list(point), "size": ".001",
                                       "rgba": "0 0 0 0"})

    if bench:
        obj.set("pos", "0 0 .04")
        payload = SubElement(world, "body", {"name": "payload",
                                             "pos": number_list((.025, -.019, .04+h+.028))})
        SubElement(payload, "freejoint", {"name": "payload_free"})
        SubElement(payload, "geom", {"name": "payload_contact", "type": "sphere", "size": ".020",
                                     "mass": ".035", "rgba": ".75 .49 .20 1"})
        actuator = SubElement(model, "actuator")
        SubElement(actuator, "position", {"name": "test_drive", "joint": "lid_hinge", "kp": "18", "kv": "2",
                                          "forcelimited": "true", "forcerange": "-6 6"})
    return tostring(model, encoding="unicode")
