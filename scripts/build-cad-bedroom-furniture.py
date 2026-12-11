"""Editable desk, bedside table and storage-bed assemblies for the current room."""

import argparse
import shutil
from pathlib import Path

from cad_authoring import Assembly, panel, rod


def materials(output, name):
    values = dict(
        oak=dict(rgba=[1, 1, 1, 1], specular=0.12, shininess=0.08),
        sage=dict(rgba=[0.51, 0.61, 0.52, 1], specular=0.10, shininess=0.12),
        brass=dict(rgba=[0.69, 0.51, 0.25, 1], specular=0.6, shininess=0.5),
        steel=dict(rgba=[0.55, 0.58, 0.61, 1], specular=0.6, shininess=0.5),
    )
    assembly = Assembly(
        output, name, values, dict(oak=650.0, sage=650.0, brass=8500.0, steel=7850.0)
    )
    texture = (
        Path(__file__).resolve().parents[2]
        / "robogogogo/runs/workbench/vendor/robocasa/robocasa/models/assets/textures/wood/wood_grain_1.png"
    )
    shutil.copy2(texture, output / "oak.png")
    values["oak"].update(
        texture="oak.png",
        license="CC-BY-4.0",
        source="RoboCasa asset pack",
        source_url="https://github.com/robocasa/robocasa",
    )
    return assembly


def slide(axis=(0, -1, 0), travel=0.32):
    return dict(
        type="slide",
        axis=list(axis),
        range=[0, travel],
        damping=6.0,
        frictionloss=0.6,
        armature=0.02,
    )


def front(width, height, y, material="sage"):
    stile = 35
    rail = 26
    pieces = []
    for sign in [-1, 1]:
        pieces.append(
            panel(
                f"stile-{sign}",
                (stile, 18, height),
                (sign * (width - stile) / 2, y, 0),
                material,
                1.2,
            )
        )
        pieces.append(
            panel(
                f"rail-{sign}",
                (width - 2 * stile, 18, rail),
                (0, y, sign * (height - rail) / 2),
                material,
                1.2,
            )
        )
    pieces.append(
        panel(
            "recessed-panel",
            (width - 2 * stile, 8, height - 2 * rail),
            (0, y + 5, 0),
            material,
            0.7,
        )
    )
    for x in [-50, 50]:
        pieces.append(rod(f"pull-post-{x}", 4, 33, (x, y - 25.5, 0), axis="y", bevel=0.7))
    pieces.append(rod("handle", 5.5, 125, (0, y - 42, 0), axis="x", bevel=1.2))
    return pieces


def nightstand(assembly):
    parts = [
        panel("left-side", (16, 540, 500), (-257, 0, 330)),
        panel("right-side", (16, 540, 500), (257, 0, 330)),
        panel("back", (498, 12, 500), (0, 264, 330)),
        panel("base", (498, 516, 14), (0, 0, 100)),
        panel("top", (550, 590, 30), (0, 0, 595), radius=3),
    ]
    for x in [-215, 215]:
        for y in [-225, 225]:
            parts.append(panel(f"foot-{x}-{y}", (50, 50, 80), (x, y, 40), radius=3))
    for z in [231, 467]:
        for sign in [-1, 1]:
            parts.append(
                panel(f"guide-{z}-{sign}", (8, 470, 12), (sign * 242, -10, z - 65), "steel", 0.5)
            )
    assembly.link("nightstand", None, [0, 0, 0], None, parts)
    for label, z in [("bottom", 231), ("top", 467)]:
        pieces = [
            panel("floor", (470, 520, 8), (0, -16, -79), radius=0.5),
            panel("left-wall", (12, 520, 160), (-229, -16, 5), radius=0.7),
            panel("right-wall", (12, 520, 160), (229, -16, 5), radius=0.7),
            panel("back", (446, 12, 160), (0, 238, 5), radius=0.7),
            panel("front-liner", (446, 18, 160), (0, -267, 5), radius=0.7),
            *front(520, 218, -285),
        ]
        assembly.link("nightstand-" + label, "nightstand", [0, 0, z * 0.001], slide(), pieces)


def desk(assembly):
    parts = [panel("top", (1020, 1300, 30), (0, 0, 752), radius=4)]
    for x in [-430, 430]:
        for y in [-560, 560]:
            parts.append(panel(f"leg-{x}-{y}", (60, 60, 737), (x, y, 368.5), radius=4))
    for y in [-550, 550]:
        parts.append(panel(f"apron-{y}", (920, 18, 112), (0, y, 680), radius=2))
    parts.append(panel("rear-apron", (18, 1082, 112), (-450, 0, 680), radius=2))
    for y in [-397, 397]:
        parts.append(panel(f"drawer-guide-{y}", (430, 8, 12), (245, y, 620), "steel", 0.5))
    assembly.link("desk", None, [0, 0, 0], None, parts)
    pieces = [
        panel("floor", (430, 760, 8), (40, 0, -60), radius=0.5),
        panel("wall-near", (430, 12, 102), (40, -374, -5), radius=0.7),
        panel("wall-far", (430, 12, 102), (40, 374, -5), radius=0.7),
        panel("back", (12, 736, 102), (-169, 0, -5), radius=0.7),
        panel("front", (18, 860, 130), (269, 0, 0), "sage", 1.5),
        panel("front-inset", (8, 770, 80), (283, 0, 0), "sage", 1),
    ]
    for y in [-75, 75]:
        pieces.append(rod(f"pull-post-{y}", 5, 34, (304, y, 0), axis="x", bevel=0.8))
    pieces.append(rod("handle", 6, 180, (321, 0, 0), axis="y", bevel=1.2))
    assembly.link("desk-drawer", "desk", [0.23, 0, 0.665], slide((1, 0, 0), 0.28), pieces)


def bed(assembly):
    parts = []
    for x in [-820, 820]:
        parts.append(panel(f"side-rail-{x}", (40, 2100, 180), (x, 0, 300), radius=3))
    for x in [-820, 820]:
        for y in [-950, 950]:
            parts.append(panel(f"foot-{x}-{y}", (60, 80, 210), (x, y, 105), radius=5))
    for y in [-1070, 1070]:
        for z, height in [(155, 30), (370, 40)]:
            parts.append(panel(f"end-rail-{y}-{z}", (1600, 35, height), (0, y, z), radius=2))
        parts.append(panel(f"central-end-post-{y}", (40, 35, 180), (0, y, 260), radius=2))
    parts.append(panel("central-beam", (40, 2050, 70), (0, 0, 345), radius=2))
    for index in range(16):
        parts.append(
            panel(f"support-slat-{index}", (1600, 72, 20), (0, -975 + 130 * index, 380), radius=1)
        )
    for x in [-910, 910]:
        parts.append(panel(f"headboard-post-{x}", (60, 65, 1110), (x, 1080, 805), radius=4))
    for z in [540, 1330]:
        parts.append(panel(f"headboard-rail-{z}", (1760, 40, 60), (0, 1080, z), radius=3))
    for index in range(9):
        parts.append(
            panel(
                f"headboard-slat-{index}", (165, 25, 730), (-720 + 180 * index, 1080, 935), radius=2
            )
        )
    for x in [-410, 410]:
        for sign in [-1, 1]:
            parts.append(
                panel(
                    f"storage-guide-{x}-{sign}",
                    (8, 1120, 12),
                    (x + sign * 352, -450, 200),
                    "steel",
                    0.5,
                )
            )
    assembly.link("bed", None, [0, 0, 0], None, parts)
    for label, x in [("left", -410), ("right", 410)]:
        pieces = [
            panel("floor", (680, 1200, 8), (0, 0, -75), radius=0.5),
            panel("wall-left", (12, 1200, 130), (-334, 0, -6), radius=0.7),
            panel("wall-right", (12, 1200, 130), (334, 0, -6), radius=0.7),
            panel("back", (656, 12, 130), (0, 594, -6), radius=0.7),
            panel("front-liner", (656, 18, 130), (0, -609, -6), radius=0.7),
            *front(730, 154, -626, material="oak"),
        ]
        assembly.link(
            "bed-drawer-" + label, "bed", [x * 0.001, -0.45, 0.26], slide(travel=0.45), pieces
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("nightstand", "desk", "bed"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assembly = materials(args.output, "cad-" + args.kind)
    dict(nightstand=nightstand, desk=desk, bed=bed)[args.kind](assembly)
    assembly.finish(
        __file__,
        "Solid-derived furniture mass at authored densities. Fixed frame and ideal drawer guides; authored friction/damping. Sleeping surfaces supplied separately; no soft material, tipping or structural calibration claim.",
        dict(kind=args.kind, units="m", editable_solids=True),
    )


if __name__ == "__main__":
    main()
