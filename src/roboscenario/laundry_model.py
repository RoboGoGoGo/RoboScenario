"""Original rigid-body model for the Linen & Clay transfer room."""

from math import cos, pi, sin, tan
from xml.etree.ElementTree import Element, SubElement, tostring

NAME = "Linen & Clay"
SEEDS = (3101, 3109, 3119)
DOOR_LIMIT_DEG = 105.0
WASHER_X, FRONT_Y, DRUM_Z = -0.66, 0.61, 0.65
BASKET_X, BASKET_Y, BASKET_FLOOR_Z = 0.48, -0.28, 0.42
BASKET_HALF_X, BASKET_HALF_Y = 0.213, 0.162
ITEM_HALF = (0.043, 0.038, 0.031)
VIEWS = {
    "overview": "Room overview",
    "transfer": "Washer and basket",
    "storage": "Storage and sink",
    "folding": "Folding station",
    "supplies": "Supply shelf",
    "cupboard": "Inside wall cupboard",
}
ACTIONS = (
    "open",
    "close",
    "transfer",
    "reset",
    "dryer-open",
    "dryer-close",
    "storage-open",
    "storage-close",
)


def numbers(values):
    return " ".join(f"{float(value):.8g}" for value in values)


def geom(parent, name, kind, pos, size, material, *, physical=True, visual=True, **extra):
    return SubElement(
        parent,
        "geom",
        name=name,
        type=kind,
        pos=numbers(pos),
        size=numbers(size),
        material=material,
        group="0" if visual else "3",
        **({} if physical else {"contype": "0", "conaffinity": "0", "mass": "0"}),
        **extra,
    )


def box(parent, name, pos, half, material, **extra):
    return geom(parent, name, "box", pos, half, material, **extra)


def ring(body, name, center, inner, outer, half_depth, material, *, physical=True, count=24):
    """Tangential boxes make a real circular aperture, not a solid cylinder."""
    radius = (outer + inner) / 2
    thickness = (outer - inner) / 2
    for i in range(count):
        angle = i * 2 * pi / count
        point = (center[0] + radius * cos(angle), center[1], center[2] + radius * sin(angle))
        box(
            body,
            f"{name}_{i}",
            point,
            (thickness, half_depth, outer * tan(pi / count)),
            material,
            physical=physical,
            euler=f"0 {-angle * 180 / pi:.8f} 0",
        )


def fixed(world, name, xyz=(0, 0, 0)):
    return SubElement(world, "body", name=name, pos=numbers(xyz))


def model_xml():
    root = Element("mujoco", model="linen_and_clay")
    SubElement(root, "compiler", angle="degree")
    SubElement(root, "option", timestep="0.002", integrator="implicitfast", iterations="70")
    visual = SubElement(root, "visual")
    SubElement(visual, "global", offwidth="1280", offheight="800")
    SubElement(visual, "quality", shadowsize="2048", offsamples="4")
    SubElement(
        visual, "headlight", ambient=".34 .34 .34", diffuse=".55 .54 .51", specular=".16 .16 .16"
    )
    SubElement(visual, "rgba", haze="0.14 0.20 0.24 1")
    defaults = SubElement(root, "default")
    SubElement(defaults, "geom", friction="0.9 0.018 0.003", solref="0.012 1")
    assets = SubElement(root, "asset")
    SubElement(
        assets,
        "texture",
        type="skybox",
        builtin="gradient",
        rgb1=".77 .84 .85",
        rgb2=".40 .49 .52",
        width="128",
        height="768",
    )
    SubElement(
        assets,
        "texture",
        name="maple_tiles",
        type="2d",
        builtin="checker",
        rgb1="0.66 0.68 0.63",
        rgb2="0.73 0.74 0.68",
        width="64",
        height="64",
    )
    SubElement(
        assets,
        "material",
        name="floor",
        texture="maple_tiles",
        texrepeat="5 5",
        texuniform="true",
        reflectance="0.0",
    )
    for name, rgb, gloss in (
        ("plaster", "0.79 0.81 0.75 1", ".05"),
        ("blue", "0.20 0.38 0.41 1", ".19"),
        ("blue_light", ".36 .56 .57 1", ".16"),
        ("linen", ".70 .56 .40 1", ".05"),
        ("cream", "0.91 0.88 0.80 1", ".11"),
        ("enamel", "0.83 0.89 0.88 1", ".32"),
        ("metal", "0.46 0.53 0.56 1", ".42"),
        ("drum", "0.24 0.31 0.34 1", ".25"),
        ("rubber", "0.11 0.16 0.18 1", ".08"),
        ("glass", "0.41 0.61 0.66 .35", ".54"),
        ("reed", "0.67 0.42 0.25 1", ".10"),
        ("reed_light", "0.80 0.60 0.39 1", ".13"),
        ("coral", "0.90 0.36 0.23 1", ".16"),
        ("window", "0.51 0.68 0.72 1", ".31"),
        ("light", "0.63 0.88 0.70 1", ".10"),
    ):
        SubElement(assets, "material", name=name, rgba=rgb, shininess=gloss)
    world = SubElement(root, "worldbody")
    SubElement(world, "light", pos="-2 -1.8 3.7", dir=".3 .3 -1", diffuse=".70 .67 .61")
    SubElement(world, "light", pos="1.6 .9 2.4", dir="-.3 -.2 -1", diffuse=".39 .44 .49")
    SubElement(
        world,
        "camera",
        name="overview",
        pos="3.35 -4.6 3.2",
        xyaxes="0.81 0.587 0 -0.232 0.320 0.919",
        fovy="40",
    )
    SubElement(
        world,
        "camera",
        name="transfer",
        pos="1.3 -2.65 1.82",
        xyaxes="0.872 0.490 0 -0.148 0.264 0.953",
        fovy="41",
    )
    box(world, "room_floor", (0, 0, -0.045), (2.05, 1.7, 0.045), "floor")
    box(world, "left_wall", (-2.05, 0, 1.31), (0.035, 1.7, 1.31), "plaster")
    box(world, "rear_wall", (0, 1.70, 1.31), (2.05, 0.038, 1.31), "plaster")
    box(world, "rear_trim", (0, 1.644, 0.075), (2.05, 0.018, 0.075), "cream")
    box(world, "left_trim", (-2.00, 0, 0.075), (0.017, 1.69, 0.075), "cream")
    box(world, "window_surround", (0.10, 1.645, 1.82), (0.59, 0.042, 0.45), "cream")
    box(world, "window_panel", (0.10, 1.594, 1.82), (0.53, 0.016, 0.37), "window")
    for i, x in enumerate((-0.16, 0.10, 0.36)):
        box(world, f"window_mullion_{i}", (x, 1.573, 1.82), (0.016, 0.018, 0.38), "cream")
    box(world, "window_rail", (0.10, 1.57, 1.82), (0.53, 0.018, 0.021), "cream")
    box(world, "window_sill", (0.10, 1.58, 1.42), (0.62, 0.085, 0.035), "cream")
    box(world, "folding_cabinet", (1.28, 1.26, 0.43), (0.53, 0.33, 0.43), "blue")
    box(world, "folding_worktop", (1.28, 1.25, 0.885), (0.57, 0.37, 0.025), "cream")
    for i, z in enumerate((0.28, 0.54, 0.74)):
        box(world, f"cabinet_front_{i}", (1.28, 0.919, z), (0.49, 0.013, 0.105), "blue")
        box(world, f"cabinet_pull_{i}", (1.28, 0.883, z), (0.092, 0.028, 0.014), "metal")
    for i, material in enumerate(("cream", "blue", "cream")):
        box(
            world,
            f"folded_linen_dressing_{i}",
            (1.39, 1.22, 0.943 + 0.044 * i),
            (0.18 - 0.012 * i, 0.12, 0.022),
            material,
        )
    SubElement(
        world,
        "camera",
        name="storage",
        pos="1 -2 2.2",
        xyaxes=".88 .475 0 -.19 .352 .917",
        fovy="42",
    )
    SubElement(
        world,
        "camera",
        name="folding",
        pos="3 -1.7 1.95",
        xyaxes=".91 .415 0 -.13 .285 .949",
        fovy="43",
    )

    washer = fixed(world, "washer")
    box(washer, "washer_plinth", (WASHER_X, 0.99, 0.072), (0.40, 0.40, 0.072), "rubber")
    box(washer, "washer_base", (WASHER_X, 1, 0.19), (0.395, 0.377, 0.07), "enamel")
    box(washer, "washer_top", (WASHER_X, 1, 1.04), (0.40, 0.39, 0.10), "enamel")
    for i, x in enumerate((WASHER_X - 0.358, WASHER_X + 0.358)):
        box(washer, f"washer_side_{i}", (x, 1, 0.60), (0.042, 0.378, 0.39), "enamel")
    box(washer, "washer_back", (WASHER_X, 1.35, 0.61), (0.35, 0.04, 0.36), "enamel")
    box(washer, "washer_control_panel", (WASHER_X, 0.607, 1.016), (0.37, 0.026, 0.073), "cream")
    box(washer, "washer_status", (WASHER_X + 0.135, 0.568, 1.021), (0.093, 0.007, 0.026), "rubber")
    box(
        washer,
        "washer_status_light",
        (WASHER_X + 0.109, 0.560, 1.021),
        (0.021, 0.004, 0.009),
        "light",
    )
    geom(
        washer,
        "washer_dial",
        "cylinder",
        (WASHER_X - 0.23, 0.560, 1.017),
        (0.051, 0.023),
        "metal",
        euler="90 0 0",
    )
    ring(washer, "washer_aperture", (WASHER_X, FRONT_Y, DRUM_Z), 0.268, 0.364, 0.021, "enamel")
    ring(
        washer, "washer_gasket", (WASHER_X, FRONT_Y + 0.031, DRUM_Z), 0.257, 0.285, 0.022, "rubber"
    )
    ring(washer, "drum_wall", (WASHER_X, 0.986, DRUM_Z), 0.261, 0.285, 0.319, "metal")
    geom(
        washer,
        "drum_back",
        "cylinder",
        (WASHER_X, 1.309, DRUM_Z),
        (0.269, 0.019),
        "drum",
        euler="90 0 0",
    )
    box(washer, "drum_load_surface", (WASHER_X, 0.974, 0.420), (0.117, 0.272, 0.012), "drum")
    door = fixed(washer, "washer_door", (WASHER_X - 0.335, FRONT_Y - 0.064, DRUM_Z))
    SubElement(
        door,
        "joint",
        name="washer_hinge",
        type="hinge",
        axis="0 0 -1",
        range=f"0 {DOOR_LIMIT_DEG}",
        damping=".38",
        frictionloss=".11",
        armature=".025",
    )
    ring(door, "door_frame", (0.335, 0.0, 0.0), 0.236, 0.311, 0.027, "blue")
    geom(
        door,
        "door_window",
        "cylinder",
        (0.335, -0.003, 0.0),
        (0.236, 0.014),
        "glass",
        euler="90 0 0",
        density="130",
    )
    box(door, "door_handle", (0.635, -0.044, 0.012), (0.036, 0.036, 0.094), "metal")
    box(door, "hinge_trim", (0.017, 0.004, 0), (0.038, 0.027, 0.073), "metal", physical=False)

    basket = fixed(world, "basket", (BASKET_X, BASKET_Y, 0))
    box(basket, "basket_platform", (0, 0, 0.371), (0.26, 0.216, 0.023), "cream")
    for i, x in enumerate((-0.22, 0.22)):
        for j, y in enumerate((-0.17, 0.17)):
            box(basket, f"cart_leg_{i}_{j}", (x, y, 0.195), (0.018, 0.018, 0.16), "metal")
            geom(
                basket,
                f"cart_wheel_{i}_{j}",
                "cylinder",
                (x, y, 0.038),
                (0.038, 0.018),
                "rubber",
                euler="90 0 0",
            )
    box(basket, "cart_lower_shelf", (0, 0, 0.10), (0.24, 0.195, 0.013), "blue")
    box(basket, "basket_floor", (0, 0, BASKET_FLOOR_Z - 0.019), (0.23, 0.18, 0.019), "reed")
    for sign, side in ((-1, "left"), (1, "right")):
        box(basket, f"basket_wall_{side}", (sign * 0.226, 0, 0.534), (0.013, 0.183, 0.114), "reed")
        box(
            basket,
            f"basket_rim_{side}",
            (sign * 0.226, 0, 0.647),
            (0.022, 0.190, 0.012),
            "reed_light",
        )
    for sign, side in ((-1, "front"), (1, "back")):
        box(basket, f"basket_wall_{side}", (0, sign * 0.175, 0.534), (0.222, 0.013, 0.114), "reed")
        box(
            basket,
            f"basket_rim_{side}",
            (0, sign * 0.181, 0.647),
            (0.244, 0.020, 0.012),
            "reed_light",
        )
        for i in range(10):
            box(
                basket,
                f"basket_weave_{side}_{i}",
                (-0.196 + i * 0.043, sign * 0.190, 0.53),
                (0.008, 0.004, 0.099),
                "reed_light",
                physical=False,
            )
    item = fixed(world, "practice_block", (WASHER_X, 0.91, 0.51))
    SubElement(item, "freejoint", name="practice_block_free")
    box(item, "practice_block_collision", (0, 0, 0), ITEM_HALF, "coral", mass=".115")
    box(
        item,
        "practice_block_label",
        (0, 0, ITEM_HALF[2] + 0.001),
        (0.023, 0.012, 0.002),
        "cream",
        physical=False,
    )
    from .laundry_furnishings import furnish

    furnish(world, box, geom, fixed, ring)
    from .laundry_assets import refine_fixtures

    refine_fixtures(root)
    for name, pos, target in (
        ("supplies", (2.0, -0.2, 2.7), (1.25, 1.45, 2.14)),
        ("cupboard", (-0.2, -0.8, 2.65), (-1.54, 1.50, 2.02)),
    ):
        forward = [b - a for a, b in zip(pos, target)]
        norm = sum(x * x for x in forward) ** 0.5
        forward = [x / norm for x in forward]
        right = [-forward[1], forward[0], 0.0]
        norm = sum(x * x for x in right) ** 0.5
        right = [x / norm for x in right]
        up = [
            right[1] * forward[2],
            -right[0] * forward[2],
            right[0] * forward[1] - right[1] * forward[0],
        ]
        # Camera X points right and Y points upward. Reverse X when looking
        # into the rear wall so that the image is not mirrored.
        right = [-x for x in right]
        up = [-x for x in up]
        SubElement(
            world, "camera", name=name, pos=numbers(pos), xyaxes=numbers((*right, *up)), fovy="34"
        )
    return tostring(root, encoding="unicode")
