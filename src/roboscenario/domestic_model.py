"""Bedroom and living room recipes: original furniture and individually movable assets."""

from functools import cache
from xml.etree.ElementTree import SubElement

from .domestic_assets import build_prop
from .domestic_geometry import Builder


def item(id, name, kind, station, pos, half, color="clay", mass=0.25, **kw):
    return dict(
        id=id,
        name=name,
        kind=kind,
        station=station,
        pos=pos,
        half=half,
        color=color,
        mass=mass,
        **kw,
    )


ROOMS = {
    "living-room": {
        "name": "Oak & Ember",
        "seeds": (4101, 4111, 4127),
        "stations": {
            "lounge": "Sofa and lounge",
            "table": "Coffee table",
            "play": "Play area",
            "storage": "Toy storage",
            "media": "Media console",
            "reading": "Reading nook",
        },
        "views": {
            "overview": ("Room overview", (0, 0, 0.75), 8.1, -90, -36),
            "lounge": ("Sofa and lounge", (-0.45, 1.3, 0.65), 3.7, -85, -28),
            "play": ("Toys and play area", (-0.5, -0.9, 0.30), 3.6, -72, -43),
            "storage": ("Toy chest", (-1.86, 0.50, 0.37), 2.65, -58, -57),
            "media": ("Media console", (1.91, 0.45, 0.7), 3.0, -150, -22),
            "reading": ("Reading nook", (1.40, -1.5, 0.63), 2.9, -110, -28),
        },
        "view_stations": {
            "overview": ["lounge", "table", "play", "storage", "media", "reading"],
            "lounge": ["lounge", "table"],
            "play": ["play"],
            "storage": ["storage"],
            "media": ["media"],
            "reading": ["reading"],
        },
        "task": "Pick up the six toys, then choose Put in toy chest. The lid opens if needed. You can also place toys by hand.",
        "props": [
            item(
                "toy-car",
                "Red wooden toy car",
                "toy-car",
                "play",
                (-0.91, -1.08, 0.008),
                (0.15, 0.09, 0.08),
                "red",
                0.22,
                toy=True,
            ),
            item(
                "toy-train",
                "Wooden toy train",
                "toy-train",
                "play",
                (-0.27, -1.39, 0.008),
                (0.17, 0.09, 0.09),
                "sage",
                0.26,
                toy=True,
                yaw=0,
            ),
            item(
                "teddy",
                "Teddy bear",
                "teddy",
                "play",
                (-1.30, -0.48, 0.008),
                (0.13, 0.10, 0.18),
                "fur",
                0.24,
                toy=True,
            ),
            item(
                "play-ball",
                "Striped play ball",
                "ball",
                "play",
                (0.02, -0.68, 0.008),
                (0.085, 0.085, 0.085),
                "blue",
                0.13,
                toy=True,
            ),
            item(
                "robot-toy",
                "Tin robot toy",
                "toy-robot",
                "play",
                (-0.62, -0.58, 0.008),
                (0.11, 0.07, 0.15),
                "yellow",
                0.20,
                toy=True,
            ),
            item(
                "building-block",
                "Wooden building block",
                "block",
                "play",
                (0.42, -1.2, 0.008),
                (0.065, 0.065, 0.065),
                "clay",
                0.15,
                toy=True,
            ),
            item(
                "sofa-cushion-sage",
                "Sage sofa cushion",
                "cushion",
                "lounge",
                (-0.95, 1.45, 0.497),
                (0.23, 0.21, 0.075),
                "sage",
                0.3,
            ),
            item(
                "sofa-cushion-clay",
                "Clay sofa cushion",
                "cushion",
                "lounge",
                (0.40, 1.45, 0.497),
                (0.23, 0.21, 0.075),
                "clay",
                0.3,
            ),
            item(
                "story-book",
                "Illustrated story book",
                "book",
                "table",
                (-0.39, 0.04, 0.451),
                (0.10, 0.14, 0.023),
                "navy",
                0.24,
            ),
            item(
                "magazine",
                "Design magazine",
                "magazine",
                "table",
                (0.06, 0.02, 0.451),
                (0.105, 0.14, 0.012),
                "clay",
                0.12,
                yaw=-8,
            ),
            item(
                "remote",
                "TV remote",
                "remote",
                "table",
                (0.35, 0.03, 0.451),
                (0.027, 0.085, 0.012),
                "black",
                0.10,
            ),
            item(
                "living-mug",
                "Ceramic tea mug",
                "mug",
                "table",
                (-0.12, 0.28, 0.451),
                (0.07, 0.055, 0.055),
                "sage",
                0.20,
            ),
            item(
                "reading-book",
                "Reading nook book",
                "book",
                "reading",
                (1.68, -1.08, 0.621),
                (0.09, 0.125, 0.021),
                "sage",
                0.22,
            ),
            item(
                "reading-lamp",
                "Reading lamp",
                "lamp",
                "reading",
                (1.74, -0.73, 0.621),
                (0.13, 0.13, 0.22),
                "cream",
                0.55,
                switch=True,
            ),
            item(
                "storage-book",
                "Stored puzzle book",
                "book",
                "storage",
                (-1.86, 0.74, 0.119),
                (0.095, 0.13, 0.022),
                "yellow",
                0.19,
                gate="toy-chest",
            ),
            item(
                "woven-basket",
                "Woven storage basket",
                "basket",
                "reading",
                (0.56, -1.69, 0.005),
                (0.22, 0.17, 0.13),
                "oak",
                0.6,
            ),
            item(
                "media-game",
                "Board game box",
                "book",
                "media",
                (1.95, 0.43, 0.118),
                (0.13, 0.16, 0.03),
                "red",
                0.4,
                gate="media-door-left",
            ),
        ],
    },
    "bedroom": {
        "name": "Willow & Linen",
        "seeds": (5101, 5113, 5129),
        "stations": {
            "bed": "Bed and linens",
            "bedside": "Bedside tables",
            "wardrobe": "Wardrobe",
            "dresser": "Dresser",
            "desk": "Writing desk",
            "floor": "Floor and basket",
        },
        "views": {
            "overview": ("Room overview", (0, 0, 0.75), 8.1, -90, -36),
            "bed": ("Bed and linens", (-0.82, 0.94, 0.65), 3.9, -88, -37),
            "bedside": ("Bedside tables", (-0.85, 1.61, 0.74), 3.9, -92, -22),
            "wardrobe": ("Wardrobe", (1.70, 1.65, 1.12), 3.3, -105, -17),
            "dresser": ("Dresser", (1.70, -0.20, 0.68), 2.9, -130, -26),
            "desk": ("Writing desk", (-1.66, -1.34, 0.78), 3.0, -45, -30),
        },
        "view_stations": {
            "overview": ["bed", "bedside", "wardrobe", "dresser", "desk", "floor"],
            "bed": ["bed", "floor"],
            "bedside": ["bedside"],
            "wardrobe": ["wardrobe"],
            "dresser": ["dresser"],
            "desk": ["desk"],
        },
        "task": "Pick up the loose items, return books to storage and put the rigid folded linens in the wardrobe.",
        "props": [
            item(
                "pillow-cream",
                "Cream bed pillow",
                "pillow",
                "bed",
                (-1.20, 1.51, 0.596),
                (0.28, 0.21, 0.075),
                "cream",
                0.32,
            ),
            item(
                "pillow-sage",
                "Sage bed pillow",
                "pillow",
                "bed",
                (-0.44, 1.51, 0.596),
                (0.28, 0.21, 0.075),
                "sage",
                0.32,
            ),
            item(
                "folded-throw",
                "Folded bed throw",
                "folded-linen",
                "bed",
                (-0.82, 0.23, 0.596),
                (0.46, 0.24, 0.047),
                "clay",
                0.5,
            ),
            item(
                "bedside-book",
                "Bedside novel",
                "book",
                "bedside",
                (-1.91, 1.44, 0.607),
                (0.085, 0.12, 0.023),
                "navy",
                0.24,
            ),
            item(
                "bedside-lamp",
                "Bedside lamp",
                "lamp",
                "bedside",
                (-1.94, 1.80, 0.607),
                (0.13, 0.13, 0.22),
                "cream",
                0.55,
                switch=True,
            ),
            item(
                "alarm-clock",
                "Wooden alarm clock",
                "clock",
                "bedside",
                (0.40, 1.83, 0.607),
                (0.085, 0.032, 0.055),
                "oak",
                0.22,
            ),
            item(
                "bedroom-phone",
                "Phone",
                "phone",
                "bedside",
                (0.40, 1.48, 0.607),
                (0.034, 0.072, 0.008),
                "black",
                0.14,
            ),
            item(
                "wardrobe-linen",
                "Folded wardrobe linen",
                "folded-linen",
                "wardrobe",
                (1.22, 1.75, 1.035),
                (0.16, 0.17, 0.04),
                "cream",
                0.3,
                gate="wardrobe-left",
            ),
            item(
                "wardrobe-jumper",
                "Folded sage jumper",
                "folded-linen",
                "wardrobe",
                (1.22, 1.75, 1.695),
                (0.16, 0.17, 0.04),
                "sage",
                0.3,
                gate="wardrobe-left",
            ),
            item(
                "dresser-book",
                "Dresser journal",
                "book",
                "dresser",
                (1.60, -0.22, 0.867),
                (0.095, 0.13, 0.022),
                "clay",
                0.24,
            ),
            item(
                "dresser-tray",
                "Wooden catchall tray",
                "tray",
                "dresser",
                (1.99, -0.23, 0.867),
                (0.13, 0.095, 0.018),
                "oak",
                0.2,
            ),
            item(
                "drawer-notebook",
                "Stored notebook",
                "book",
                "dresser",
                (1.74, -0.23, 0.635),
                (0.09, 0.12, 0.016),
                "sage",
                0.17,
                gate="dresser-top",
            ),
            item(
                "desk-book",
                "Writing desk book",
                "book",
                "desk",
                (-1.75, -1.29, 0.768),
                (0.10, 0.14, 0.022),
                "sage",
                0.25,
            ),
            item(
                "desk-mug",
                "Desk mug",
                "mug",
                "desk",
                (-1.54, -1.66, 0.768),
                (0.07, 0.055, 0.055),
                "clay",
                0.20,
            ),
            item(
                "desk-lamp",
                "Desk lamp",
                "lamp",
                "desk",
                (-1.90, -0.95, 0.768),
                (0.13, 0.13, 0.22),
                "cream",
                0.55,
                switch=True,
            ),
            item(
                "slippers",
                "Soft bedroom slippers",
                "slippers",
                "floor",
                (-0.32, -0.63, 0.005),
                (0.10, 0.11, 0.035),
                "linen",
                0.19,
            ),
            item(
                "desk-chair",
                "Oak desk chair",
                "chair",
                "desk",
                (-0.77, -1.40, 0.005),
                (0.28, 0.30, 0.48),
                "oak",
                3.0,
                yaw=-90,
            ),
            item(
                "bedroom-basket",
                "Linen basket",
                "basket",
                "floor",
                (0.55, -1.52, 0.005),
                (0.25, 0.19, 0.15),
                "oak",
                0.65,
            ),
        ],
    },
}


def cabinet(b, fixtures, id, name, station, pos, size, drawers=0, door=False, yaw=0):
    x, y, h = size[0] / 2, size[1] / 2, size[2]
    body = b.body(id, pos, yaw=yaw)
    b.box(body, id + "_back", (0, y - 0.016, h / 2), (x, 0.016, h / 2), "oak")
    for sign in (-1, 1):
        b.box(body, id + f"_side_{sign}", (sign * (x - 0.015), 0, h / 2), (0.015, y, h / 2), "oak")
        for end in (-1, 1):
            b.box(
                body,
                id + f"_foot_{sign}_{end}",
                (sign * (x - 0.06), end * (y - 0.06), 0.035),
                (0.028, 0.028, 0.035),
                "walnut",
            )
    b.soft(body, id + "_top", (0, 0, h - 0.02), (x + 0.015, y + 0.015, 0.02), "oak")
    b.box(body, id + "_bottom", (0, 0, 0.09), (x - 0.03, y - 0.025, 0.015), "oak")
    fixtures.append(dict(id=id, name=name, view=station, joint=None, body=id))
    if drawers:
        unit = (h - 0.15) / drawers
        for i in range(drawers):
            key = (
                id
                + "-"
                + ("top" if i == drawers - 1 else "middle" if i == 1 and drawers == 3 else "bottom")
            )
            z = 0.12 + unit * (i + 0.5)
            moving = b.body(key, (0, 0, z), parent=body)
            SubElement(
                moving,
                "joint",
                name=key + "_joint",
                type="slide",
                axis="0 -1 0",
                range=f"0 {min(0.38, y * 1.4)}",
                damping="6",
                frictionloss=".4",
                armature=".25",
            )
            SubElement(moving, "inertial", pos="0 0 0", mass="1.3", diaginertia=".04 .04 .04")
            b.box(
                moving,
                key + "_front",
                (0, -y - 0.019, 0),
                (x - 0.025, 0.019, unit / 2 - 0.012),
                "sage",
            )
            b.box(
                moving,
                key + "_inset",
                (0, -y - 0.04, 0),
                (x - 0.065, 0.004, unit / 2 - 0.05),
                "sage",
                physical=False,
            )
            b.rod(
                moving,
                key + "_handle",
                (-0.075, -y - 0.105, 0),
                (0.075, -y - 0.105, 0),
                0.009,
                "gold",
            )
            for sign in (-1, 1):
                b.rod(
                    moving,
                    key + f"_handle_mount_{sign}",
                    (sign * 0.065, -y - 0.038, 0),
                    (sign * 0.065, -y - 0.105, 0),
                    0.007,
                    "gold",
                )
            b.box(
                moving,
                key + "_base",
                (0, 0, -unit / 2 + 0.022),
                (x - 0.046, y - 0.03, 0.012),
                "oak",
            )
            for sign in (-1, 1):
                b.box(
                    moving,
                    key + f"_wall_{sign}",
                    (sign * (x - 0.055), 0, 0),
                    (0.009, y - 0.03, unit / 2 - 0.026),
                    "oak",
                )
            b.box(
                moving, key + "_rear", (0, y - 0.04, 0), (x - 0.055, 0.01, unit / 2 - 0.026), "oak"
            )
            fixtures.append(
                dict(
                    id=key,
                    name=name + " · " + key.rsplit("-", 1)[1] + " drawer",
                    view=station,
                    joint=key + "_joint",
                    body=key,
                    handle=key + "_handle",
                )
            )
    if door:
        split = x > 0.5
        for side in (-1, 1) if split else (-1,):
            key = id + "-door" + (("-left" if side < 0 else "-right") if split else "")
            width = x if split else 2 * x
            center = -side * width / 2
            moving = b.body(key, (side * x, -y - 0.035, h / 2 + 0.03), parent=body)
            SubElement(
                moving,
                "joint",
                name=key + "_joint",
                axis=f"0 0 {side}",
                range="0 105",
                damping=".8",
                frictionloss=".08",
                armature=".04",
            )
            SubElement(
                moving, "inertial", pos=f"{center} 0 0", mass="1.0", diaginertia=".05 .08 .05"
            )
            b.box(
                moving,
                key + "_panel",
                (center, 0, 0),
                (width / 2 - 0.014, 0.018, h / 2 - 0.055),
                "sage",
            )
            b.box(
                moving,
                key + "_inset",
                (center, -0.022, 0),
                (width / 2 - 0.055, 0.005, h / 2 - 0.11),
                "sage",
                physical=False,
            )
            pull = -side * (width - 0.075)
            b.rod(
                moving, key + "_handle", (pull, -0.085, -0.06), (pull, -0.085, 0.06), 0.01, "gold"
            )
            for sign in (-1, 1):
                b.rod(
                    moving,
                    key + f"_handle_mount_{sign}",
                    (pull, -0.018, sign * 0.05),
                    (pull, -0.085, sign * 0.05),
                    0.007,
                    "gold",
                )
            fixtures.append(
                dict(
                    id=key,
                    name=name + (" left" if side < 0 else " right") + " door",
                    view=station,
                    joint=key + "_joint",
                    body=key,
                    handle=key + "_handle",
                )
            )
    return body


def rug(b, name, pos, size):
    body = b.body(name, pos)
    SubElement(body, "inertial", pos="0 0 0", mass=".01", diaginertia=".001 .001 .001")
    b.soft(
        body, name + "_weave", (0, 0, 0.003), (*size, 0.003), "linen", physical=False, fabric=True
    )
    for i in range(13):
        b.rod(
            body,
            name + f"_stripe_{i}",
            (-size[0] * 0.95, -size[1] + 0.08 + i * size[1] * 0.15, 0.007),
            (size[0] * 0.95, -size[1] + 0.08 + i * size[1] * 0.15, 0.007),
            0.006,
            "clay",
            physical=False,
        )
    for sign in (-1, 1):
        for i in range(24):
            b.rod(
                body,
                name + f"_tassel_{sign}_{i}",
                (-size[0] + 0.04 + i * size[0] / 12, sign * size[1], 0.007),
                (-size[0] + 0.04 + i * size[0] / 12, sign * (size[1] + 0.05), 0.007),
                0.002,
                "cream",
                physical=False,
            )


def bedroom(b, fixtures):
    bed = b.body("bed", (-0.82, 1.02, 0))
    for x in (-0.70, 0.70):
        for y in (-0.95, 0.95):
            b.box(bed, f"bed_foot_{x}_{y}", (x, y, 0.13), (0.045, 0.045, 0.13), "walnut")
    b.soft(bed, "bed_frame", (0, 0, 0.30), (0.85, 1.08, 0.10), "oak")
    b.soft(bed, "bed_headboard", (0, 1.08, 0.82), (0.88, 0.065, 0.51), "linen", fabric=True)
    for x in (-0.63, -0.21, 0.21, 0.63):
        b.rod(
            bed,
            f"headboard_seam_{x}",
            (x, 1.012, 0.46),
            (x, 1.012, 1.18),
            0.0025,
            "cream",
            physical=False,
        )
    b.soft(bed, "bed_mattress", (0, -0.02, 0.49), (0.80, 1.025, 0.10), "white", fabric=True)
    b.soft(bed, "bed_duvet", (0, -0.20, 0.575), (0.80, 0.80, 0.018), "linen", fabric=True)
    for i in range(8):
        b.rod(
            bed,
            f"duvet_quilting_{i}",
            (-0.76, -0.9 + i * 0.21, 0.595),
            (0.76, -0.9 + i * 0.21, 0.595),
            0.0018,
            "cream",
            physical=False,
        )
    fixtures.append(dict(id="bed", name="Upholstered oak bed", view="bed", joint=None, body="bed"))
    cabinet(
        b,
        fixtures,
        "nightstand-left",
        "Left bedside table",
        "bedside",
        (-1.93, 1.65, 0),
        (0.53, 0.57, 0.61),
        drawers=2,
    )
    cabinet(
        b,
        fixtures,
        "nightstand-right",
        "Right bedside table",
        "bedside",
        (0.40, 1.65, 0),
        (0.53, 0.57, 0.61),
        drawers=2,
    )
    wardrobe = b.body("wardrobe", (1.47, 1.78, 0))
    for s in (-1, 1):
        b.box(wardrobe, f"wardrobe_side_{s}", (s * 0.51, 0, 1.13), (0.025, 0.39, 1.13), "oak")
        b.box(wardrobe, f"wardrobe_end_{s}", (0, 0, 1.13 + s * 1.10), (0.51, 0.39, 0.025), "oak")
    b.box(wardrobe, "wardrobe_back", (0, 0.37, 1.13), (0.49, 0.02, 1.10), "oak")
    for z in (0.16, 1.02, 1.68):
        b.box(wardrobe, f"wardrobe_shelf_{z}", (0, 0, z), (0.485, 0.36, 0.015), "oak")
    for side, s in (("left", -1), ("right", 1)):
        key = "wardrobe-" + side
        leaf = b.body(key, (s * 0.535, -0.43, 1.14), parent=wardrobe)
        SubElement(
            leaf,
            "joint",
            name=key + "_joint",
            axis=f"0 0 {s}",
            range="0 105",
            damping="1.3",
            frictionloss=".1",
            armature=".06",
        )
        SubElement(leaf, "inertial", pos=f"{-s * 0.26} 0 0", mass="2.8", diaginertia="1 .2 1")
        b.box(leaf, key + "_panel", (-s * 0.266, 0, 0), (0.252, 0.022, 1.075), "sage")
        for z in (-0.55, 0.55):
            b.box(
                leaf,
                key + f"_inset_{z}",
                (-s * 0.266, -0.028, z),
                (0.19, 0.005, 0.45),
                "sage",
                physical=False,
            )
        b.rod(
            leaf,
            key + "_pull",
            (-s * 0.46, -0.095, -0.10),
            (-s * 0.46, -0.095, 0.10),
            0.011,
            "gold",
        )
        for sign in (-1, 1):
            b.rod(
                leaf,
                key + f"_pull_mount_{sign}",
                (-s * 0.46, -0.022, sign * 0.085),
                (-s * 0.46, -0.095, sign * 0.085),
                0.008,
                "gold",
            )
        fixtures.append(
            dict(
                id=key,
                name="Wardrobe · " + side + " door",
                view="wardrobe",
                joint=key + "_joint",
                body=key,
                handle=key + "_pull",
            )
        )
    fixtures.append(
        dict(id="wardrobe", name="Oak wardrobe", view="wardrobe", joint=None, body="wardrobe")
    )
    cabinet(
        b,
        fixtures,
        "dresser",
        "Dresser",
        "dresser",
        (1.78, -0.24, 0),
        (1.02, 0.65, 0.87),
        drawers=3,
    )
    desk = b.body("desk", (-1.72, -1.35, 0))
    b.soft(desk, "desk_top", (0, 0, 0.745), (0.51, 0.65, 0.022), "oak")
    for x in (-0.43, 0.43):
        for y in (-0.56, 0.56):
            b.box(desk, f"desk_leg_{x}_{y}", (x, y, 0.36), (0.027, 0.027, 0.36), "oak")
    b.rod(desk, "desk_crossbar", (-0.43, 0.56, 0.25), (0.43, 0.56, 0.25), 0.018, "oak")
    fixtures.append(dict(id="desk", name="Oak writing desk", view="desk", joint=None, body="desk"))
    rug(b, "bedroom_rug", (-0.5, -0.20, 0), (1.12, 1.07))


def living(b, fixtures):
    sofa = b.body("sofa", (-0.28, 1.61, 0))
    for x in (-1.13, 1.13):
        for y in (-0.31, 0.31):
            b.box(sofa, f"sofa_foot_{x}_{y}", (x, y, 0.09), (0.04, 0.04, 0.09), "walnut")
    b.soft(sofa, "sofa_base", (0, 0, 0.25), (1.24, 0.46, 0.11), "linen", fabric=True)
    b.soft(sofa, "sofa_back", (0, 0.39, 0.65), (1.24, 0.12, 0.35), "linen", fabric=True)
    for x in (-1.17, 1.17):
        b.soft(sofa, f"sofa_arm_{x}", (x, -0.03, 0.48), (0.12, 0.47, 0.24), "linen", fabric=True)
    for i, x in enumerate((-0.73, 0, 0.73)):
        b.soft(sofa, f"sofa_seat_{i}", (x, -0.04, 0.425), (0.35, 0.37, 0.07), "cream", fabric=True)
        for y in (-0.39, 0.30):
            b.rod(
                sofa,
                f"sofa_piping_{i}_{y}",
                (x - 0.29, y, 0.442),
                (x + 0.29, y, 0.442),
                0.003,
                "linen",
                physical=False,
            )
    fixtures.append(
        dict(id="sofa", name="Three-seat linen sofa", view="lounge", joint=None, body="sofa")
    )
    table = b.body("coffee-table", (-0.04, 0.13, 0))
    b.soft(table, "coffee_table_top", (0, 0, 0.43), (0.67, 0.39, 0.02), "walnut", exponent=0.24)
    for x in (-0.51, 0.51):
        for y in (-0.26, 0.26):
            b.rod(
                table, f"coffee_leg_{x}_{y}", (x, y, 0.03), (x * 0.93, y * 0.93, 0.41), 0.025, "oak"
            )
    b.soft(table, "coffee_table_shelf", (0, 0, 0.17), (0.54, 0.29, 0.012), "oak")
    fixtures.append(
        dict(
            id="coffee-table",
            name="Walnut coffee table",
            view="lounge",
            joint=None,
            body="coffee-table",
        )
    )
    chest = b.body("toy-chest", (-1.86, 0.50, 0))
    x, y, h = 0.48, 0.40, 0.52
    b.box(chest, "toy_chest_floor", (0, 0, 0.09), (x, y, 0.022), "oak")
    for s in (-1, 1):
        b.box(chest, f"toy_chest_side_{s}", (s * x, 0, 0.30), (0.02, y, 0.21), "oak")
        b.box(chest, f"toy_chest_end_{s}", (0, s * y, 0.30), (x, 0.02, 0.21), "oak")
    for z in (0.16, 0.30, 0.44):
        b.box(
            chest,
            f"toy_chest_front_line_{z}",
            (0, -y - 0.021, z),
            (x - 0.035, 0.001, 0.003),
            "walnut",
            physical=False,
        )
    lid = b.body("toy-lid", (0, y, h + 0.025), parent=chest)
    SubElement(
        lid,
        "joint",
        name="toy-chest_joint",
        axis="-1 0 0",
        range="0 105",
        damping="1",
        frictionloss=".10",
        armature=".05",
    )
    SubElement(lid, "inertial", pos=f"0 {-y} 0", mass="1.4", diaginertia=".12 .08 .12")
    b.soft(lid, "toy_chest_lid", (0, -y, 0), (x + 0.025, y + 0.025, 0.025), "oak")
    b.rod(
        lid,
        "toy_chest_handle",
        (-0.085, -y, 0.075),
        (0.085, -y, 0.075),
        0.012,
        "gold",
    )
    for sign in (-1, 1):
        b.rod(
            lid,
            f"toy_chest_handle_mount_{sign}",
            (sign * 0.07, -y, 0.025),
            (sign * 0.07, -y, 0.075),
            0.008,
            "gold",
        )
    fixtures.append(
        dict(
            id="toy-chest",
            name="Toy chest lid",
            view="storage",
            joint="toy-chest_joint",
            body="toy-lid",
            handle="toy_chest_handle",
            grasp_normal=[0, 0, 1],
            target=True,
        )
    )
    cabinet(
        b,
        fixtures,
        "media",
        "Media console",
        "media",
        (2.05, 0.15, 0),
        (1.25, 0.55, 0.62),
        door=True,
        yaw=-90,
    )
    tv = b.body("television", (2.02, 0.15, 0.64), yaw=-90)
    b.soft(tv, "tv_frame", (0, 0.13, 0.43), (0.58, 0.035, 0.34), "black")
    SubElement(b.assets, "material", name="tv_screen_material", rgba=".07 .11 .14 1")
    SubElement(
        b.assets, "material", name="tv_power_led_material", rgba=".6 .035 .02 1", emission=".18"
    )
    b.box(
        tv, "tv_screen", (0, 0.092, 0.43), (0.54, 0.002, 0.30), "tv_screen_material", physical=False
    )
    # Native color bars give the powered display a visible, authored test signal.
    for i, rgb in enumerate(
        (".65 .65 .65", ".65 .65 0", "0 .65 .65", "0 .65 0", ".65 0 .65", ".65 0 0", "0 0 .65")
    ):
        material = f"tv_bar_material_{i}"
        SubElement(b.assets, "material", name=material, rgba=rgb + " 0", emission="0")
        b.box(
            tv,
            f"tv_test_bar_{i}",
            (-0.45 + i * 0.15, 0.088, 0.47),
            (0.074, 0.0005, 0.245),
            material,
            physical=False,
        )
    b.geom(
        tv,
        "tv_power_led",
        "sphere",
        (0.005,),
        (0.49, 0.086, 0.115),
        "tv_power_led_material",
        physical=False,
    )
    SubElement(
        tv,
        "light",
        name="tv_light",
        pos="0 .06 .43",
        dir="0 -1 0",
        diffuse=".07 .10 .13",
        cutoff="70",
        castshadow="false",
        active="false",
    )
    for s in (-1, 1):
        b.rod(tv, f"tv_stand_{s}", (s * 0.36, 0.14, 0.12), (s * 0.43, -0.03, 0.015), 0.015, "metal")
    fixtures.append(
        dict(
            id="television",
            name="Television",
            view="media",
            joint=None,
            body="television",
            switch="screen",
            open_label="Turn on",
            close_label="Turn off",
        )
    )
    chair = b.body("armchair", (1.39, -1.63, 0), yaw=-22)
    b.soft(chair, "chair_base", (0, 0, 0.28), (0.37, 0.36, 0.14), "sage", fabric=True)
    b.soft(chair, "chair_seat", (0, -0.015, 0.445), (0.31, 0.29, 0.055), "cream", fabric=True)
    b.soft(chair, "chair_back", (0, 0.30, 0.70), (0.37, 0.09, 0.32), "sage", fabric=True)
    for s in (-1, 1):
        b.soft(
            chair, f"chair_arm_{s}", (s * 0.34, 0, 0.53), (0.065, 0.35, 0.16), "sage", fabric=True
        )
        for e in (-1, 1):
            b.box(
                chair,
                f"chair_leg_{s}_{e}",
                (s * 0.27, e * 0.26, 0.10),
                (0.025, 0.025, 0.10),
                "walnut",
            )
    fixtures.append(
        dict(
            id="armchair", name="Sage reading armchair", view="reading", joint=None, body="armchair"
        )
    )
    side = b.body("reading-table", (1.75, -0.91, 0))
    b.geom(side, "reading_table_top", "cylinder", (0.30, 0.018), (0, 0, 0.60), "oak")
    for x, y in ((-0.18, -0.12), (0.18, -0.12), (0, 0.20)):
        b.rod(
            side,
            f"reading_table_leg_{x}_{y}",
            (x, y, 0.02),
            (x * 0.8, y * 0.8, 0.59),
            0.022,
            "walnut",
        )
    fixtures.append(
        dict(
            id="reading-table",
            name="Round reading table",
            view="reading",
            joint=None,
            body="reading-table",
        )
    )
    rug(b, "living_rug", (-0.30, -0.63, 0), (1.35, 1.20))


@cache
def build(kind):
    if kind not in ROOMS:
        raise ValueError("Choose bedroom or living-room")
    spec = ROOMS[kind]
    b = Builder(kind)
    b.room()
    fixtures = []
    (bedroom if kind == "bedroom" else living)(b, fixtures)
    for prop in spec["props"]:
        build_prop(b, prop)
    for name, (_, target, distance, azimuth, elevation) in spec["views"].items():
        b.camera(name, target, distance, azimuth, elevation)
    return b.xml(), fixtures
