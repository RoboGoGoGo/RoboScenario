"""Detailed furniture profile for live rooms; recorded task models stay separate."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).with_name("assets") / "room_detail"
FURNITURE = (
    ("sofa", "Sofa_01", 1.35, "1 0 0 0"),
    ("armchair", "ArmChair_01", 0.94, "1 0 0 0"),
    ("coffee-table", "modern_coffee_table_01", 0.45 / 0.39, "0.70710678 0 0 0.70710678"),
)
BEDROOM_FURNITURE = (
    ("desk-chair", "dining_chair_02", 1.0, "1 0 0 0"),
    ("alarm-clock", "alarm_clock_01", 1.0, "1 0 0 0"),
)


def detailed_fixture_names(fixtures, kind, *, source_pillows=False):
    names = (
        {
            "sofa": "Carved-wood linen sofa",
            "armchair": "Upholstered reading armchair",
            "coffee-table": "Oak and stone coffee table",
        }
        if kind == "living-room"
        else {
            "desk-chair": "Tufted leather desk chair",
            "bedroom-phone": "Phone with flexible lead",
            "alarm-clock": "Twin-bell bedside clock",
        }
    )
    if source_pillows and kind == "living-room":
        names.update(
            {
                "sofa-cushion-sage": "Woven throw pillow",
                "sofa-cushion-clay": "Textured throw pillow",
            }
        )
    return [{**item, "name": names.get(item["id"], item["name"])} for item in fixtures]


def detailed_room_xml(xml, kind="living-room", *, source_pillows=False):
    root = ET.fromstring(xml)
    architectural_detail(root)
    if kind == "bedroom":
        from .room_cable import add_phone_cable

        add_phone_cable(root)
    import_detail_assets(root, FURNITURE if kind == "living-room" else BEDROOM_FURNITURE)
    for name in ("sofa-cushion-sage", "sofa-cushion-clay") if kind == "living-room" else ():
        body = root.find(f".//body[@name='{name}']")
        point = body.get("pos").split()
        point[2] = "0.65"
        body.set("pos", " ".join(point))
    if source_pillows and kind == "living-room":
        from .source_pillow_detail import import_source_pillows

        import_source_pillows(root)
    return ET.tostring(root, encoding="unicode")


def import_detail_assets(root, furniture, *, asset_root=ROOT):
    """Retain source visuals and declared masses with separate native contacts."""
    assets = root.find("asset")
    texture_assets = {}
    for body_name, slug, scale, quat in furniture:
        body = root.find(f".//body[@name='{body_name}']")
        if body is None:
            raise ValueError("Detailed room is missing furniture: " + body_name)
        folder = Path(asset_root) / slug
        data = (folder / "manifest.json").read_bytes()
        manifest = json.loads(data)
        if not manifest.get("collision_meshes"):
            raise ValueError("Prepare the detailed furniture contact meshes first.")
        identity = hashlib.sha256(data).hexdigest()[:12]
        prefix = "detail_" + body_name.replace("-", "_") + "_" + identity
        movable = body.find("freejoint") is not None or body.find("joint[@type='free']") is not None
        inertial = body.find("inertial")
        original_geom_mass = sum(float(g.get("mass", "0")) for g in body.findall("geom"))
        mass = float(inertial.get("mass")) if inertial is not None else original_geom_mass or 3.0
        if body_name == "alarm-clock":
            from .room_clock import HAND_MASS, HANDS

            mass -= HAND_MASS * sum(part.get("source_node") in HANDS for part in manifest["parts"])
        volumes = manifest.get("collision_volume_m3")
        if movable and volumes is not None:
            if len(volumes) != len(manifest["collision_meshes"]) or any(v <= 0 for v in volumes):
                raise ValueError("Contact volume metadata must match the native hulls.")
            # New volume-aware imports infer inertia from the actual contact
            # geometry, scaled to the retained declared mass. Earlier profiles
            # keep their already-checked explicit inertia.
            if inertial is not None:
                body.remove(inertial)
        for old in list(body):
            if old.tag == "geom":
                body.remove(old)
        for index, part in enumerate(manifest["parts"]):
            name = prefix + f"_visual_{index}"
            ET.SubElement(
                assets,
                "mesh",
                name=name,
                file=str(folder / part["mesh"]),
                scale=f"{scale} {scale} {scale}",
            )
            material = dict(name=name, rgba="1 1 1 1", specular="0.12", shininess="0.08")
            if "glass" in (part.get("source_material") or "").lower():
                material["rgba"] = "1 1 1 .18"
            if part["texture"]:
                texture_path = str(folder / part["texture"])
                if texture_path not in texture_assets:
                    ET.SubElement(assets, "texture", name=name, type="2d", file=texture_path)
                    texture_assets[texture_path] = name
                material["texture"] = texture_assets[texture_path]
            ET.SubElement(assets, "material", **material)
            ET.SubElement(
                body,
                "geom",
                name=name,
                type="mesh",
                mesh=name,
                material=name,
                quat=quat,
                contype="0",
                conaffinity="0",
                mass="0",
                group="1",
            )
        for index, path in enumerate(manifest["collision_meshes"]):
            name = prefix + f"_contact_{index}"
            ET.SubElement(
                assets, "mesh", name=name, file=str(folder / path), scale=f"{scale} {scale} {scale}"
            )
            contact = dict(
                name=name,
                type="mesh",
                mesh=name,
                quat=quat,
                rgba="0 0 0 0",
                group="3",
                friction="0.7 0.015 0.002",
            )
            if movable:
                weight = (
                    volumes[index] / sum(volumes)
                    if volumes is not None
                    else 1 / len(manifest["collision_meshes"])
                )
                contact["mass"] = str(mass * weight)
            ET.SubElement(
                body,
                "geom",
                **contact,
            )
        if body_name == "alarm-clock":
            from .room_clock import add_clock_hands

            add_clock_hands(root, body, prefix, manifest)


def architectural_detail(root):
    """A real glazed opening, interior ceiling and cameras below that ceiling."""
    world = root.find("worldbody")
    wall = world.find("geom[@name='rear_wall']")
    if wall is None:
        return
    attributes = wall.attrib.copy()
    world.remove(wall)
    for name, pos, size in (
        ("rear_wall", (-1.42, 2.34, 1.45), (1.02, 0.04, 1.45)),
        ("rear_wall_right", (1.67, 2.34, 1.45), (0.77, 0.04, 1.45)),
        ("rear_wall_below", (0.25, 2.34, 0.635), (0.65, 0.04, 0.635)),
        ("rear_wall_above", (0.25, 2.34, 2.615), (0.65, 0.04, 0.285)),
    ):
        value = {
            **attributes,
            "name": name,
            "pos": " ".join(map(str, pos)),
            "size": " ".join(map(str, size)),
        }
        ET.SubElement(world, "geom", **value)
    glass = world.find("geom[@name='window_glass']")
    if glass is not None:
        glass.set("contype", "1")
        glass.set("conaffinity", "1")
    ET.SubElement(
        world,
        "geom",
        name="interior_ceiling",
        type="box",
        pos="0 0 2.93",
        size="2.4 2.3 .03",
        material="white",
    )
    for light in world.findall("light"):
        if light.get("name") == "daylight":
            light.set("pos", ".25 2.1 2.4")
            light.set("dir", "-.15 -.8 -.6")
        elif light.get("name") == "fill":
            light.set("pos", "0 -1.6 2.6")
            light.set("dir", "0 .3 -1")
    for camera in world.findall("camera"):
        point = list(map(float, camera.get("pos").split()))
        if point[2] <= 2.75:
            continue
        axes = list(map(float, camera.get("xyaxes").split()))
        x, y = axes[:3], axes[3:]
        z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
        if z[2] <= 0:
            continue
        # Advance along the existing viewing direction, retaining its orientation.
        distance = (point[2] - 2.72) / z[2]
        point = [point[i] - distance * z[i] for i in range(3)]
        camera.set("pos", " ".join(map(str, point)))
        camera.set("fovy", "78" if camera.get("name") == "overview" else "60")


def native_camera_orbit(model, data, name, target):
    import math

    import numpy as np

    position = data.cam_xpos[model.camera(name).id]
    offset = position - np.asarray(target)
    return (
        float(np.linalg.norm(offset)),
        math.degrees(math.atan2(offset[1], offset[0])) + 180,
        -math.degrees(math.atan2(offset[2], np.linalg.norm(offset[:2]))),
    )


def keep_camera_below_ceiling(camera, *, height=2.78):
    import math

    rise = -math.sin(math.radians(camera.elevation))
    if rise > 0:
        camera.distance = min(camera.distance, max(0.25, (height - camera.lookat[2]) / rise))
