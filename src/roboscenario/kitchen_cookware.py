"""Generate original hollow cookware meshes with independent collision geometry."""

from dataclasses import dataclass
from math import cos, pi, sin
from xml.etree.ElementTree import Element, SubElement, tostring

import numpy as np


def number_list(values):
    return " ".join(f"{float(value):.9g}" for value in values)


@dataclass(frozen=True)
class VesselSpec:
    name: str
    foot_radius_m: float
    rim_radius_m: float
    height_m: float
    wall_m: float
    rgba: tuple[float, float, float, float]
    handle: bool = False

    def __post_init__(self):
        if not (self.name.replace("_", "").isalnum() and 0.022 < self.foot_radius_m <= self.rim_radius_m < 0.19):
            raise ValueError("Give the vessel a name and plausible lower and rim radii")
        if not 0.024 < self.height_m < 0.27 or not 0.002 <= self.wall_m < min(self.height_m, self.foot_radius_m) / 3:
            raise ValueError("The vessel wall must leave a physically open internal space")
        if len(self.rgba) != 4 or not all(0 <= component <= 1 for component in self.rgba):
            raise ValueError("Vessel material color must be bounded RGBA")
        if self.handle and self.height_m < 0.065:
            raise ValueError("A handled vessel needs room for the loop attachments")

    @property
    def capacity_ml(self):
        a, b = self.foot_radius_m - self.wall_m, self.rim_radius_m - self.wall_m
        return 1e6 * pi * (self.height_m - self.wall_m) * (a * a + a * b + b * b) / 3


PRESETS = (
    VesselSpec("sage_mug", 0.038, 0.044, 0.092, 0.005, (0.32, 0.57, 0.45, 1.0), True),
    VesselSpec("cream_mug", 0.033, 0.041, 0.079, 0.004, (0.88, 0.79, 0.63, 1.0), True),
    VesselSpec("blue_bowl", 0.051, 0.105, 0.069, 0.005, (0.16, 0.34, 0.61, 1.0)),
    VesselSpec("stone_bowl", 0.044, 0.088, 0.053, 0.004, (0.49, 0.45, 0.41, 1.0)),
    VesselSpec("amber_tumbler", 0.032, 0.038, 0.119, 0.0032, (0.78, 0.52, 0.25, 0.62)),
    VesselSpec("blue_tumbler", 0.033, 0.042, 0.105, 0.0035, (0.37, 0.66, 0.83, 0.66)),
)


def workshop_series(count=20):
    """Dimensioned variations with reproducible silhouettes and material assignments."""
    if type(count) is not int or not 1 <= count <= 30:
        raise ValueError("Choose 1 to 30 instances per vessel family")
    families = (
        ("mug", (0.032, 0.046), (0.004, 0.015), (0.075, 0.114), (0.0038, 0.0060), True),
        ("bowl", (0.042, 0.066), (0.025, 0.060), (0.040, 0.079), (0.0035, 0.0058), False),
        ("tumbler", (0.029, 0.043), (0.001, 0.012), (0.085, 0.138), (0.0030, 0.0053), False),
    )
    palette = (
        (0.22, 0.39, 0.47), (0.37, 0.55, 0.41), (0.77, 0.52, 0.35),
        (0.76, 0.72, 0.62), (0.51, 0.43, 0.61), (0.36, 0.31, 0.28),
    )
    for category, radius, flare, height, wall, handle in families:
        def at(interval, index):
            return round(interval[0] + (interval[1] - interval[0]) * (index + 0.5) / 31, 6)

        for i in range(count):
            foot = at(radius, (i * 7 + 1) % 31)
            yield VesselSpec(
                f"{category}_workshop_{i + 1:02d}",
                foot,
                round(foot + at(flare, (i * 11 + 9) % 31), 6),
                at(height, (i * 13 + 3) % 31),
                at(wall, (i * 17 + 5) % 31),
                (*palette[i % len(palette)], 0.68 if category == "tumbler" else 1.0),
                handle,
            )


WORKSHOP_VESSELS = {spec.name: spec for spec in (*PRESETS, *workshop_series())}
WORKSHOP_MUGS = {name: spec for name, spec in WORKSHOP_VESSELS.items() if spec.handle}


def vertex_profile(spec):
    base, rim, h, t = spec.foot_radius_m, spec.rim_radius_m, spec.height_m, spec.wall_m
    return ((base - t * 0.25, 0), (base, t * 0.5), (rim, h - 0.6 * t),
            (rim - 0.2 * t, h), (rim - 0.75 * t, h), (rim - t, h - 0.5 * t),
            (base - t, t * 1.65), (base - 1.35 * t, t))


def pottery_obj(spec, *, sections=72):
    """Generate a sealed wall mesh with a concave open vessel interior."""
    if not 24 <= sections <= 144:
        raise ValueError("Use 24 to 144 radial sections")
    profile = vertex_profile(spec)
    vertices = []
    for radius, z in profile:
        for j in range(sections):
            angle = j * 2 * pi / sections
            vertices.append((radius * cos(angle), radius * sin(angle), z))
    vertices.extend([(0.0, 0.0, profile[0][1]), (0.0, 0.0, profile[-1][1])])
    faces = []
    for ring in range(len(profile) - 1):
        for j in range(sections):
            k = (j + 1) % sections
            a, b = ring * sections + j, ring * sections + k
            c, d = a + sections, b + sections
            faces.extend([(a, b, c), (b, d, c)])
    inner_base = (len(profile) - 1) * sections
    for j in range(sections):
        next_j = (j + 1) % sections
        faces.extend([(len(vertices) - 2, next_j, j), (len(vertices) - 1, inner_base + j, inner_base + next_j)])
    lines = [f"# RoboScenario {spec.name} axisymmetric vessel, units meters", f"o {spec.name}"]
    lines += ["v " + number_list(v) for v in vertices]
    lines += ["f " + " ".join(str(i + 1) for i in face) for face in faces]
    return ("\n".join(lines) + "\n").encode()


def append_vessel(world, spec, *, position=(0.0, 0.0, 0.1), mesh="vessel_mesh", material="vessel_material",
                  collision_group=3):
    """Append an actual movable vessel with a base, sloped walls and optional loop handle."""
    body = SubElement(world, "body", {"name": spec.name, "pos": number_list(position)})
    SubElement(body, "freejoint", {"name": spec.name + "_free"})
    SubElement(body, "geom", {"name": f"{spec.name}_visual", "type": "mesh", "mesh": mesh, "material": material,
                             "group": "1", "mass": "0", "contype": "0", "conaffinity": "0"})
    r0, r1, h, t = spec.foot_radius_m, spec.rim_radius_m, spec.height_m, spec.wall_m
    friction = {"density": "2250", "friction": "0.62 0.006 0.00012", "group": str(collision_group)}
    # Short inscribed strips avoid the thin-cylinder/sphere collision degeneracy.
    floor_radius = r0 - t * 0.1
    edges = np.linspace(-0.996 * floor_radius, 0.996 * floor_radius, 14)
    # Broad shallow vessels need the rolling friction term for a small loose payload.
    bowl_contact = {"condim": "6"} if r1 > 0.07 and h < 0.09 else {}
    for j, (lower, upper) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
        halfwidth = (floor_radius ** 2 - max(abs(lower), abs(upper)) ** 2) ** 0.5
        SubElement(body, "geom", {**friction, "name": f"{spec.name}_collision_floor_{j}", "type": "box",
                                  "pos": number_list(((lower + upper) / 2, 0, t / 2)),
                                  "priority": "1", **bowl_contact,
                                  "solref": "0.006 1", "solimp": "0.95 0.995 0.0007",
                                  "size": number_list(((upper - lower) / 2 + 0.000025, halfwidth, t / 2))})
    for j in range(24):
        angle = j * 2 * pi / 24
        direction = np.array([cos(angle), sin(angle), 0.0])
        around = np.array([-sin(angle), cos(angle), 0.0])
        up = np.array([0.0, 0.0, 1.0])
        segment = direction * (r1 - r0) + up * (h - t)
        normal = np.cross(around, segment)
        normal /= np.linalg.norm(normal)
        center = direction * ((r0 + r1 - t) / 2) + up * ((h + t) / 2)
        halfspan = r1 * np.tan(pi / 24) * 1.008
        SubElement(body, "geom", {**friction, "name": f"{spec.name}_collision_wall_{j}", "type": "box",
                                  "pos": number_list(center), "xyaxes": number_list((*normal, *around)),
                                  "size": number_list((t / 2, halfspan, np.linalg.norm(segment) / 2))})
    if spec.handle:
        bend = [np.array([r1 - 0.005 + 0.037 * cos(theta), 0.0, h * 0.55 + h * 0.31 * sin(theta)])
                for theta in np.linspace(-pi / 2, pi / 2, 13)]
        for j, (before, after) in enumerate(zip(bend[:-1], bend[1:], strict=True)):
            limits = number_list((*before, *after))
            taper = {"type": "capsule", "size": "0.0066", "fromto": limits}
            SubElement(body, "geom", {**friction, **taper, "name": f"{spec.name}_handle_collision_{j}"})
            SubElement(body, "geom", {**taper, "name": f"{spec.name}_handle_visual_{j}", "material": material,
                                      "mass": "0", "group": "1", "contype": "0", "conaffinity": "0"})
        SubElement(body, "site", {"name": f"{spec.name}_handle_grasp_center", "pos": number_list(bend[6]), "size": ".002"})
    SubElement(body, "site", {"name": f"{spec.name}_interior_center", "pos": number_list((0, 0, h * 0.43)),
                              "size": ".002", "group": "3"})
    return body


def vessel_scene(spec, *, with_payload=True):
    top = Element("mujoco", {"model": spec.name})
    SubElement(top, "option", {"timestep": "0.002", "integrator": "implicitfast"})
    assets = SubElement(top, "asset")
    SubElement(assets, "mesh", {"name": "vessel_mesh", "file": "vessel.obj"})
    SubElement(assets, "material", {"name": "vessel_material", "rgba": number_list(spec.rgba),
                                   "specular": "0.35", "shininess": "0.48", "reflectance": "0.035"})
    world = SubElement(top, "worldbody")
    SubElement(world, "light", {"pos": "0.18 -0.53 0.57", "dir": "-0.18 0.53 -0.57"})
    SubElement(world, "geom", {"name": "bench", "type": "plane", "size": ".4 .4 .02", "rgba": ".18 .21 .25 1"})
    append_vessel(world, spec, position=(0, 0, 0.022))
    if with_payload:
        probe = SubElement(world, "body", {"name": "payload", "pos": number_list((0, 0, spec.height_m + 0.14))})
        SubElement(probe, "freejoint", {"name": "payload_free"})
        SubElement(probe, "geom", {"name": "payload_contact", "type": "sphere", "size": ".007",
                                   "mass": ".004", "rgba": ".89 .47 .19 1"})
    return tostring(top, encoding="unicode"), {"vessel.obj": pottery_obj(spec)}


def native_vessel_files(spec):
    """Export the object subtree, placement bbox and absolute-size contact proxies."""
    from xml.etree.ElementTree import fromstring

    xml, files = vessel_scene(spec, with_payload=False)
    root = fromstring(xml)
    world = root.find("worldbody")
    world.clear()
    parent = SubElement(world, "body")
    vessel = append_vessel(parent, spec, position=(0.0, 0.0, 0.0), collision_group=0)
    vessel.set("name", "object")
    vessel.remove(vessel.find("freejoint"))
    for geom in vessel.findall("geom"):
        if geom.get("type") == "capsule" and len(geom.get("size", "").split()) == 1:
            # RoboCasa's scaler needs a radius and half-length even when MJCF fromto sets the length.
            line = np.asarray([float(value) for value in geom.get("fromto").split()]).reshape(2, 3)
            geom.set("size", f"{geom.get('size')} {np.linalg.norm(line[1] - line[0]) / 2:.9g}")
    r = spec.rim_radius_m
    extension = 0.042 if spec.handle else 0.0
    center = (extension / 2, 0.0, spec.height_m / 2)
    half = (r + extension / 2, r, spec.height_m / 2)
    SubElement(vessel, "geom", {"name": "reg_bbox", "type": "box", "group": "0",
                              "contype": "0", "conaffinity": "0", "mass": "0", "rgba": "0 0 0 0",
                              "pos": number_list(center), "size": number_list(half)})
    for name, point in (("bottom_site", (center[0], 0, 0)), ("top_site", (center[0], 0, spec.height_m)),
                        ("horizontal_radius_site", (r + extension, r, 0.0))):
        SubElement(parent, "site", {"name": name, "pos": number_list(point), "size": "0.001", "rgba": "0 0 0 0"})
    return {"model.xml": tostring(root, encoding="utf-8"), **files}
