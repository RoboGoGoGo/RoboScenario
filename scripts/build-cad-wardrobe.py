"""Author the current wardrobe: framed doors, shelves, rail and hinge hardware."""

import argparse
import math
import shutil
from pathlib import Path

from cad_authoring import Assembly, panel, rod


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    output = parser.parse_args().output
    materials = dict(
        oak=dict(rgba=[1, 1, 1, 1], specular=0.15, shininess=0.08),
        sage=dict(rgba=[0.51, 0.61, 0.52, 1], specular=0.15, shininess=0.12),
        brass=dict(rgba=[0.69, 0.51, 0.25, 1], specular=0.65, shininess=0.55),
        steel=dict(rgba=[0.55, 0.58, 0.61, 1], specular=0.7, shininess=0.6),
    )
    assembly = Assembly(
        output, "cad-wardrobe", materials, dict(oak=650.0, sage=650.0, brass=8500.0, steel=7850.0)
    )
    texture = (
        Path(__file__).resolve().parents[2]
        / "robogogogo/runs/workbench/vendor/robocasa/robocasa/models/assets/textures/wood/wood_grain_1.png"
    )
    shutil.copy2(texture, output / "oak.png")
    materials["oak"].update(
        texture="oak.png",
        license="CC-BY-4.0",
        source="RoboCasa asset pack",
        source_url="https://github.com/robocasa/robocasa",
    )
    carcass = [
        panel("left-side", (18, 750, 2142), (-521, 10, 1161)),
        panel("right-side", (18, 750, 2142), (521, 10, 1161)),
        panel("back", (1024, 12, 2142), (0, 374, 1161), radius=0.5),
        panel("cornice-lower", (1080, 790, 12), (0, 0, 2238), radius=1),
        panel("cornice-upper", (1100, 810, 16), (0, 0, 2252), radius=2),
        panel("plinth-front", (1024, 18, 70), (0, -345, 110), radius=1),
        panel("plinth-rear", (1024, 18, 70), (0, 345, 110), radius=1),
    ]
    for x in [-480, 480]:
        for y in [-305, 305]:
            carcass.append(panel(f"foot-{x}-{y}", (54, 54, 90), (x, y, 45), radius=4))
    for z in [160, 1020, 1680]:
        carcass.append(panel(f"shelf-{z}", (1020, 720, 30), (0, 0, z), radius=0.7))
    for index, (lower, upper) in enumerate([(175, 1005), (1035, 1665), (1695, 2232)]):
        carcass.append(
            panel(
                f"divider-{index}",
                (18, 700, upper - lower),
                (0, 0, (upper + lower) / 2),
                radius=0.7,
            )
        )
    carcass.extend(
        [
        rod("hanging-rail", 12.5, 490, (260, 80, 2090), axis="x", material="steel", bevel=1),
        panel("rail-socket-left", (6, 40, 40), (12, 80, 2090), "steel", 1),
        panel("rail-socket-right", (6, 40, 40), (508, 80, 2090), "steel", 1),
        ]
    )
    for sign in [-1, 1]:
        for z in [275, 1155, 2035]:
            carcass.append(
                panel(f"hinge-plate-{sign}-{z}", (12, 26, 50), (sign * 524, -390, z), "brass", 1)
            )
    assembly.link("wardrobe", None, [0, 0, 0], None, carcass)
    for side, sign in [("left", -1), ("right", 1)]:
        items = []
        for x in [33, 499]:
            items.append(panel(f"stile-{x}", (58, 22, 2136), (-sign * x, 0, 0), "sage", 1.5))
        for z in [-1029, 1029]:
            items.append(panel(f"rail-{z}", (408, 22, 78), (-sign * 266, 0, z), "sage", 1.5))
        items.append(panel("middle-rail", (408, 22, 94), (-sign * 266, 0, 0), "sage", 1.5))
        for z in [-518.5, 518.5]:
            items.append(
                panel(f"recessed-panel-{z}", (408, 8, 943), (-sign * 266, 5, z), "sage", 0.7)
            )
        for z in [-880, 0, 880]:
            items.append(rod(f"hinge-barrel-{z}", 8, 45, (0, 0, z), bevel=1))
        for z in [-90, 90]:
            items.append(rod(f"pull-post-{z}", 6, 42, (-sign * 456, -32, z), axis="y", bevel=0.5))
            items.append(
                rod(f"escutcheon-{z}", 10, 3, (-sign * 456, -12.5, z), axis="y", bevel=0.5)
            )
        items.append(rod("handle", 7, 220, (-sign * 456, -53, 0), bevel=1.5))
        assembly.link(
            "wardrobe-" + side,
            "wardrobe",
            [sign * 0.532, -0.414, 1.155],
            dict(
                type="hinge",
                axis=[0, 0, sign],
                range=[0, math.radians(105)],
                damping=1.5,
                frictionloss=0.25,
                armature=0.06,
            ),
            items,
        )
    assembly.finish(
        __file__,
        "Solid-derived mass properties at authored densities. Fixed carcass, ideal hinges with authored friction/damping. Rigid shelves and clothing; no robot manipulation or structural/tipping qualification.",
        dict(
            width_m=1.1,
            depth_m=0.81,
            height_m=2.26,
            shelf_tops_m=[0.175, 1.035, 1.695],
            front_panel_gap_m=0.008,
            handle_clearance_m=0.035,
            door_travel_deg=105,
        ),
    )


if __name__ == "__main__":
    main()
