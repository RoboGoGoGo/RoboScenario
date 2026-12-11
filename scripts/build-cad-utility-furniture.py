"""Editable utility furniture with solid joinery, cavities and separate moving links."""

import argparse
from pathlib import Path

import build123d as cad
from cad_authoring import Assembly, panel, rod


def materials(output, name):
    palette = dict(
        enamel=dict(rgba=[0.88, 0.91, 0.88, 1], specular=0.3, shininess=0.35),
        sage=dict(rgba=[0.22, 0.38, 0.35, 1], specular=0.2, shininess=0.2),
        oak=dict(rgba=[0.68, 0.52, 0.33, 1], specular=0.1, shininess=0.08),
        steel=dict(rgba=[0.62, 0.66, 0.68, 1], specular=0.75, shininess=0.65),
        rubber=dict(rgba=[0.045, 0.052, 0.05, 1], specular=0.08, shininess=0.1),
    )
    return Assembly(
        output,
        name,
        palette,
        dict(enamel=2200.0, sage=650.0, oak=650.0, steel=7850.0, rubber=1100.0),
    )


def pull(width, y, z=0):
    result = []
    for x in [-width / 2, width / 2]:
        result.append(
            rod(f"handle-post-{x}", 5, 26, (x, y, z), axis="y", material="steel", bevel=0.8)
        )
    result.append(rod("handle", 6, width + 26, (0, y - 14, z), axis="x", material="steel", bevel=1))
    return result


def door(width, height, y):
    result = []
    for side in [-1, 1]:
        result.append(
            panel(f"stile-{side}", (36, 20, height), (side * (width - 36) / 2, y, 0), "sage", 1.2)
        )
        result.append(
            panel(
                f"rail-{side}", (width - 72, 20, 30), (0, y, side * (height - 30) / 2), "sage", 1.2
            )
        )
    result.append(panel("inset", (width - 72, 9, height - 60), (0, y + 5, 0), "sage", 0.7))
    return result


def folding(assembly):
    frame = [
        panel("side-left", (20, 610, 680), (-505, 0, 490), "sage", 1),
        panel("side-right", (20, 610, 680), (505, 0, 490), "sage", 1),
        panel("back", (990, 12, 680), (0, 299, 490), "sage", 0.7),
        panel("base", (990, 580, 18), (0, 0, 159), "oak", 1),
        panel("worktop", (1100, 690, 55), (0, -5, 882.5), "enamel", 5),
    ]
    for x in [-460, 460]:
        for y in [-250, 250]:
            frame.append(panel(f"foot-{x}-{y}", (60, 60, 150), (x, y, 75), "sage", 3))
    for z in [280, 540, 740]:
        for side in [-1, 1]:
            frame.append(
                panel(f"guide-{z}-{side}", (12, 500, 12), (side * 482, -10, z - 60), "steel", 0.6)
            )
    assembly.link("folding", None, [0, 0, 0], None, frame)
    for name, z, height in [("bottom", 280, 215), ("middle", 540, 225), ("top", 740, 155)]:
        floor = -height / 2 + 18
        pieces = [
            panel("floor", (930, 540, 10), (0, -35, floor), "oak", 0.6),
            panel("wall-left", (12, 540, height - 36), (-459, -35, 7), "oak", 0.6),
            panel("wall-right", (12, 540, height - 36), (459, -35, 7), "oak", 0.6),
            panel("rear", (906, 12, height - 36), (0, 229, 7), "oak", 0.6),
            panel("front-liner", (906, 18, height - 36), (0, -296, 7), "oak", 0.7),
            *door(990, height, -320),
            *pull(180, -346),
        ]
        assembly.link(
            "folding-" + name,
            "folding",
            [0, 0, z * 0.001],
            dict(
                type="slide",
                axis=[0, -1, 0],
                range=[0, 0.42],
                damping=12.0,
                frictionloss=1.0,
                armature=0.02,
            ),
            pieces,
        )


def cupboard(assembly):
    parts = [
        panel("left", (20, 340, 620), (-290, 0, 0), "sage", 1),
        panel("right", (20, 340, 620), (290, 0, 0), "sage", 1),
        panel("back", (560, 12, 580), (0, 164, 0), "sage", 0.6),
    ]
    for z in [-300, 0, 300]:
        parts.append(panel("shelf-" + str(z), (560, 320, 18), (0, 0, z), "oak", 1))
    assembly.link("cupboard", None, [0, 0, 0], None, parts)
    pieces = [
        (
            name,
            solid.moved(cad.Location((295, 0, 0))),
            material,
            [
                {**contact, "pos_m": [contact["pos_m"][0] + 0.295, *contact["pos_m"][1:]]}
                for contact in contacts
            ],
        )
        for name, solid, material, contacts in [*door(590, 600, 0), *pull(120, -28)]
    ]
    assembly.link(
        "cupboard-door",
        "cupboard",
        [-0.295, -0.19, 0],
        dict(
            type="hinge",
            axis=[0, 0, -1],
            range=[0, 1.8325957146],
            damping=0.5,
            frictionloss=0.08,
            armature=0.02,
        ),
        pieces,
    )


def sink(assembly):
    parts = [
        panel("left", (20, 700, 700), (-270, 0, 450), "sage", 1),
        panel("right", (20, 700, 700), (270, 0, 450), "sage", 1),
        panel("base", (520, 680, 20), (0, 0, 120), "sage", 1),
        panel("rear", (520, 12, 680), (0, 344, 450), "sage", 1),
    ]
    # Rounded deep utility bowl: subtract a filleted cavity from a filleted
    # solid, then open the drain. Contacts use thin walls around the cavity.
    outside = cad.Box(600, 720, 145)
    outside = cad.fillet(outside.edges().filter_by(cad.Axis.Z), 35)
    cavity = cad.Box(480, 560, 160).moved(cad.Location((0, 0, 30)))
    cavity = cad.fillet(cavity.edges().filter_by(cad.Axis.Z), 30)
    bowl = outside - cavity
    bowl = bowl.moved(cad.Location((0, 0, 847.5)))
    drain = cad.Cylinder(28, 80).moved(cad.Location((0, 0, 790)))
    bowl = bowl - drain
    contacts = []
    for side in [-1, 1]:
        contacts.extend(
            [
                dict(type="box", pos_m=[side * 0.27, 0, 0.895], half_size_m=[0.03, 0.36, 0.025]),
                dict(type="box", pos_m=[0, side * 0.32, 0.895], half_size_m=[0.24, 0.04, 0.025]),
                dict(type="box", pos_m=[side * 0.247, 0, 0.835], half_size_m=[0.007, 0.28, 0.06]),
                dict(type="box", pos_m=[0, side * 0.287, 0.835], half_size_m=[0.24, 0.007, 0.06]),
            ]
        )
    contacts.append(dict(type="box", pos_m=[0, 0, 0.78], half_size_m=[0.24, 0.28, 0.005]))
    parts.append(("rounded-bowl", bowl, "enamel", contacts))
    # A genuine open spout, including an analytic swept circular tube.
    path = cad.Edge.make_three_point_arc((120, 300, 1060), (120, 210, 1220), (120, 100, 1160))
    profile = cad.Plane(origin=(120, 300, 1060), z_dir=path.tangent_at(0)) * (
        cad.Circle(18) - cad.Circle(14)
    )
    spout = cad.sweep(profile, path)
    spout_contacts = []
    for i in range(24):
        a, b = path.position_at(i / 24), path.position_at((i + 1) / 24)
        delta = b - a
        spout_contacts.append(
            dict(
                type="cylinder",
                pos_m=[v * 0.001 for v in (a + b) * 0.5],
                radius_m=0.018,
                half_length_m=delta.length * 0.0005,
                axis=list(delta.normalized()),
            )
        )
    parts.append(("curved-spout", spout, "steel", spout_contacts))
    parts.append(rod("tap-base", 22, 150, (120, 300, 995), material="steel", bevel=2))
    assembly.link("sink", None, [0, 0, 0], None, parts)
    pieces = [
        (
            name,
            solid.moved(cad.Location((270, 0, 0))),
            material,
            [
                {**contact, "pos_m": [contact["pos_m"][0] + 0.27, *contact["pos_m"][1:]]}
                for contact in contacts
            ],
        )
        for name, solid, material, contacts in [*door(540, 640, 0), *pull(110, -28)]
    ]
    assembly.link(
        "sink-door",
        "sink",
        [-0.27, -0.38, 0.46],
        dict(
            type="hinge",
            axis=[0, 0, -1],
            range=[0, 1.745329252],
            damping=0.5,
            frictionloss=0.08,
            armature=0.02,
        ),
        pieces,
    )
    assembly.link(
        "sink-tap",
        "sink",
        [0.19, 0.29, 1.12],
        dict(
            type="hinge",
            axis=[0, 0, 1],
            range=[0, 1.396263402],
            damping=0.2,
            frictionloss=0.02,
            armature=0.005,
        ),
        [
            rod("valve", 18, 24, (0, 0, 0), material="steel", bevel=2),
            rod("lever", 9, 100, (45, 0, 16), axis="x", material="steel", bevel=1),
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("folding", "cupboard", "sink"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assembly = materials(args.output, "cad-utility-" + args.kind)
    dict(folding=folding, cupboard=cupboard, sink=sink)[args.kind](assembly)
    assembly.finish(
        Path(__file__),
        "Editable rigid furniture and native independent joints. Authored density/friction; no liquid flow, fiber or robot manipulation qualification.",
        dict(kind=args.kind, units="m", editable_solids=True),
    )


if __name__ == "__main__":
    main()
