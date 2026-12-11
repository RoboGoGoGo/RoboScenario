"""Detailed live laundry profile, separate from recorded task geometry."""

import hashlib
import json
import math
from xml.etree import ElementTree as ET

from .room_detail import ROOT, import_detail_assets

SOURCE_BASKET = ("supply_basket", "wicker_basket_01", 0.85, "1 0 0 0")
SOURCE_BOTTLES = (
    ("softener", "bleach_bottle", 1.0, "1 0 0 0"),
    ("stain_spray", "multi_cleaner_bottle", 1.0, "1 0 0 0"),
)
SOURCE_LABELS = {
    "softener": ("Bleach bottle", "bottle"),
    "stain_spray": ("Multi-purpose cleaner", "bottle"),
}


def numbers(values):
    return " ".join(map(str, values))


def rounded_outline(x, y, radius):
    points = []
    for cx, cy, angle in (
        (x - radius, y - radius, 0),
        (-x + radius, y - radius, math.pi / 2),
        (-x + radius, -y + radius, math.pi),
        (x - radius, -y + radius, 3 * math.pi / 2),
    ):
        for i in range(16):
            t = angle + math.pi * 0.5 * i / 15
            points.append((cx + radius * math.cos(t), cy + radius * math.sin(t)))
    return points


def basket(root):
    body_name, slug, scale, quat = SOURCE_BASKET
    folder = ROOT / slug
    data = (folder / "manifest.json").read_bytes()
    receipt = json.loads(data)
    prefix = "detail_" + body_name + "_" + hashlib.sha256(data).hexdigest()[:12]
    body = root.find(f".//body[@name='{body_name}']")
    if body is None or body.find("freejoint") is None:
        raise ValueError("The detailed basket requires the existing movable shelf basket.")
    for old in list(body):
        if old.tag in ("geom", "inertial"):
            body.remove(old)
    assets = root.find("asset")
    textures = {}
    for index, part in enumerate(receipt["parts"]):
        name = prefix + f"_visual_{index}"
        ET.SubElement(
            assets, "mesh", name=name, file=str(folder / part["mesh"]), scale=numbers([scale] * 3)
        )
        material = dict(name=name, rgba="1 1 1 1", specular=".1", shininess=".05")
        if part["texture"]:
            path = str(folder / part["texture"])
            if path not in textures:
                ET.SubElement(assets, "texture", name=name, type="2d", file=path)
                textures[path] = name
            material["texture"] = textures[path]
        ET.SubElement(assets, "material", **material)
        ET.SubElement(
            body,
            "geom",
            name=name,
            type="mesh",
            mesh=name,
            quat=quat,
            material=name,
            mass="0",
            contype="0",
            conaffinity="0",
            group="1",
        )
    x, y, height = (value * scale for value in receipt["bounds_m"])
    x, y = x / 2, y / 2
    thickness = 0.004
    # A thin, tapered shell keeps the opening clear. Whole-object convex hulls
    # would bridge this shallow basket and create an invisible lid.
    top = rounded_outline(x - 0.003, y - 0.003, 0.022)
    bottom = rounded_outline((x - 0.003) * 0.86, (y - 0.003) * 0.86, 0.018)
    inner_top = rounded_outline(x - 0.003 - thickness, y - 0.003 - thickness, 0.018)
    inner_bottom = rounded_outline(
        (x - 0.003) * 0.86 - thickness, (y - 0.003) * 0.86 - thickness, 0.014
    )
    ET.SubElement(
        body,
        "geom",
        name="supply_basket_floor",
        type="box",
        pos="0 0 .005",
        size=numbers([(x - 0.003) * 0.86, (y - 0.003) * 0.86, 0.005]),
        mass=".10",
        rgba="0 0 0 0",
        group="3",
        friction=".7 .01 .001",
    )
    for i in range(len(top)):
        j = (i + 1) % len(top)
        points = [
            (*outline[k], z)
            for outline, z in (
                (bottom, 0.01),
                (inner_bottom, 0.01),
                (top, height - 0.004),
                (inner_top, height - 0.004),
            )
            for k in (i, j)
        ]
        mesh = prefix + f"_wall_{i}"
        faces = [
            0,
            1,
            3,
            0,
            3,
            2,
            4,
            6,
            7,
            4,
            7,
            5,
            0,
            4,
            5,
            0,
            5,
            1,
            2,
            3,
            7,
            2,
            7,
            6,
            0,
            2,
            6,
            0,
            6,
            4,
            1,
            5,
            7,
            1,
            7,
            3,
        ]
        ET.SubElement(
            assets,
            "mesh",
            name=mesh,
            vertex=numbers(v for p in points for v in p),
            face=numbers(faces),
        )
        ET.SubElement(
            body,
            "geom",
            name=f"supply_basket_wall_{i}",
            type="mesh",
            mesh=mesh,
            mass=str(0.20 / len(top)),
            rgba="0 0 0 0",
            group="3",
            friction=".7 .01 .001",
        )
        ET.SubElement(
            body,
            "geom",
            name=f"supply_basket_rim_{i}",
            type="capsule",
            fromto=numbers([*top[i], height - 0.004, *top[j], height - 0.004]),
            size=".0035",
            mass=str(0.05 / len(top)),
            rgba="0 0 0 0",
            group="3",
            friction=".7 .01 .001",
        )


def architecture(root):
    world = root.find("worldbody")
    wall = world.find("geom[@name='rear_wall']")
    attributes = wall.attrib.copy()
    world.remove(wall)
    for name, pos, size in (
        ("rear_wall", (-1.24, 1.70, 1.31), (0.81, 0.038, 1.31)),
        ("rear_wall_right", (1.34, 1.70, 1.31), (0.71, 0.038, 1.31)),
        ("rear_wall_below", (0.1, 1.70, 0.725), (0.53, 0.038, 0.725)),
        ("rear_wall_above", (0.1, 1.70, 2.405), (0.53, 0.038, 0.215)),
    ):
        ET.SubElement(
            world,
            "geom",
            **{**attributes, "name": name, "pos": numbers(pos), "size": numbers(size)},
        )
    surround = world.find("geom[@name='window_surround']")
    attributes = surround.attrib.copy()
    world.remove(surround)
    for name, pos, size in (
        ("window_surround", (-0.46, 1.645, 1.82), (0.03, 0.042, 0.45)),
        ("window_surround_right", (0.66, 1.645, 1.82), (0.03, 0.042, 0.45)),
        ("window_surround_top", (0.1, 1.645, 2.23), (0.53, 0.042, 0.04)),
        ("window_surround_bottom", (0.1, 1.645, 1.41), (0.53, 0.042, 0.04)),
    ):
        ET.SubElement(
            world,
            "geom",
            **{**attributes, "name": name, "pos": numbers(pos), "size": numbers(size)},
        )
    glass = world.find("geom[@name='window_panel']")
    glass.set("size", ".53 .004 .37")
    glass.set("rgba", ".75 .86 .91 .18")
    ET.SubElement(
        world,
        "geom",
        name="laundry_ceiling",
        type="box",
        pos="0 0 2.65",
        size="2.05 1.7 .03",
        material="cream",
    )
    for light in world.findall("light"):
        point = list(map(float, light.get("pos", "0 0 0").split()))
        if point[2] > 2.5:
            point[2] = 2.45
            light.set("pos", numbers(point))
    for camera in world.findall("camera"):
        point = list(map(float, camera.get("pos").split()))
        if point[2] <= 2.5:
            continue
        axes = list(map(float, camera.get("xyaxes").split()))
        x, y = axes[:3], axes[3:]
        z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
        if z[2] > 0:
            distance = (point[2] - 2.5) / z[2]
            camera.set("pos", numbers(point[i] - distance * z[i] for i in range(3)))
            camera.set("fovy", "78" if camera.get("name") == "overview" else "60")


def model_xml():
    from .laundry_model import model_xml as original

    root = ET.fromstring(original())
    architecture(root)
    basket(root)
    import_detail_assets(root, SOURCE_BOTTLES)
    return ET.tostring(root, encoding="unicode")
