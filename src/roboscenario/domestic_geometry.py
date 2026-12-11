"""Original furniture construction with separate visible and contact geometry."""

import hashlib
from math import copysign, cos, pi, sin
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring


def values(v):
    return " ".join(f"{x:.7g}" for x in v)


def _fabric_mesh(vertices, faces, half, exponent):
    """Use surface-aligned UVs and analytic normals on the rounded fabric shell."""
    normals = []
    for point in vertices:
        gradient = [
            copysign(abs(point[k] / half[k]) ** (2 / exponent - 1) / half[k], point[k])
            for k in range(3)
        ]
        length = sum(value * value for value in gradient) ** 0.5
        normals.append(tuple(0.0 if abs(v / length) < 1e-12 else v / length for v in gradient))
    expanded, texcoords, expanded_normals = [], [], []
    for face in faces:
        a, b, c = [vertices[i] for i in face]
        ab, ac = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
        normal = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        first, second = ((1, 2), (0, 2), (0, 1))[max(range(3), key=lambda k: abs(normal[k]))]
        for i in face:
            expanded.append(vertices[i])
            expanded_normals.append(normals[i])
            # Four texture tiles per meter, independent of furniture size.
            texcoords.append((vertices[i][first] * 4, vertices[i][second] * 4))
    return dict(
        vertex=values(tuple(v for point in expanded for v in point)),
        face=" ".join(str(i) for i in range(len(expanded))),
        texcoord=values(tuple(v for point in texcoords for v in point)),
        normal=values(tuple(v for point in expanded_normals for v in point)),
    )


class Builder:
    def __init__(self, name):
        self.root = Element("mujoco", model=name)
        SubElement(self.root, "compiler", angle="degree", autolimits="true")
        SubElement(self.root, "option", timestep=".002", integrator="implicitfast", iterations="80")
        visual = SubElement(self.root, "visual")
        SubElement(visual, "global", offwidth="1280", offheight="800")
        SubElement(visual, "quality", shadowsize="2048", offsamples="4")
        SubElement(
            visual, "headlight", ambient=".35 .35 .35", diffuse=".45 .43 .40", specular=".1 .1 .1"
        )
        defaults = SubElement(self.root, "default")
        SubElement(defaults, "geom", friction=".85 .015 .002", solref=".012 1")
        self.assets = SubElement(self.root, "asset")
        SubElement(
            self.assets,
            "texture",
            name="sky",
            type="skybox",
            builtin="gradient",
            rgb1=".64 .71 .74",
            rgb2=".32 .39 .43",
            width="128",
            height="768",
        )
        self.world = SubElement(self.root, "worldbody")
        self.count = 0
        colors = {
            "wall": ".81 .80 .74 1",
            "cream": ".89 .86 .77 1",
            "white": ".95 .94 .87 1",
            "oak": ".57 .37 .21 1",
            "walnut": ".25 .14 .09 1",
            "sage": ".34 .48 .38 1",
            "linen": ".74 .71 .61 1",
            "clay": ".70 .32 .20 1",
            "navy": ".18 .28 .35 1",
            "gold": ".66 .51 .27 1",
            "metal": ".30 .33 .33 1",
            "black": ".045 .055 .06 1",
            "blue": ".23 .45 .58 1",
            "red": ".69 .18 .14 1",
            "yellow": ".89 .64 .23 1",
            "green": ".24 .42 .22 1",
            "paper": ".91 .87 .75 1",
            "fur": ".51 .31 .17 1",
            "glass": ".40 .58 .61 .4",
            "screen": ".07 .11 .14 1",
        }
        for key, rgba in colors.items():
            SubElement(self.assets, "material", name=key, rgba=rgba, shininess=".15", specular=".2")
        texture_root = (
            Path(__file__).resolve().parents[3]
            / "robogogogo/runs/workbench/vendor/robocasa/robocasa/models/assets/textures/wood"
        )
        for material, filename in (
            ("oak", "warm_wood_grain.png"),
            ("walnut", "walnut_wood_grain.png"),
        ):
            path = texture_root / filename
            if path.is_file():
                SubElement(
                    self.assets, "texture", name=material + "_grain", type="2d", file=str(path)
                )
                node = self.assets.find(f"material[@name='{material}']")
                node.set("texture", material + "_grain")
                node.set("texuniform", "true")
                node.set("texrepeat", "2 2")
                node.set("rgba", "1 1 1 1")
        floor_texture = texture_root / "light_wood_planks_long.png"
        if floor_texture.is_file():
            SubElement(
                self.assets, "texture", name="floor_boards", type="2d", file=str(floor_texture)
            )
            SubElement(
                self.assets,
                "material",
                name="floor_finish",
                texture="floor_boards",
                texuniform="true",
                texrepeat="1 1",
                rgba=".90 .87 .80 1",
            )
        else:
            SubElement(self.assets, "material", name="floor_finish", rgba=".63 .48 .33 1")
        self._fabric_texture = None
        SubElement(
            self.world,
            "light",
            name="daylight",
            pos="-1 -2 5",
            dir=".2 .4 -1",
            diffuse=".8 .78 .70",
            castshadow="true",
        )
        SubElement(
            self.world,
            "light",
            name="fill",
            pos="2 0 4",
            dir="-.5 .1 -1",
            diffuse=".32 .34 .36",
            castshadow="false",
        )

    def fabric(self, color):
        name = "fabric_" + color
        if self.assets.find(f"material[@name='{name}']") is None:
            if self._fabric_texture is None:
                path = Path(__file__).with_name("textures") / "linen-weave.png"
                identity = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
                self._fabric_texture = "fabric_weave_" + identity
                SubElement(
                    self.assets, "texture", name=self._fabric_texture, type="2d", file=str(path)
                )
            base = self.assets.find(f"material[@name='{color}']")
            if base is None:
                raise ValueError("Unknown fabric color: " + color)
            SubElement(
                self.assets,
                "material",
                name=name,
                rgba=base.get("rgba"),
                texture=self._fabric_texture,
                texuniform="true",
                texrepeat="1 1",
                shininess=".02",
                specular=".015",
            )
        return name

    def body(self, name, pos, parent=None, yaw=0):
        return SubElement(
            self.world if parent is None else parent,
            "body",
            name=name,
            pos=values(pos),
            euler=f"0 0 {yaw}",
        )

    def geom(self, body, name, kind, size, pos, mat, *, physical=True, **extra):
        return SubElement(
            body,
            "geom",
            name=name,
            type=kind,
            size=values(size),
            pos=values(pos),
            material=mat,
            **({} if physical else {"contype": "0", "conaffinity": "0", "mass": "0"}),
            **extra,
        )

    def box(self, body, name, pos, half, mat, **kw):
        return self.geom(body, name, "box", half, pos, mat, **kw)

    def rod(self, body, name, a, z, radius, mat, *, physical=True):
        return SubElement(
            body,
            "geom",
            name=name,
            type="capsule",
            fromto=values((*a, *z)),
            size=str(radius),
            material=mat,
            **({} if physical else {"contype": "0", "conaffinity": "0", "mass": "0"}),
        )

    def soft(self, body, name, pos, half, mat, *, physical=True, exponent=0.32, fabric=False):
        if fabric:
            mat = self.fabric(mat)
        self.count += 1
        mesh = name + "_shape_" + str(self.count)
        vertices = []
        faces = []

        def sp(x):
            return copysign(abs(x) ** exponent, x)

        segments, levels = 32, 16
        for j in range(levels + 1):
            v = -pi / 2 + pi * j / levels
            for i in range(segments):
                u = 2 * pi * i / segments
                vertices.append(
                    (
                        half[0] * sp(cos(v)) * sp(cos(u)),
                        half[1] * sp(cos(v)) * sp(sin(u)),
                        half[2] * sp(sin(v)),
                    )
                )
        for j in range(levels):
            for i in range(segments):
                a = j * segments + i
                b = j * segments + (i + 1) % segments
                faces.extend(((a, b, b + segments), (a, b + segments, a + segments)))
        attributes = (
            _fabric_mesh(vertices, faces, half, exponent)
            if fabric
            else dict(
                vertex=values(tuple(v for p in vertices for v in p)),
                face=" ".join(str(x) for f in faces for x in f),
            )
        )
        SubElement(self.assets, "mesh", name=mesh, **attributes)
        SubElement(
            body,
            "geom",
            name=name,
            type="mesh",
            mesh=mesh,
            pos=values(pos),
            material=mat,
            contype="0",
            conaffinity="0",
            mass="0",
            group="1",
        )
        if physical:
            SubElement(
                body,
                "geom",
                name=name + "_contact",
                type="box",
                size=values(tuple(h * 0.94 for h in half)),
                pos=values(pos),
                rgba="0 0 0 0",
                group="3",
            )

    def free(self, name, pos, half, mass, yaw=0):
        body = self.body(name, pos, yaw=yaw)
        SubElement(body, "freejoint", name=name + "_free")
        inertia = [
            mass * (half[1] ** 2 + half[2] ** 2) / 3,
            mass * (half[0] ** 2 + half[2] ** 2) / 3,
            mass * (half[0] ** 2 + half[1] ** 2) / 3,
        ]
        SubElement(
            body,
            "inertial",
            pos=values((0, 0, half[2])),
            mass=str(mass),
            diaginertia=values(inertia),
        )
        return body

    def room(self):
        w = self.world
        self.box(w, "floor", (0, 0, -0.06), (2.4, 2.3, 0.06), "floor_finish")
        self.box(w, "rear_wall", (0, 2.34, 1.45), (2.44, 0.04, 1.45), "wall")
        self.box(w, "left_wall", (-2.44, 0, 1.45), (0.04, 2.3, 1.45), "wall")
        self.box(w, "right_wall", (2.44, 0, 1.45), (0.04, 2.3, 1.45), "wall")
        for x in (-2.395, 2.395):
            self.box(
                w, f"skirting_{x}", (x, 0, 0.065), (0.012, 2.3, 0.065), "white", physical=False
            )
        self.box(w, "back_skirting", (0, 2.29, 0.065), (2.4, 0.012, 0.065), "white", physical=False)
        self.box(
            w, "window_glass", (0.25, 2.285, 1.80), (0.65, 0.009, 0.51), "glass", physical=False
        )
        for x in (-0.44, 0.25, 0.94):
            self.box(
                w,
                f"window_upright_{x}",
                (x, 2.26, 1.8),
                (0.025, 0.027, 0.56),
                "white",
                physical=False,
            )
        for z in (1.24, 1.8, 2.36):
            self.box(
                w,
                f"window_cross_{z}",
                (0.25, 2.26, z),
                (0.715, 0.027, 0.023),
                "white",
                physical=False,
            )
        self.box(w, "window_sill", (0.25, 2.22, 1.21), (0.77, 0.10, 0.025), "white")

    def camera(self, name, target, distance, azimuth, elevation=-25):
        a, e = azimuth * pi / 180, elevation * pi / 180
        offset = (distance * cos(e) * cos(a), distance * cos(e) * sin(a), -distance * sin(e))
        # Camera local +Z faces away from target; local +X is screen right.
        right = (-sin(a), cos(a), 0)
        up = (sin(e) * cos(a), sin(e) * sin(a), cos(e))
        SubElement(
            self.world,
            "camera",
            name=name,
            pos=values(tuple(target[i] + offset[i] for i in range(3))),
            xyaxes=values((*right, *up)),
            fovy="42",
        )

    def xml(self):
        return tostring(self.root, encoding="unicode")
