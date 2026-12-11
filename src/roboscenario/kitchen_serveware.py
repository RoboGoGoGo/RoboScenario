"""Original rounded-rectangle serving trays with shallow physical cavities."""

from dataclasses import dataclass
from math import cos, pi, sin
from xml.etree.ElementTree import Element, SubElement, tostring

import numpy as np

from .kitchen_cookware import number_list


@dataclass(frozen=True)
class Tray:
    name: str
    length_m: float
    width_m: float
    height_m: float
    corner_m: float
    wall_m: float
    color: tuple[float, float, float, float]

    def __post_init__(self):
        if not self.name.replace("_", "").isalnum():
            raise ValueError("Use an unambiguous tray asset name")
        if not (0.22 <= self.length_m <= 0.50 and 0.16 <= self.width_m <= self.length_m
                and 0.028 <= self.height_m <= 0.060 and 0.003 <= self.wall_m <= 0.008
                and 2 * self.wall_m < self.corner_m < self.width_m * 0.29):
            raise ValueError("Tray dimensions must enclose a usable shallow cavity")
        if len(self.color) != 4 or not all(0 <= value <= 1 for value in self.color):
            raise ValueError("Invalid tray material color")


def serving_trays():
    """Twelve original profiles spanning small dishes through deep serving trays."""
    tones = ((0.61, 0.73, 0.70, 1), (0.89, 0.83, 0.69, 1), (0.39, 0.30, 0.26, 1),
             (0.29, 0.46, 0.56, 1), (0.68, 0.39, 0.29, 1), (0.48, 0.45, 0.63, 1))
    return tuple(Tray(
        f"serving_tray_{i + 1:02d}", 0.253 + 0.012 * i, 0.178 + 0.009 * ((i * 7) % 12),
        0.029 + 0.0023 * ((i * 5) % 12), 0.019 + 0.0021 * ((i * 11) % 12),
        0.0042 + 0.0003 * (i % 5), tones[i % len(tones)],
    ) for i in range(12))


def tray_ring(tray, *, inset=0.0, quality=6):
    hx, hy, r = tray.length_m / 2, tray.width_m / 2, tray.corner_m
    result = []
    for quadrant, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for j in range(quality + 1):
            angle = (quadrant + j / quality) * pi / 2
            result.append((sx * (hx - r) + (r - inset) * cos(angle),
                           sy * (hy - r) + (r - inset) * sin(angle)))
    return result


def tray_mesh(tray):
    """Closed manifold with a rounded lip and a visible, nonconvex interior."""
    t, h = tray.wall_m, tray.height_m
    profile = ((t * 0.5, 0), (0, t * 0.6), (0, h - t * 0.47),
               (t * 0.25, h), (t * 0.75, h), (t, h - t * 0.45),
               (t, t * 1.60), (t * 1.35, t))
    rings = [[(x, y, height) for x, y in tray_ring(tray, inset=inset)]
             for inset, height in profile]
    stride = len(rings[0])
    vertices = [v for ring in rings for v in ring]
    vertices.extend(((0., 0., 0.), (0., 0., t)))
    faces = []
    for i in range(len(rings) - 1):
        for j in range(stride):
            a, b = i * stride + j, i * stride + (j + 1) % stride
            faces.extend(((a, b, a + stride), (b, b + stride, a + stride)))
    inner = (len(rings) - 1) * stride
    for j in range(stride):
        k = (j + 1) % stride
        faces.extend(((len(vertices) - 2, k, j), (len(vertices) - 1, inner + j, inner + k)))
    lines = ["# Original RoboScenario serving tray in meters", f"o {tray.name}"]
    lines += ["v " + number_list(vertex) for vertex in vertices]
    lines += ["f " + " ".join(str(i + 1) for i in face) for face in faces]
    return ("\n".join(lines) + "\n").encode()


def append_tray(world, tray, *, position=(0., 0., 0.), native=False):
    t, h, r = tray.wall_m, tray.height_m, tray.corner_m
    hx, hy = tray.length_m / 2, tray.width_m / 2
    body = SubElement(world, "body", {"name": "object" if native else tray.name,
                                     "pos": number_list(position)})
    if not native:
        SubElement(body, "freejoint", {"name": "tray_free"})
    SubElement(body, "geom", {"name": "tray_visual", "type": "mesh", "mesh": "serving_tray",
                             "material": "tray_finish", "group": "1", "mass": "0",
                             "contype": "0", "conaffinity": "0"})
    contact = {"type": "box", "group": "0" if native else "3", "density": "1600",
               "condim": "6", "priority": "1", "friction": ".65 .008 .0002",
               "solref": ".006 1", "solimp": ".95 .995 .0007"}
    edges = np.linspace(-hy + t / 2, hy - t / 2, 15)
    for i, (low, high) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
        curve = max(0., max(abs(low), abs(high)) - (hy - r))
        halfwidth = hx - r + np.sqrt(max(0., (r - t / 2) ** 2 - curve ** 2))
        SubElement(body, "geom", {**contact, "name": f"tray_floor_{i}",
                                  "pos": number_list((0, (low + high) / 2, t / 2)),
                                  "size": number_list((halfwidth, (high - low) / 2 + 0.00002, t / 2))})
    ring = np.array(tray_ring(tray, inset=t / 2, quality=3))
    for i, a in enumerate(ring):
        b = ring[(i + 1) % len(ring)]
        v = b - a
        tangent = v / np.linalg.norm(v)
        SubElement(body, "geom", {**contact, "name": f"tray_rim_{i}",
                                  "pos": number_list((*((a + b) / 2), (t + h) / 2)),
                                  "xyaxes": number_list((*tangent, 0., -tangent[1], tangent[0], 0.)),
                                  "size": number_list((np.linalg.norm(v) / 2 + t * 0.36, t / 2, (h - t) / 2))})
    return body


def tray_model(tray, *, native=False, payload_offset=(0., 0.)):
    model = Element("mujoco", {"model": tray.name})
    SubElement(model, "option", {"timestep": ".002", "integrator": "implicitfast"})
    assets = SubElement(model, "asset")
    SubElement(assets, "mesh", {"name": "serving_tray", "file": "tray.obj"})
    SubElement(assets, "material", {"name": "tray_finish", "rgba": number_list(tray.color),
                                   "specular": ".31", "shininess": ".52"})
    world = SubElement(model, "worldbody")
    if native:
        parent = SubElement(world, "body")
        body = append_tray(parent, tray, native=True)
        hx, hy, h = tray.length_m / 2, tray.width_m / 2, tray.height_m
        SubElement(body, "geom", {"name": "reg_bbox", "type": "box", "group": "0", "mass": "0",
                                  "contype": "0", "conaffinity": "0", "rgba": "0 0 0 0",
                                  "pos": number_list((0, 0, h / 2)), "size": number_list((hx, hy, h / 2))})
        for name, point in (("bottom_site", (0, 0, 0)), ("top_site", (0, 0, h)),
                            ("horizontal_radius_site", (hx, hy, 0))):
            SubElement(parent, "site", {"name": name, "pos": number_list(point), "size": ".001",
                                        "rgba": "0 0 0 0"})
    else:
        SubElement(world, "geom", {"name": "bench", "type": "plane", "size": ".6 .6 .02",
                                  "rgba": ".24 .26 .27 1"})
        append_tray(world, tray, position=(0., 0., .021))
        payload = SubElement(world, "body", {"name": "payload",
                             "pos": number_list((*payload_offset, tray.height_m + .11))})
        SubElement(payload, "freejoint", {"name": "payload_free"})
        SubElement(payload, "geom", {"type": "sphere", "size": ".007", "mass": ".004",
                                     "rgba": ".89 .45 .17 1"})
    return tostring(model, encoding="unicode"), {"tray.obj": tray_mesh(tray)}
