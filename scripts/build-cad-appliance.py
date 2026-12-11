"""Editable front-loading appliance with an open drum and separate door/motor."""

import argparse
import json
import math
from pathlib import Path

import build123d as cad
from cad_authoring import Assembly, panel, rod


def ring_contacts(center, inner, outer, depth, count=96):
    radius = (inner + outer) / 2
    shapes = []
    for i in range(count):
        angle = i * 2 * math.pi / count
        shapes.append(
            dict(
                type="box",
                pos_m=[
                    (center[0] + radius * math.cos(angle)) * 0.001,
                    center[1] * 0.001,
                    (center[2] + radius * math.sin(angle)) * 0.001,
                ],
                half_size_m=[
                    (outer - inner) * 0.0005,
                    depth * 0.0005,
                    outer * math.tan(math.pi / count) * 0.001,
                ],
                quat=[math.cos(angle / 2), 0, -math.sin(angle / 2), 0],
            )
        )
    return shapes


def ring(name, center, inner, outer, depth, material="steel", count=96, hollow=0):
    solid = cad.Cylinder(outer, depth) - cad.Cylinder(inner, depth + 2)
    if hollow:
        cavity = cad.Cylinder(outer - hollow, depth - 2 * hollow) - cad.Cylinder(
            inner + hollow, depth
        )
        solid = solid - cavity
    solid = solid.rotate(cad.Axis.X, 90).moved(cad.Location(center))
    return name, solid, material, ring_contacts(center, inner, outer, depth, count)


def front_plate():
    solid = cad.Box(800, 1.5, 860).moved(cad.Location((0, -390, 550)))
    opening = cad.Cylinder(268, 20).rotate(cad.Axis.X, 90).moved(cad.Location((0, -390, 650)))
    solid = solid - opening
    contacts = ring_contacts((0, -390, 650), 268, 312, 1.5)
    for i in range(32):
        low, high = -400 + i * 25, -375 + i * 25
        near = 0 if low <= 0 <= high else min(abs(low), abs(high))
        aperture = math.sqrt(max(0, 268**2 - near**2)) if near < 268 else 0
        if near >= 268:
            contacts.append(
                dict(
                    type="box",
                    pos_m=[(low + high) * 0.0005, -0.390, 0.550],
                    half_size_m=[0.0125, 0.00075, 0.430],
                )
            )
        else:
            for bottom, top in [(120, 650 - aperture), (650 + aperture, 980)]:
                if top > bottom:
                    contacts.append(
                        dict(
                            type="box",
                            pos_m=[(low + high) * 0.0005, -0.390, (bottom + top) * 0.0005],
                            half_size_m=[0.0125, 0.00075, (top - bottom) * 0.0005],
                        )
                    )
    return "front-aperture", solid, "enamel", contacts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("washer", "dryer"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    kind = args.kind
    materials = dict(
        enamel=dict(rgba=[0.89, 0.92, 0.90, 1], specular=0.28, shininess=0.35),
        steel=dict(rgba=[0.56, 0.60, 0.63, 1], specular=0.7, shininess=0.55),
        dark=dict(rgba=[0.06, 0.08, 0.09, 1], specular=0.2, shininess=0.18),
        sage=dict(rgba=[0.32, 0.49, 0.46, 1], specular=0.28, shininess=0.3),
        glass=dict(rgba=[0.58, 0.75, 0.78, 0.25], specular=0.8, shininess=0.8),
        plastic=dict(rgba=[0.72, 0.77, 0.77, 1], specular=0.15, shininess=0.2),
        concrete=dict(rgba=[0.46, 0.46, 0.42, 1], specular=0.02, shininess=0.02),
        worktop=dict(rgba=[0.89, 0.92, 0.90, 1], specular=0.18, shininess=0.18),
    )
    assembly = Assembly(
        args.output,
        "cad-" + kind,
        materials,
        dict(
            enamel=7850.0,
            steel=7850.0,
            dark=1200.0,
            sage=1200.0,
            glass=2500.0,
            plastic=1200.0,
            concrete=2400.0,
            worktop=700.0,
        ),
    )
    frame = [
        panel("side-left", (1.5, 747, 978), (-399.25, 0, 619), "enamel", 0.3),
        panel("side-right", (1.5, 747, 978), (399.25, 0, 619), "enamel", 0.3),
        panel("rear", (797, 1.5, 978), (0, 389.25, 619), "enamel", 0.3),
        panel("top", (800, 780, 22), (0, 0, 1119), "worktop", 3),
        panel("base", (797, 747, 1.5), (0, 0, 130.75), "steel", 0.3),
        front_plate(),
        panel("controls", (800, 20, 128), (0, -381, 1044), "plastic", 2),
        panel("display", (170, 3, 45), (130, -392.5, 1044), "dark", 1),
        panel("detergent-tray-face", (210, 12, 90), (-263, -395, 1044), "enamel", 1),
        panel("tray-pull", (120, 16, 12), (-263, -408, 1065), "dark", 2),
        rod("selector", 30, 16, (-60, -404, 1044), axis="y", material="sage", bevel=2),
        rod("start-button", 10, 6, (270, -396, 1044), axis="y", material="sage", bevel=1),
        ring("gasket", (0, -352.5, 650), 263, 282, 95, "dark",hollow=3),
        panel("counterweight-rear", (450, 60, 160), (0, 330, 950), "concrete", 3),
        panel("counterweight-bottom", (600, 80, 60), (0, 260, 210), "concrete", 3),
        rod("motor", 70, 170, (0, 275, 250), axis="y", material="dark", bevel=4),
        panel("motor-mount", (240, 140, 8), (0, 240, 173), "steel", 1),
    ]
    for x in [-340, 340]:
        for y in [-315, 315]:
            frame.append(rod(f"foot-{x}-{y}", 25, 130, (x, y, 65), material="dark", bevel=3))
    if kind == "dryer":
        frame = [p for p in frame if not p[0].startswith("counterweight-")]
    assembly.link(kind, None, [0, 0, 0], None, frame)

    # The perforations are real BREP cuts. Rigid contacts retain the continuous
    # inner envelope; liquid permeation through these holes is not qualified.
    drum = cad.Cylinder(261.8, 580) - cad.Cylinder(261, 584)
    drum = drum.rotate(cad.Axis.X, 90)
    tools = []
    for y in [-210, -70, 70, 210]:
        for i in range(24):
            angle = i * 15
            hole = cad.Cylinder(2.5, 8).rotate(cad.Axis.Y, 90).moved(cad.Location((261.75, y, 0)))
            tools.append(hole.rotate(cad.Axis.Y, angle))
    drum = drum.cut(*tools)
    drum_parts = [
        ("perforated-shell", drum, "steel", ring_contacts((0, 0, 0), 261, 261.8, 580, 128)),
        rod("rear-disc", 261, 1, (0, 290.5, 0), axis="y", material="steel"),
    ]
    for i in range(3):
        a = (i * 120 + 270) * math.pi / 180
        drum_parts.append(
            rod(
                f"lifting-rib-{i}",
                12,
                510,
                (245 * math.cos(a), 0, 245 * math.sin(a)),
                axis="y",
                material="plastic",
                bevel=2,
            )
        )
    assembly.link(
        kind + "-drum",
        kind,
        [0, -0.02, 0.65],
        dict(
            type="hinge",
            axis=[0, 1, 0],
            range=[-100 * math.pi, 100 * math.pi],
            damping=0.04,
            frictionloss=0.02,
            armature=0.02,
        ),
        drum_parts,
    )

    sign = -1 if kind == "washer" else 1
    center = -sign * 335
    door_parts = [
        ring("rim", (center, 0, 0), 238, 315, 40, "sage", hollow=2.5),
        ring("inner-lip", (center, 14, 0), 231, 245, 12, "dark"),
        ring("rear-boot",(center,37,0),238,285,34,"dark",hollow=3),
        rod("glass", 245, 8, (center, -11, 0), axis="y", material="glass"),
        panel("handle", (30, 25, 140), (-sign * 610, -35, 0), "plastic", 4),
        panel("handle-mount", (60, 12, 180), (-sign * 610, -15, 0), "sage", 3),
    ]
    for z in [-85, 85]:
        door_parts.append(panel(f"hinge-leaf-{z}", (45, 25, 35), (-sign * 18, 18, z), "steel", 2))
    assembly.link(
        kind + "-door",
        kind,
        [sign * 0.335, -0.454, 0.65],
        dict(
            type="hinge",
            axis=[0, 0, sign],
            range=[0, math.radians(105)],
            damping=0.6,
            frictionloss=0.12,
            armature=0.035,
        ),
        door_parts,
    )
    assembly.finish(
        __file__,
        "Solid-derived appliance mass at authored densities. Thin casing, non-convex open drum envelope, perforated visuals, ideal door/drum joints. Rigid contacts approximate the continuous envelope; water/heat/wash performance and liquid permeation are not qualified.",
        dict(
            kind=kind,
            width_m=0.8,
            depth_m=0.78,
            height_m=1.13,
            drum_aperture_m=0.522,
            door_travel_deg=105,
            real_perforations=96,
        ),
    )
    path = args.output / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["contact_contract"] = "roboscenario-oriented-contacts-v1"
    path.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
