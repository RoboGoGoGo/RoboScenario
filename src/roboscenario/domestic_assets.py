"""Detailed rigid toys, books, textiles and household objects for room interaction."""

from math import cos, pi, sin
from xml.etree.ElementTree import SubElement


def book(b, body, name, color, half=(0.095, 0.135, 0.022)):
    x, y, z = half
    b.soft(body, name + "_pages", (0, 0, z), (x * 0.94, y * 0.96, z * 0.72), "paper")
    for height in (0.003, z * 2 - 0.003):
        b.box(body, name + f"_cover_{height}", (0, 0, height), (x, y, 0.003), color)
    b.soft(body, name + "_spine", (-x + 0.004, 0, z), (0.006, y, z), color)
    for k in range(4):
        b.box(
            body,
            name + f"_page_{k}",
            (x * 0.944, 0, 0.012 + k * 0.008),
            (0.001, y * 0.92, 0.0007),
            "linen",
            physical=False,
        )
    for k, width in enumerate((0.065, 0.045, 0.055)):
        b.box(
            body,
            name + f"_title_{k}",
            (0.01, 0.045 - k * 0.022, z * 2 + 0.001),
            (width, 0.002, 0.001),
            "gold",
            physical=False,
        )


def cushion(b, body, name, color, half=(0.21, 0.18, 0.055)):
    b.soft(body, name + "_cushion", (0, 0, half[2]), half, color, exponent=0.48, fabric=True)
    # Piping and a stitched cross on the visible face.
    for sign in (-1, 1):
        b.rod(
            body,
            name + f"_hem_x_{sign}",
            (-half[0] * 0.8, sign * half[1] * 0.96, half[2]),
            (half[0] * 0.8, sign * half[1] * 0.96, half[2]),
            0.003,
            "cream",
            physical=False,
        )
        b.rod(
            body,
            name + f"_hem_y_{sign}",
            (sign * half[0] * 0.96, -half[1] * 0.8, half[2]),
            (sign * half[0] * 0.96, half[1] * 0.8, half[2]),
            0.003,
            "cream",
            physical=False,
        )


def build_prop(b, spec):
    name, kind = spec["id"], spec["kind"]
    half = spec.get("half", (0.1, 0.1, 0.1))
    color = spec.get("color", "clay")
    body = b.free(name, spec["pos"], half, spec.get("mass", 0.25), spec.get("yaw", 0))
    if kind in ("book", "magazine"):
        book(b, body, name, color, half)
    elif kind in ("pillow", "cushion", "folded-linen"):
        cushion(b, body, name, color, half)
        if kind == "folded-linen":
            for i in range(4):
                b.rod(
                    body,
                    name + f"_fold_{i}",
                    (-half[0] * 0.8, -half[1] * 0.96, 0.015 + i * 0.012),
                    (half[0] * 0.8, -half[1] * 0.96, 0.015 + i * 0.012),
                    0.002,
                    "linen",
                    physical=False,
                )
    elif kind == "ball":
        b.geom(body, name + "_ball", "sphere", (half[2],), (0, 0, half[2]), color)
        for z in (-0.035, 0, 0.035):
            # Segmented contrasting seams wrap the ball without affecting contacts.
            radius = (half[2] ** 2 - z * z) ** 0.5
            for i in range(32):
                a, t = 2 * pi * i / 32, 2 * pi * (i + 1) / 32
                b.rod(
                    body,
                    name + f"_seam_{z}_{i}",
                    (radius * cos(a), radius * sin(a), half[2] + z),
                    (radius * cos(t), radius * sin(t), half[2] + z),
                    0.0018,
                    "cream",
                    physical=False,
                )
        # Activity-ball grab loop: its visible structure is also physical.
        loop = [
            (-0.025, 0, 0.16),
            (-0.025, 0, 0.205),
            (-0.014, 0, 0.223),
            (0, 0, 0.228),
            (0.014, 0, 0.223),
            (0.025, 0, 0.205),
            (0.025, 0, 0.16),
        ]
        for i, (a, z) in enumerate(zip(loop, loop[1:])):
            b.rod(body, name + f"_grab_loop_{i}", a, z, 0.006, "linen")
    elif kind == "teddy":
        for suffix, pos, size, mat in (
            ("body", (0, 0, 0.135), (0.085, 0.064, 0.115), "fur"),
            ("belly", (0, -0.052, 0.13), (0.059, 0.024, 0.074), "linen"),
            ("head", (0, -0.004, 0.285), (0.085, 0.065, 0.077), "fur"),
            ("muzzle", (0, -0.062, 0.265), (0.042, 0.022, 0.025), "cream"),
            ("ear_l", (-0.067, 0, 0.35), (0.031, 0.025, 0.033), "fur"),
            ("ear_r", (0.067, 0, 0.35), (0.031, 0.025, 0.033), "fur"),
            ("foot_l", (-0.052, -0.022, 0.034), (0.043, 0.069, 0.033), "fur"),
            ("foot_r", (0.052, -0.022, 0.034), (0.043, 0.069, 0.033), "fur"),
            ("arm_l", (-0.097, 0, 0.16), (0.033, 0.035, 0.075), "fur"),
            ("arm_r", (0.097, 0, 0.16), (0.033, 0.035, 0.075), "fur"),
        ):
            if suffix.startswith("foot_"):
                b.soft(body, name + "_" + suffix, pos, size, mat, exponent=0.55)
            else:
                b.geom(body, name + "_" + suffix, "ellipsoid", size, pos, mat)
        for x in (-0.032, 0.032):
            b.geom(
                body,
                name + f"_eye_{x}",
                "sphere",
                (0.007,),
                (x, -0.065, 0.303),
                "black",
                physical=False,
            )
        b.geom(
            body,
            name + "_nose",
            "ellipsoid",
            (0.012, 0.009, 0.008),
            (0, -0.087, 0.277),
            "black",
            physical=False,
        )
        b.box(
            body,
            name + "_ribbon",
            (0, -0.061, 0.216),
            (0.056, 0.006, 0.012),
            "clay",
            physical=False,
        )
    elif kind in ("toy-car", "toy-train"):
        b.soft(body, name + "_chassis", (0, 0, 0.052), (0.14, 0.065, 0.028), color)
        b.soft(body, name + "_cabin", (-0.018, 0, 0.108), (0.068, 0.052, 0.036), color)
        for sign in (-1, 1):
            b.box(
                body,
                name + f"_window_{sign}",
                (-0.018, sign * 0.054, 0.11),
                (0.049, 0.002, 0.022),
                "glass",
                physical=False,
            )
            for x in (-0.087, 0.087):
                wheel = b.body(name + f"_wheel_{x}_{sign}", (x, sign * 0.073, 0.04), parent=body)
                SubElement(
                    wheel, "joint", name=name + f"_axle_{x}_{sign}", axis="0 1 0", damping=".01"
                )
                b.geom(
                    wheel,
                    name + f"_tire_{x}_{sign}",
                    "cylinder",
                    (0.039, 0.014),
                    (0, 0, 0),
                    "black",
                    euler="90 0 0",
                    mass=".025",
                )
                b.geom(
                    wheel,
                    name + f"_hub_{x}_{sign}",
                    "cylinder",
                    (0.022, 0.015),
                    (0, 0, 0),
                    "cream",
                    euler="90 0 0",
                    physical=False,
                )
        if kind == "toy-train":
            b.geom(body, name + "_funnel", "cylinder", (0.024, 0.035), (0.085, 0, 0.12), "gold")
            b.rod(
                body, name + "_bumper", (0.15, -0.04, 0.046), (0.15, 0.04, 0.046), 0.014, "walnut"
            )
        # Balanced carry bows provide physical finger clearance above the roof.
        for side in (-1, 1):
            b.rod(
                body,
                name + f"_roof_bow_{side}",
                (-0.018, side * 0.035, 0.14),
                (-0.018, side * 0.035, 0.18),
                0.008,
                "gold",
            )
        b.rod(
            body,
            name + "_roof_handle",
            (-0.018, -0.035, 0.18),
            (-0.018, 0.035, 0.18),
            0.012 if kind == "toy-train" else 0.008,
            "gold",
        )
        if kind == "toy-car":
            for y in (-0.04, 0.04):
                b.geom(
                    body,
                    name + f"_headlight_{y}",
                    "sphere",
                    (0.012,),
                    (0.139, y, 0.065),
                    "yellow",
                    physical=False,
                )
    elif kind == "toy-robot":
        b.soft(body, name + "_body", (0, 0, 0.105), (0.057, 0.04, 0.065), color)
        b.soft(body, name + "_head", (0, 0, 0.21), (0.055, 0.041, 0.038), "cream")
        for s in (-1, 1):
            b.soft(
                body, name + f"_foot_{s}", (s * 0.036, -0.015, 0.018), (0.026, 0.047, 0.018), "navy"
            )
            b.rod(
                body, name + f"_arm_{s}", (s * 0.08, 0, 0.15), (s * 0.092, 0, 0.062), 0.018, "metal"
            )
            b.geom(
                body,
                name + f"_eye_{s}",
                "sphere",
                (0.009,),
                (s * 0.023, -0.041, 0.218),
                "black",
                physical=False,
            )
        b.rod(body, name + "_antenna", (0, 0, 0.245), (0, 0, 0.28), 0.006, "metal")
        b.geom(body, name + "_tip", "sphere", (0.012,), (0, 0, 0.285), "red")
        for z in (0.085, 0.12):
            b.geom(
                body,
                name + f"_button_{z}",
                "sphere",
                (0.008,),
                (0, -0.041, z),
                "yellow",
                physical=False,
            )
    elif kind == "block":
        b.soft(body, name + "_block", (0, 0, half[2]), half, color)
        b.box(
            body,
            name + "_inlay",
            (0, -half[1] - 0.001, half[2]),
            (half[0] * 0.55, 0.001, half[2] * 0.55),
            "cream",
            physical=False,
        )
        b.geom(
            body, name + "_grip_peg", "cylinder", (0.018, 0.018), (0, 0, 2 * half[2] + 0.018), "oak"
        )
        b.geom(body, name + "_grip_knob", "sphere", (0.022,), (0, 0, 2 * half[2] + 0.038), "oak")
    elif kind == "basket":
        x, y, z = half
        b.box(body, name + "_floor", (0, 0, 0.018), (x, y, 0.018), "oak")
        for s in (-1, 1):
            b.box(body, name + f"_side_{s}", (s * x, 0, z), (0.012, y, z), "oak")
            b.box(body, name + f"_end_{s}", (0, s * y, z), (x, 0.012, z), "oak")
            for i in range(5):
                b.rod(
                    body,
                    name + f"_weave_{s}_{i}",
                    (-x, s * (y + 0.013), 0.045 + i * z * 0.34),
                    (x, s * (y + 0.013), 0.045 + i * z * 0.34),
                    0.004,
                    "linen",
                    physical=False,
                )
        for sign in (-1, 1):
            # Raised end handles leave the storage opening clear and provide
            # a real load-bearing bar instead of relying on a thin wall pinch.
            handle = [
                (sign * x, -0.065, 2 * z - 0.025),
                (sign * (x + 0.025), -0.065, 2 * z + 0.060),
                (sign * (x + 0.025), 0.065, 2 * z + 0.060),
                (sign * x, 0.065, 2 * z - 0.025),
            ]
            for i, (a, end) in enumerate(zip(handle, handle[1:])):
                b.rod(body, name + f"_carry_handle_{sign}_{i}", a, end, 0.009, "walnut")
    elif kind == "lamp":
        b.geom(body, name + "_base", "cylinder", (0.09, 0.015), (0, 0, 0.015), "metal")
        b.geom(body, name + "_stem", "cylinder", (0.012, 0.14), (0, 0, 0.17), "gold")
        # Open conical shade assembled from a smooth surface of revolution.
        from .laundry_assets import mesh

        mesh(
            b.assets,
            name + "_shade_shape",
            [(0.125, 0.28), (0.075, 0.43)],
            segments=64,
            hollow=True,
        )
        SubElement(
            body,
            "geom",
            name=name + "_shade",
            type="mesh",
            mesh=name + "_shade_shape",
            material="cream",
            contype="0",
            conaffinity="0",
            mass="0",
            group="1",
        )
        # Convex shell sectors preserve the open shade instead of filling
        # its interior with a solid collision cylinder.
        for i in range(32):
            vertices = [
                (radius * cos(angle), radius * sin(angle), height)
                for height, outer in ((0.28, 0.125), (0.43, 0.075))
                for radius in (outer - 0.004, outer)
                for angle in (2 * pi * i / 32, 2 * pi * (i + 1) / 32)
            ]
            shape = name + f"_shade_sector_{i}"
            SubElement(
                b.assets,
                "mesh",
                name=shape,
                vertex=" ".join(str(v) for point in vertices for v in point),
            )
            SubElement(
                body,
                "geom",
                name=shape,
                type="mesh",
                mesh=shape,
                material="cream",
                rgba="0 0 0 0",
                group="3",
            )
        mat = name + "_bulb_material"
        SubElement(b.assets, "material", name=mat, rgba="1 .77 .32 1", emission="0")
        b.geom(body, name + "_bulb", "sphere", (0.025,), (0, 0, 0.33), mat)
        SubElement(
            body,
            "light",
            name=name + "_light",
            pos="0 0 .31",
            dir="0 0 -1",
            diffuse=".65 .43 .19",
            active="false",
            castshadow="false",
        )
    elif kind == "mug":
        from .laundry_assets import mesh

        mesh(
            b.assets,
            name + "_cup_shape",
            [
                (0.041, 0.005),
                (0.045, 0.01),
                (0.045, 0.105),
                (0.038, 0.105),
                (0.037, 0.016),
                (0.001, 0.016),
            ],
            segments=48,
            hollow=True,
        )
        SubElement(
            body,
            "geom",
            name=name + "_cup",
            type="mesh",
            mesh=name + "_cup_shape",
            material=color,
            contype="0",
            conaffinity="0",
            mass="0",
            group="1",
        )
        # A solid cylinder falsely fills the cup. Separate wall sectors keep
        # the mouth usable by fingers and small objects while retaining the
        # authored ceramic shell and base.
        b.geom(
            body,
            name + "_cup_bottom",
            "cylinder",
            (0.041, 0.006),
            (0, 0, 0.010),
            color,
            rgba="0 0 0 0",
            group="3",
        )
        for i in range(32):
            angle = 2 * pi * i / 32
            b.box(
                body,
                name + f"_cup_wall_{i}",
                (0.041 * cos(angle), 0.041 * sin(angle), 0.0605),
                (0.004, 0.0045, 0.0445),
                color,
                rgba="0 0 0 0",
                group="3",
                euler=f"0 0 {360 * i / 32}",
            )
        for i in range(16):
            a, t = 2 * pi * i / 16, 2 * pi * (i + 1) / 16
            b.rod(
                body,
                name + f"_handle_{i}",
                (0.045 + 0.025 * cos(a), 0, 0.06 + 0.031 * sin(a)),
                (0.045 + 0.025 * cos(t), 0, 0.06 + 0.031 * sin(t)),
                0.007,
                color,
                physical=True,
            )
    elif kind in ("remote", "phone"):
        b.soft(body, name + "_case", (0, 0, half[2]), half, "black")
        b.box(
            body,
            name + "_display",
            (0, 0.022, 2 * half[2]),
            (half[0] * 0.8, half[1] * 0.48, 0.001),
            "screen",
            physical=False,
        )
        for i in range(9 if kind == "remote" else 1):
            b.geom(
                body,
                name + f"_key_{i}",
                "cylinder",
                (0.004, 0.001),
                ((i % 3 - 1) * 0.012, -0.015 - i // 3 * 0.014, 2 * half[2] + 0.001),
                "red" if i == 0 else "linen",
                physical=False,
            )
    elif kind == "slippers":
        for sign in (-1, 1):
            b.soft(
                body,
                name + f"_sole_{sign}",
                (sign * 0.049, 0, 0.014),
                (0.042, 0.104, 0.014),
                "walnut",
            )
            b.soft(
                body,
                name + f"_upper_{sign}",
                (sign * 0.049, 0.035, 0.039),
                (0.043, 0.062, 0.025),
                color,
            )
            b.soft(
                body,
                name + f"_lining_{sign}",
                (sign * 0.049, 0.012, 0.06),
                (0.032, 0.045, 0.004),
                "cream",
                physical=False,
            )
    elif kind == "clock":
        b.soft(body, name + "_case", (0, 0, 0.05), (0.08, 0.027, 0.05), "walnut")
        b.box(
            body, name + "_face", (0, -0.028, 0.055), (0.066, 0.001, 0.032), "cream", physical=False
        )
        for i in range(4):
            b.box(
                body,
                name + f"_digit_{i}",
                (-0.043 + 0.028 * i, -0.030, 0.055),
                (0.008, 0.001, 0.018),
                "black",
                physical=False,
            )
    elif kind == "chair":
        b.soft(body, name + "_seat", (0, 0, 0.44), (0.26, 0.26, 0.025), "oak")
        b.soft(body, name + "_pad", (0, 0, 0.47), (0.23, 0.23, 0.025), "linen", fabric=True)
        for x in (-0.22, 0.22):
            for y in (-0.22, 0.22):
                b.rod(
                    body,
                    name + f"_leg_{x}_{y}",
                    (x * 1.10, y * 1.10, 0.015),
                    (x, y, 0.43),
                    0.018,
                    "oak",
                )
            b.rod(body, name + f"_post_{x}", (x, 0.22, 0.43), (x, 0.24, 0.91), 0.018, "oak")
        for z in (0.64, 0.76, 0.87):
            b.soft(body, name + f"_back_{z}", (0, 0.24, z), (0.23, 0.018, 0.037), "oak")
    elif kind == "tray":
        b.soft(body, name + "_base", (0, 0, 0.01), (half[0], half[1], 0.01), "walnut")
        for s in (-1, 1):
            b.rod(
                body,
                name + f"_rail_{s}",
                (-half[0], s * half[1], 0.025),
                (half[0], s * half[1], 0.025),
                0.012,
                "oak",
            )
    return body
