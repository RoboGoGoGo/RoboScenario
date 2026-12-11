"""Dimensioned utility-room fixtures with native door and shelf collisions."""

from math import cos, pi, sin
from xml.etree.ElementTree import SubElement


def furnish(world, box, geom, fixed, ring):
    # Drying rack in the left aisle. Rails are fixed rigid rods, not cloth.
    rack = fixed(world, "drying_rack", (-1.42, -0.61, 0))
    for side in (-1, 1):
        for end in (-1, 1):
            geom(
                rack,
                f"rack_leg_{side}_{end}",
                "capsule",
                (side * 0.25, end * 0.35, 0.48),
                (0.018, 0.48),
                "metal",
            )
        geom(
            rack,
            f"rack_side_{side}",
            "capsule",
            (side * 0.25, 0, 0.97),
            (0.022, 0.43),
            "cream",
            euler="90 0 0",
        )
    for i in range(8):
        geom(
            rack,
            f"rack_rail_{i}",
            "capsule",
            (0, -0.35 + 0.1 * i, 0.97),
            (0.012, 0.25),
            "metal",
            euler="0 90 0",
        )
    # Utility sink with an open basin and four separate rim sections.
    sink = fixed(world, "utility_sink", (-1.63, 1.13, 0))
    box(sink, "sink_unit", (0, 0, 0.46), (0.29, 0.36, 0.39), "blue")
    box(sink, "sink_front", (0, -0.37, 0.47), (0.265, 0.016, 0.34), "blue")
    box(sink, "sink_pull", (0.18, -0.405, 0.53), (0.012, 0.023, 0.095), "metal")
    box(sink, "sink_base", (0, 0, 0.78), (0.23, 0.28, 0.018), "enamel")
    for side in (-1, 1):
        box(sink, f"sink_edge_x_{side}", (side * 0.27, 0, 0.895), (0.03, 0.36, 0.025), "cream")
        box(sink, f"sink_bowl_x_{side}", (side * 0.235, 0, 0.825), (0.015, 0.28, 0.055), "enamel")
        box(sink, f"sink_edge_y_{side}", (0, side * 0.325, 0.895), (0.24, 0.035, 0.025), "cream")
        box(sink, f"sink_bowl_y_{side}", (0, side * 0.28, 0.825), (0.235, 0.014, 0.055), "enamel")
    geom(sink, "sink_drain", "cylinder", (0, 0, 0.802), (0.032, 0.005), "metal")
    geom(sink, "tap_stem", "capsule", (0.12, 0.30, 1.06), (0.018, 0.14), "metal")
    geom(sink, "tap_spout", "capsule", (0.12, 0.20, 1.19), (0.018, 0.11), "metal", euler="90 0 0")
    geom(sink, "tap_end", "capsule", (0.12, 0.10, 1.16), (0.021, 0.035), "metal")
    box(sink, "sponge", (-0.15, -0.30, 0.94), (0.073, 0.032, 0.018), "coral")

    # Second appliance with its own genuine revolute door.
    dryer = fixed(world, "dryer", (0.24, 1.10, 0))
    box(dryer, "dryer_foot", (0, 0, 0.065), (0.40, 0.39, 0.065), "rubber")
    box(dryer, "dryer_left", (-0.365, 0, 0.57), (0.035, 0.375, 0.44), "enamel")
    box(dryer, "dryer_right", (0.365, 0, 0.57), (0.035, 0.375, 0.44), "enamel")
    box(dryer, "dryer_back", (0, 0.345, 0.60), (0.34, 0.03, 0.40), "enamel")
    box(dryer, "dryer_bottom", (0, 0, 0.20), (0.34, 0.35, 0.07), "enamel")
    box(dryer, "dryer_top", (0, 0, 1.04), (0.40, 0.38, 0.08), "enamel")
    box(dryer, "dryer_controls", (0, -0.34, 1.025), (0.35, 0.02, 0.065), "cream")
    box(dryer, "dryer_display", (0.14, -0.367, 1.027), (0.09, 0.008, 0.022), "rubber")
    geom(
        dryer,
        "dryer_dial",
        "cylinder",
        (-0.22, -0.38, 1.025),
        (0.042, 0.018),
        "metal",
        euler="90 0 0",
    )
    ring(dryer, "dryer_aperture", (0, -0.38, 0.64), 0.254, 0.35, 0.02, "enamel")
    ring(dryer, "dryer_drum", (0, -0.02, 0.64), 0.253, 0.275, 0.32, "metal")
    geom(
        dryer,
        "dryer_inner_back",
        "cylinder",
        (0, 0.30, 0.64),
        (0.255, 0.018),
        "drum",
        euler="90 0 0",
    )
    door = fixed(dryer, "dryer_door", (0.33, -0.44, 0.64))
    SubElement(
        door,
        "joint",
        name="dryer_hinge",
        type="hinge",
        axis="0 0 1",
        range="0 105",
        damping=".38",
        frictionloss=".11",
        armature=".025",
    )
    ring(door, "dryer_door_ring", (-0.33, 0, 0), 0.23, 0.303, 0.024, "blue")
    geom(
        door,
        "dryer_glass",
        "cylinder",
        (-0.33, 0, 0),
        (0.231, 0.012),
        "glass",
        euler="90 0 0",
        density="130",
    )
    box(door, "dryer_handle", (-0.62, -0.04, 0), (0.03, 0.035, 0.08), "metal")
    box(world, "appliance_counter", (-0.21, 1.11, 1.17), (0.86, 0.42, 0.033), "cream")

    # Shallow wall storage with an opening door and visible internal shelves.
    cabinet = fixed(world, "wall_storage", (-1.54, 1.50, 1.98))
    for sign in (-1, 1):
        box(cabinet, f"wall_storage_side_{sign}", (sign * 0.29, 0, 0), (0.02, 0.16, 0.31), "blue")
        box(cabinet, f"wall_storage_end_{sign}", (0, 0, sign * 0.30), (0.29, 0.16, 0.02), "blue")
    box(cabinet, "wall_storage_back", (0, 0.15, 0), (0.27, 0.012, 0.29), "blue")
    box(cabinet, "wall_storage_shelf", (0, 0, -0.015), (0.27, 0.15, 0.015), "cream")
    leaf = fixed(cabinet, "storage_door", (-0.31, -0.18, 0))
    SubElement(
        leaf,
        "joint",
        name="storage_hinge",
        type="hinge",
        axis="0 0 -1",
        range="0 105",
        damping=".18",
        frictionloss=".06",
        armature=".015",
    )
    box(leaf, "storage_panel", (0.31, 0, 0), (0.30, 0.018, 0.30), "blue")
    box(
        leaf,
        "storage_panel_inset",
        (0.31, -0.022, 0),
        (0.245, 0.008, 0.24),
        "blue_light",
        physical=False,
    )
    box(leaf, "storage_handle", (0.55, -0.044, -0.01), (0.012, 0.022, 0.07), "metal")
    for i in range(3):
        box(
            cabinet,
            f"storage_linen_{i}",
            (0, -0.01, 0.05 + 0.06 * i),
            (0.17, 0.10, 0.026),
            "cream" if i % 2 else "linen",
        )

    # Open shelf, hooks and supplies provide stations for later manipulation.
    box(world, "long_supply_shelf", (1.32, 1.49, 1.95), (0.59, 0.16, 0.023), "cream")
    for i, x in enumerate((0.85, 1.79)):
        box(world, f"shelf_bracket_{i}", (x, 1.58, 1.83), (0.014, 0.06, 0.10), "metal")
    for i, x in enumerate((0.86, 1.08, 1.30)):
        bottle = fixed(world, f"detergent_{i}", (x, 1.47, 1.975))
        geom(
            bottle,
            f"detergent_body_{i}",
            "cylinder",
            (0, 0, 0.105),
            (0.066, 0.105),
            ("cream", "blue_light", "coral")[i],
        )
        geom(bottle, f"detergent_neck_{i}", "cylinder", (0, 0, 0.228), (0.029, 0.025), "cream")
        geom(bottle, f"detergent_cap_{i}", "cylinder", (0, 0, 0.260), (0.034, 0.013), "metal")
        box(
            bottle,
            f"detergent_label_{i}",
            (0, -0.064, 0.107),
            (0.035, 0.003, 0.049),
            "cream",
            physical=False,
        )
    box(world, "shelf_basket_floor", (1.68, 1.47, 1.99), (0.16, 0.13, 0.018), "reed")
    for sign in (-1, 1):
        box(
            world,
            f"shelf_basket_side_{sign}",
            (1.68 + sign * 0.16, 1.47, 2.06),
            (0.012, 0.13, 0.07),
            "reed",
        )
        box(
            world,
            f"shelf_basket_end_{sign}",
            (1.68, 1.47 + sign * 0.13, 2.06),
            (0.16, 0.012, 0.07),
            "reed",
        )
    box(world, "hook_rail", (-2.005, 0.25, 1.69), (0.016, 0.48, 0.048), "cream")
    for i in range(4):
        geom(
            world,
            f"utility_hook_{i}",
            "capsule",
            (-1.96, -0.07 + i * 0.21, 1.64),
            (0.013, 0.052),
            "metal",
            euler="0 90 0",
        )
    box(world, "runner", (-0.15, -0.58, 0.004), (0.75, 0.34, 0.004), "linen", physical=False)
    for i in range(15):
        box(
            world,
            f"runner_stripe_{i}",
            (-0.82 + i * 0.095, -0.58, 0.009),
            (0.012, 0.33, 0.001),
            "cream",
            physical=False,
        )
    # Open wire hamper on the floor beside the folding station.
    for i in range(12):
        x = 1.54 + 0.25 * cos(i * 2 * pi / 12)
        y = -0.39 + 0.22 * sin(i * 2 * pi / 12)
        geom(world, f"hamper_wire_{i}", "capsule", (x, y, 0.30), (0.011, 0.27), "metal")
    geom(world, "hamper_base", "cylinder", (1.54, -0.39, 0.031), (0.25, 0.025), "blue")
    for z in (0.09, 0.32, 0.56):
        # Horizontal bands are visual rings made from tangential rods.
        for i in range(16):
            angle = i * 2 * pi / 16
            box(
                world,
                f"hamper_band_{z}_{i}",
                (1.54 + 0.25 * cos(angle), -0.39 + 0.22 * sin(angle), z),
                (0.012, 0.049, 0.012),
                "metal",
                physical=False,
                euler=f"0 0 {angle * 180 / pi}",
            )
