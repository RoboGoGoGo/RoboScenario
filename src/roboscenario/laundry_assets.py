"""Original laundry assets with separate visual meshes and physical colliders."""

from math import cos, pi, sin
from xml.etree.ElementTree import SubElement

# Coordinates are local to each named station. The linen pieces are rigid
# folded objects. Their geometry makes no fabric-deformation claim.
STOCK = (
    ("detergent_sage", "Sage detergent jug", "supplies", "jug", (0.85, 1.46, 1.978), "sage", 0.32),
    (
        "detergent_coral",
        "Coral detergent jug",
        "supplies",
        "jug",
        (1.10, 1.46, 1.978),
        "clay",
        0.32,
    ),
    ("softener", "Fabric softener", "supplies", "bottle", (1.35, 1.46, 1.978), "lavender", 0.24),
    ("stain_spray", "Stain remover spray", "counter", "spray", (-0.82, 1.18, 1.208), "cream", 0.22),
    ("laundry_soap", "Laundry soap bar", "sink", "soap", (-1.78, 0.82, 0.923), "clay", 0.09),
    ("scrub_brush", "Wooden scrub brush", "counter", "brush", (-0.48, 1.20, 1.208), "wood", 0.16),
    ("towel_cream", "Folded cream towel", "folding", "towel", (1.35, 1.20, 0.915), "cream", 0.28),
    ("towel_sage", "Folded sage towel", "folding", "towel", (1.35, 1.20, 0.987), "sage", 0.28),
    ("towel_clay", "Folded clay towel", "storage", "towel", (-1.54, 1.49, 2.00), "clay", 0.28),
    ("towel_blue", "Folded blue towel", "storage", "towel", (-1.54, 1.49, 2.073), "navy", 0.28),
    ("soap_tin", "Powder detergent tin", "counter", "tin", (-0.10, 1.17, 1.208), "sage", 0.22),
    ("scoop", "Detergent scoop", "counter", "scoop", (0.20, 1.20, 1.208), "cream", 0.08),
    ("dryer_balls", "Wool dryer ball", "folding", "ball", (1.65, 1.18, 0.915), "cream", 0.07),
    ("dryer_ball_clay", "Clay dryer ball", "folding", "ball", (1.67, 0.99, 0.915), "clay", 0.07),
    ("linen_roll", "Rolled hand towel", "sink", "roll", (-1.68, 1.39, 0.923), "sage", 0.13),
    ("loose_basket", "Laundry basket", "basket", "basket", (0.48, -0.28, 0), "wood", 1.2),
    ("supply_basket", "Shelf basket", "supplies", "basket", (1.68, 1.47, 1.99), "wood", 0.35),
    ("floor_hamper", "Wire hamper", "folding", "hamper", (1.54, -0.39, 0), "navy", 1.4),
    ("drying_rack", "Drying rack", "drying", "rack", (-1.42, -0.61, 0), "cream", 2.8),
    ("basket", "Basket cart", "basket", "cart", (0.48, -0.28, 0), "wood", 2.0),
    (
        "practice_block",
        "Washer practice block",
        "washer",
        "existing",
        (-0.66, 0.91, 0.51),
        "clay",
        0.115,
    ),
)
FIXTURES = (
    ("washer", "Washing machine", "transfer", "washer"),
    ("dryer", "Tumble dryer", "transfer", "dryer"),
    ("storage", "Wall cupboard", "storage", "storage"),
    ("sink", "Utility sink and tap", "storage", "tap"),
    ("sink-door", "Sink cabinet", "storage", "sink"),
    ("drawer-top", "Top folding drawer", "folding", "drawer_top"),
    ("drawer-middle", "Middle folding drawer", "folding", "drawer_middle"),
    ("drawer-bottom", "Bottom folding drawer", "folding", "drawer_bottom"),
    ("worktop", "Appliance worktop", "transfer", None),
    ("folding", "Folding worktop", "folding", None),
    ("shelf", "Supply shelf", "folding", None),
)
PALETTE = {
    "sage": ".35 .53 .46 1",
    "clay": ".73 .36 .25 1",
    "lavender": ".51 .48 .63 1",
    "cream": ".90 .84 .72 1",
    "wood": ".53 .33 .17 1",
    "navy": ".22 .34 .40 1",
}


def mesh(assets, name, profile, *, ellipse=1.0, segments=64, hollow=False):
    """Surface of revolution with closed end caps and explicit visual topology."""
    if hollow:
        profile = [*profile, profile[0]]
    vertices = []
    for radius, z in profile:
        vertices.extend(
            (radius * cos(2 * pi * i / segments), radius * sin(2 * pi * i / segments) * ellipse, z)
            for i in range(segments)
        )
    faces = []
    for j in range(len(profile) - 1):
        for i in range(segments):
            a, b = j * segments + i, j * segments + (i + 1) % segments
            faces.extend(((a, b, b + segments), (a, b + segments, a + segments)))
    if not hollow:
        vertices.extend(((0, 0, profile[0][1]), (0, 0, profile[-1][1])))
        for i in range(segments):
            faces.extend(
                (
                    (len(vertices) - 2, (i + 1) % segments, i),
                    (
                        len(vertices) - 1,
                        (len(profile) - 1) * segments + i,
                        (len(profile) - 1) * segments + (i + 1) % segments,
                    ),
                )
            )
    SubElement(
        assets,
        "mesh",
        name=name,
        vertex=" ".join(str(round(v, 7)) for p in vertices for v in p),
        face=" ".join(str(v) for p in faces for v in p),
    )


def visual(body, name, shape, material, pos="0 0 0", **kw):
    return SubElement(
        body,
        "geom",
        name=name,
        type="mesh",
        mesh=shape,
        material=material,
        pos=pos,
        contype="0",
        conaffinity="0",
        mass="0",
        group="1",
        **kw,
    )


def physical(body, name, shape, size, pos, mass):
    SubElement(
        body,
        "geom",
        name=name,
        type=shape,
        size=size,
        pos=pos,
        mass=str(mass),
        rgba=".5 .5 .5 0",
        group="3",
        friction="1 .025 .003",
    )


def capsule(body, name, a, b, r, mat):
    SubElement(
        body,
        "geom",
        name=name,
        type="capsule",
        fromto=" ".join(str(v) for v in (*a, *b)),
        size=str(r),
        material=mat,
        contype="0",
        conaffinity="0",
        mass="0",
        group="1",
    )


def build_stock(root):
    assets, world = root.find("asset"), root.find("worldbody")
    for name, rgba in PALETTE.items():
        SubElement(
            assets, "material", name="laundry_" + name, rgba=rgba, shininess=".18", specular=".26"
        )
    SubElement(
        assets,
        "texture",
        name="linen_weave",
        type="2d",
        builtin="checker",
        width="128",
        height="128",
        rgb1=".95 .92 .84",
        rgb2=".76 .74 .67",
    )
    for name in ("cream", "sage", "clay", "navy"):
        SubElement(
            assets,
            "material",
            name="fabric_" + name,
            texture="linen_weave",
            texrepeat="15 15",
            texuniform="true",
            rgba=PALETTE[name],
            shininess=".02",
        )
    mesh(
        assets,
        "jug_shape",
        [
            (0.047, 0.004),
            (0.061, 0.015),
            (0.064, 0.045),
            (0.060, 0.155),
            (0.050, 0.185),
            (0.027, 0.207),
            (0.023, 0.215),
            (0.023, 0.241),
        ],
        ellipse=0.67,
    )
    mesh(
        assets,
        "bottle_shape",
        [
            (0.038, 0.003),
            (0.050, 0.015),
            (0.050, 0.16),
            (0.040, 0.194),
            (0.021, 0.211),
            (0.021, 0.242),
        ],
        ellipse=0.72,
    )
    mesh(
        assets,
        "spray_shape",
        [(0.030, 0.003), (0.042, 0.015), (0.043, 0.105), (0.025, 0.156), (0.018, 0.18)],
        ellipse=0.75,
    )
    mesh(
        assets,
        "tin_shape",
        [
            (0.049, 0.003),
            (0.056, 0.010),
            (0.056, 0.130),
            (0.060, 0.135),
            (0.060, 0.144),
            (0.054, 0.149),
        ],
    )
    for name, label, station, kind, pos, color, mass in STOCK:
        if kind in ("basket", "hamper", "rack", "cart", "existing"):
            continue
        body = SubElement(world, "body", name=name, pos=" ".join(str(x) for x in pos))
        SubElement(body, "freejoint", name=name + "_free")
        mat = "laundry_" + color
        if kind in ("jug", "bottle", "spray", "tin"):
            shape = {
                "jug": "jug_shape",
                "bottle": "bottle_shape",
                "spray": "spray_shape",
                "tin": "tin_shape",
            }[kind]
            visual(body, name + "_shell", shape, mat)
            h = {"jug": 0.12, "bottle": 0.12, "spray": 0.085, "tin": 0.073}[kind]
            radius = {"jug": 0.055, "bottle": 0.045, "spray": 0.037, "tin": 0.056}[kind]
            physical(body, name + "_collision", "cylinder", f"{radius} {h}", f"0 0 {h}", mass)
            cap_z = 0.25 if kind in ("jug", "bottle") else 0.15
            if kind != "spray":
                SubElement(
                    body,
                    "geom",
                    name=name + "_cap",
                    type="cylinder",
                    size=".027 .014",
                    pos=f"0 0 {cap_z}",
                    material="cream",
                    mass="0",
                    contype="0",
                    conaffinity="0",
                    group="1",
                )
                for i in range(20):
                    a = 2 * pi * i / 20
                    capsule(
                        body,
                        f"{name}_cap_rib_{i}",
                        (0.027 * cos(a), 0.027 * sin(a), cap_z - 0.012),
                        (0.027 * cos(a), 0.027 * sin(a), cap_z + 0.012),
                        0.0018,
                        "cream",
                    )
            else:
                SubElement(
                    body,
                    "geom",
                    type="box",
                    size=".034 .014 .014",
                    pos=".019 0 .193",
                    material="blue",
                    mass="0",
                    contype="0",
                    conaffinity="0",
                    group="1",
                )
                capsule(
                    body, name + "_trigger", (0.024, 0, 0.184), (0.014, 0, 0.152), 0.007, "blue"
                )
            # Raised original label and horizontal rules give scale cues.
            label_y = {"jug": -0.045, "bottle": -0.038, "spray": -0.035, "tin": -0.059}[kind]
            SubElement(
                body,
                "geom",
                type="box",
                size=".029 .002 .040",
                pos=f"0 {label_y} {h}",
                material="cream",
                mass="0",
                contype="0",
                conaffinity="0",
                group="1",
            )
            for i in range(4):
                SubElement(
                    body,
                    "geom",
                    type="box",
                    size=f"{0.018 if i else 0.023} .001 .0015",
                    pos=f"0 {label_y - 0.0025} {h + 0.020 - i * 0.012}",
                    material=mat,
                    mass="0",
                    contype="0",
                    conaffinity="0",
                    group="1",
                )
            if kind == "jug":
                for i in range(14):
                    a = -pi / 2 + i * pi / 14
                    b = -pi / 2 + (i + 1) * pi / 14
                    capsule(
                        body,
                        f"{name}_handle_{i}",
                        (0.045 + 0.035 * cos(a), 0, 0.133 + 0.052 * sin(a)),
                        (0.045 + 0.035 * cos(b), 0, 0.133 + 0.052 * sin(b)),
                        0.008,
                        mat,
                    )
        elif kind == "towel":
            # Four rounded folded layers with a recessed fold and stitched edges.
            physical(body, name + "_collision", "box", ".155 .10 .032", "0 0 .034", mass)
            for j in range(4):
                SubElement(
                    body,
                    "geom",
                    type="box",
                    size=".149 .097 .007",
                    pos=f"0 0 {0.010 + j * 0.016}",
                    material="fabric_" + color,
                    mass="0",
                    contype="0",
                    conaffinity="0",
                    group="1",
                )
                for sign in (-1, 1):
                    capsule(
                        body,
                        f"{name}_hem_{j}_{sign}",
                        (-0.144, sign * 0.092, 0.010 + j * 0.016),
                        (0.144, sign * 0.092, 0.010 + j * 0.016),
                        0.004,
                        "fabric_" + color,
                    )
            for i in range(22):
                capsule(
                    body,
                    f"{name}_stitch_{i}",
                    (-0.138 + i * 0.013, -0.099, 0.056),
                    (-0.133 + i * 0.013, -0.099, 0.056),
                    0.001,
                    "cream",
                )
        elif kind == "ball":
            physical(body, name + "_collision", "sphere", ".034", "0 0 .035", mass)
            SubElement(
                body,
                "geom",
                type="sphere",
                size=".034",
                pos="0 0 .035",
                material="fabric_" + color,
                contype="0",
                conaffinity="0",
                mass="0",
                group="1",
            )
        elif kind == "roll":
            physical(body, name + "_collision", "cylinder", ".042 .070", "0 0 .044", mass)
            body[-1].set("euler", "90 0 0")
            SubElement(
                body,
                "geom",
                type="cylinder",
                size=".042 .070",
                pos="0 0 .044",
                material="fabric_" + color,
                euler="90 0 0",
                mass="0",
                contype="0",
                conaffinity="0",
                group="1",
            )
        else:
            half = {"soap": ".055 .032 .015", "brush": ".072 .035 .023", "scoop": ".042 .033 .018"}[
                kind
            ]
            physical(body, name + "_collision", "box", half, "0 0 .026", mass)
            SubElement(
                body,
                "geom",
                type="box",
                size=half,
                pos="0 0 .026",
                material=mat,
                mass="0",
                contype="0",
                conaffinity="0",
                group="1",
            )
            if kind == "brush":
                for i in range(13):
                    for j in range(5):
                        capsule(
                            body,
                            f"{name}_bristle_{i}_{j}",
                            (-0.06 + i * 0.01, -0.025 + j * 0.012, 0.041),
                            (-0.06 + i * 0.01, -0.025 + j * 0.012, 0.066),
                            0.0018,
                            "cream",
                        )
            if kind == "scoop":
                capsule(body, name + "_handle", (0.025, 0, 0.04), (0.115, 0, 0.04), 0.011, mat)


def refine_fixtures(root):
    """Smooth annular meshes replace visible faceted door rings, retaining colliders."""
    assets = root.find("asset")
    mesh(
        assets,
        "washer_door_finish",
        [
            (0.237, -0.026),
            (0.298, -0.026),
            (0.312, -0.013),
            (0.312, 0.010),
            (0.296, 0.028),
            (0.236, 0.028),
        ],
        hollow=True,
    )
    mesh(
        assets,
        "dryer_door_finish",
        [
            (0.231, -0.024),
            (0.292, -0.024),
            (0.305, -0.012),
            (0.305, 0.010),
            (0.291, 0.025),
            (0.230, 0.025),
        ],
        hollow=True,
    )
    world = root.find("worldbody")
    for door_name, prefix, center, shape in (
        ("washer_door", "door_frame_", ".335 0 0", "washer_door_finish"),
        ("dryer_door", "dryer_door_ring_", "-.33 0 0", "dryer_door_finish"),
    ):
        body = world.find(f".//body[@name='{door_name}']")
        for g in body.findall("geom"):
            if g.get("name", "").startswith(prefix):
                g.set("group", "3")
        # Local lathe Z axis points through the front of the appliance.
        visual(body, door_name + "_molded_bezel", shape, "blue", center, euler="90 0 0")
    # Remove previous static stand-ins before creating the true free objects.
    for parent in world.iter():
        for child in list(parent):
            name = child.get("name", "")
            if (
                name.startswith(("detergent_", "folded_linen_dressing_", "storage_linen_"))
                or name == "sponge"
            ):
                parent.remove(child)
    build_stock(root)
    # The rack, baskets and hamper are movable complete assets with their
    # existing collisions. Their supports stay fixed.
    basket = world.find("body[@name='basket']")
    loose = SubElement(world, "body", name="loose_basket", pos=basket.get("pos"))
    SubElement(loose, "freejoint", name="loose_basket_free")
    for child in list(basket):
        if child.get("name", "").startswith(
            ("basket_floor", "basket_wall", "basket_rim", "basket_weave")
        ):
            basket.remove(child)
            loose.append(child)
    supply = SubElement(world, "body", name="supply_basket", pos="1.68 1.47 1.99")
    SubElement(supply, "freejoint", name="supply_basket_free")
    hamper = SubElement(world, "body", name="floor_hamper", pos="1.54 -.39 0")
    SubElement(hamper, "freejoint", name="floor_hamper_free")
    for child in list(world):
        name = child.get("name", "")
        dest = (
            supply
            if name.startswith("shelf_basket_")
            else hamper
            if name.startswith("hamper_")
            else None
        )
        if dest is not None:
            p = [float(v) for v in child.get("pos", "0 0 0").split()]
            origin = [float(v) for v in dest.get("pos").split()]
            child.set("pos", " ".join(str(a - b) for a, b in zip(p, origin)))
            world.remove(child)
            dest.append(child)
    rack = world.find("body[@name='drying_rack']")
    SubElement(rack, "freejoint", name="drying_rack_free")
    SubElement(basket, "freejoint", name="basket_cart_free")

    # Convert the visible folding fronts into physical drawers with cavities.
    folding = SubElement(world, "body", name="folding_unit")
    for child in list(world):
        if child.get("name") in {"folding_cabinet"}:
            world.remove(child)
    for side in (-1, 1):
        SubElement(
            folding,
            "geom",
            type="box",
            size=".025 .305 .41",
            pos=f"{1.28 + side * 0.505} 1.285 .43",
            material="blue",
        )
    SubElement(
        folding, "geom", type="box", size=".48 .025 .41", pos="1.28 1.565 .43", material="blue"
    )
    for key, index, z in (("bottom", 0, 0.28), ("middle", 1, 0.54), ("top", 2, 0.74)):
        drawer = SubElement(world, "body", name="drawer_" + key)
        SubElement(
            drawer,
            "joint",
            name=f"drawer_{key}_hinge",
            type="slide",
            axis="0 -1 0",
            range="0 .42",
            damping="25",
            frictionloss="1",
        )
        for child in list(world):
            if child.get("name") in {f"cabinet_front_{index}", f"cabinet_pull_{index}"}:
                if child.get("name") == f"cabinet_front_{index}":
                    child.set("size", ".49 .013 .075")
                world.remove(child)
                drawer.append(child)
        SubElement(
            drawer,
            "geom",
            type="box",
            size=".46 .27 .012",
            pos=f"1.28 1.21 {z - 0.095}",
            material="cream",
        )
        for side in (-1, 1):
            SubElement(
                drawer,
                "geom",
                type="box",
                size=".012 .27 .075",
                pos=f"{1.28 + side * 0.46} 1.21 {z - 0.012}",
                material="cream",
            )
        SubElement(
            drawer,
            "geom",
            type="box",
            size=".46 .012 .075",
            pos=f"1.28 1.48 {z - 0.012}",
            material="cream",
        )
    sink = world.find("body[@name='utility_sink']")
    unit = sink.find("geom[@name='sink_unit']")
    sink.remove(unit)
    for side in (-1, 1):
        SubElement(
            sink,
            "geom",
            type="box",
            size=".02 .35 .35",
            pos=f"{side * 0.27} 0 .45",
            material="blue",
        )
    SubElement(sink, "geom", type="box", size=".25 .35 .02", pos="0 0 .12", material="blue")
    leaf = SubElement(sink, "body", name="sink_cabinet_door", pos="-.28 -.39 .47")
    SubElement(
        leaf,
        "joint",
        name="sink_hinge",
        type="hinge",
        axis="0 0 -1",
        range="0 100",
        damping=".3",
        frictionloss=".08",
    )
    for name in ("sink_front", "sink_pull"):
        g = sink.find(f"geom[@name='{name}']")
        sink.remove(g)
        p = [float(v) for v in g.get("pos").split()]
        g.set("pos", f"{p[0] + 0.28} {p[1] + 0.39} {p[2] - 0.47}")
        leaf.append(g)
    tap = SubElement(sink, "body", name="tap_lever", pos=".19 .29 1.12")
    SubElement(tap, "inertial", pos=".04 0 0", mass=".08", diaginertia=".0002 .0002 .0002")
    SubElement(
        tap,
        "joint",
        name="tap_hinge",
        type="hinge",
        axis="0 0 1",
        range="0 80",
        damping=".2",
        armature=".005",
    )
    capsule(tap, "tap_lever_grip", (0, 0, 0), (0.09, 0, 0), 0.012, "metal")

    # Raised fascia details, drawer gaps, door seals and vent patterns.
    for name, cx, front, z in (("wash", -0.66, 0.551, 0.65), ("dry", 0.24, 0.660, 0.64)):
        for i in range(6):
            SubElement(
                world,
                "geom",
                type="box",
                size=".024 .003 .002",
                pos=f"{cx + 0.11 + (i % 3) * 0.026} {front - 0.007} {1.035 - (i // 3) * 0.012}",
                material="light",
                mass="0",
                contype="0",
                conaffinity="0",
                group="1",
            )
        for i in range(7):
            SubElement(
                world,
                "geom",
                type="box",
                size=".022 .003 .003",
                pos=f"{cx - 0.27 + i * 0.035} {front + 0.01} .235",
                material="rubber",
                mass="0",
                contype="0",
                conaffinity="0",
                group="1",
            )
        for side in (-1, 1):
            capsule(
                world,
                f"{name}_front_seam_{side}",
                (cx + side * 0.337, front + 0.025, 0.30),
                (cx + side * 0.337, front + 0.025, 0.94),
                0.0025,
                "metal",
            )
        SubElement(
            world,
            "geom",
            type="box",
            size=".101 .012 .021",
            pos=f"{cx + 0.06} {front} .929",
            material="blue",
            mass="0",
            contype="0",
            conaffinity="0",
            group="1",
        )
    for i, z in enumerate((0.28, 0.54, 0.74)):
        front = world.find(f"body[@name='drawer_{('bottom', 'middle', 'top')[i]}']")
        for sign in (-1, 1):
            capsule(
                front,
                f"folding_door_stile_{i}_{sign}",
                (1.28 + sign * 0.46, 0.895, z - 0.087),
                (1.28 + sign * 0.46, 0.895, z + 0.087),
                0.007,
                "blue_light",
            )
        for sign in (-1, 1):
            capsule(
                front,
                f"folding_door_rail_{i}_{sign}",
                (0.82, 0.895, z + sign * 0.087),
                (1.74, 0.895, z + sign * 0.087),
                0.007,
                "blue_light",
            )
