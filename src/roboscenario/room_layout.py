"""Robot-sized room layouts. Move furniture groups; never scale their geometry."""

import copy
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET


def layout_definition(room):
    path = Path(__file__).with_name("layouts") / (room + "-rover.json")
    value = json.loads(path.read_text())
    if value.get("schema") != "roboscenario-room-layout-v1" or value["room"] != room:
        raise ValueError("Choose a supported room layout definition")
    return value


def numbers(values):
    return " ".join(format(float(x), ".12g") for x in values)


def laundry_scene_xml(layout=None):
    from .laundry_detail import model_xml

    xml = model_xml()
    return apply_layout(xml, "laundry", layout)[0] if layout else xml


def translate(element, delta):
    point = [float(x) for x in element.get("pos", "0 0 0").split()]
    element.set("pos", numbers([x + y for x, y in zip(point, delta)]))


def apply_layout(xml, room, layout="rover"):
    if layout != "rover":
        raise ValueError("Choose the supported rover room layout")
    definition = layout_definition(room)
    root = ET.fromstring(xml)
    world = root.find("worldbody")
    old = definition["original_floor"]
    new = definition["floor"]
    hx, hy = new["half_size_m"]
    cx, cy = new["center_m"]
    floor = world.find(f"geom[@name='{definition['floor_geom']}']")
    if floor is None:
        raise ValueError("Layout is missing its native floor")
    size = list(map(float, floor.get("size").split()))
    if any(abs(a - b) > 1e-8 for a, b in zip(size[:2], old["half_size_m"])):
        raise ValueError("Room layout requires its original floor; do not apply it twice")
    size[:2] = [hx, hy]
    floor.set("size", numbers(size))
    point = list(map(float, floor.get("pos").split()))
    point[:2] = [cx, cy]
    floor.set("pos", numbers(point))
    dx = hx - old["half_size_m"][0]
    dy = hy - old["half_size_m"][1]
    if room in ("living-room", "bedroom"):
        # Detailed architecture has a fixed-size real window. Extend the wall
        # panels around it and translate the glazing/frame, retaining scale.
        for element in list(world):
            name = element.get("name", "")
            if element.tag == "geom":
                if name in ("rear_wall", "rear_wall_right"):
                    sign = -1 if name == "rear_wall" else 1
                    translate(element, [sign * dx / 2, dy, 0])
                    size = list(map(float, element.get("size").split()))
                    size[0] += dx / 2
                    element.set("size", numbers(size))
                elif name in ("rear_wall_below", "rear_wall_above") or name.startswith("window_"):
                    translate(element, [0, dy, 0])
                elif name in ("left_wall", "right_wall"):
                    translate(element, [-dx if name == "left_wall" else dx, 0, 0])
                    size = list(map(float, element.get("size").split()))
                    size[1] = hy
                    element.set("size", numbers(size))
                elif name.startswith("skirting_"):
                    x = float(element.get("pos").split()[0])
                    translate(element, [-dx if x < 0 else dx, 0, 0])
                    size = list(map(float, element.get("size").split()))
                    size[1] = hy
                    element.set("size", numbers(size))
                elif name == "back_skirting":
                    translate(element, [0, dy, 0])
                    size = list(map(float, element.get("size").split()))
                    size[0] = hx
                    element.set("size", numbers(size))
                elif name == "interior_ceiling":
                    size = list(map(float, element.get("size").split()))
                    size[:2] = [hx, hy]
                    element.set("size", numbers(size))
            elif element.tag == "light" and name == "daylight":
                translate(element, [0, dy, 0])
    else:
        # The laundry work line keeps its qualified physical coordinates.
        # Grow into the front/right, preserving rear and left supports.
        for name in ("rear_wall_right", "rear_trim"):
            element = world.find(f"geom[@name='{name}']")
            if element is not None:
                span = 2 * (hx - old["half_size_m"][0])
                translate(element, [span / 2, 0, 0])
                size = list(map(float, element.get("size").split()))
                size[0] += span / 2
                element.set("size", numbers(size))
        for name in ("left_wall", "left_trim"):
            element = world.find(f"geom[@name='{name}']")
            if element is not None:
                translate(element, [0, cy, 0])
                size = list(map(float, element.get("size").split()))
                size[1] = hy
                element.set("size", numbers(size))
        ceiling = world.find("geom[@name='laundry_ceiling']")
        if ceiling is not None:
            translate(ceiling, [cx, cy, 0])
            size = list(map(float, ceiling.get("size").split()))
            size[:2] = [hx, hy]
            ceiling.set("size", numbers(size))
    seen = set()
    for group in definition["groups"]:
        for name in group["bodies"]:
            if name in seen:
                raise ValueError("Layout moves an asset more than once: " + name)
            seen.add(name)
            element = world.find(f"body[@name='{name}']")
            if element is None:
                raise ValueError("Layout references missing native body: " + name)
            translate(element, group["translation_m"])
    for name, view in definition.get("cameras", {}).items():
        camera = world.find(f"camera[@name='{name}']")
        if camera is None:
            continue
        eye = view["position_m"]
        target = view["target_m"]
        z = [a - b for a, b in zip(eye, target)]
        length = math.sqrt(sum(x * x for x in z))
        z = [x / length for x in z]
        x = [-z[1], z[0], 0]
        length = math.hypot(x[0], x[1])
        x = [v / length for v in x]
        y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]]
        camera.set("pos", numbers(eye))
        camera.set("xyaxes", numbers([*x, *y]))
        camera.set("fovy", str(view.get("fovy_deg", 65)))
    return ET.tostring(root, encoding="unicode"), copy.deepcopy(definition)
