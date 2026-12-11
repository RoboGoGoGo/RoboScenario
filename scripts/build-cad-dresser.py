"""Author an editable BREP dresser and export separate CAD links for MuJoCo.

CAD uses millimetres. The assembly manifest and native meshes use SI units.
Densities and joint friction are declared assumptions, not measurements.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import build123d as cad
import numpy as np


def box(size, center, radius=1.0):
    shape = cad.Box(*size)
    if radius:
        shape = cad.fillet(shape.edges(), radius)
    return shape.moved(cad.Location(center))


def mesh_file(shape, path):
    from cad_tessellation import mesh_file as export_mesh

    return export_mesh(shape, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    (out / "visual").mkdir()
    (out / "cad").mkdir()
    parts = []
    links = []
    assembly = []
    densities = {"oak": 650.0, "steel": 7850.0}
    materials = {
        "oak": dict(rgba=[0.72, 0.57, 0.38, 1], specular=0.12, shininess=0.08),
        "steel": dict(rgba=[0.57, 0.59, 0.60, 1], specular=0.7, shininess=0.6),
    }
    texture = (
        Path(__file__).resolve().parents[2]
        / "robogogogo/runs/workbench/vendor/robocasa/robocasa/models/assets/textures/wood/warm_wood_grain.png"
    )
    if texture.is_file():
        shutil.copy2(texture, out / "oak.png")
        materials["oak"].update(
            texture="oak.png",
            license="CC-BY-4.0",
            source="RoboCasa asset pack",
            source_url="https://github.com/robocasa/robocasa",
        )

    def link(name, position, joint, items):
        masses = []
        centers = []
        inertias = []
        names = []
        cad_parts = []
        for label, shape, material, collisions in items:
            assert shape.is_valid and shape.volume > 0, label
            key = name + "-" + label
            shape.label = key
            shape.color = cad.Color("burlywood" if material == "oak" else "silver")
            cad.export_step(shape, out / "cad" / (key + ".step"))
            triangles = mesh_file(shape, out / "visual" / (key + ".obj"))
            density = densities[material]
            mass = shape.volume * 1e-9 * density
            center = np.array(tuple(shape.center(cad.CenterOf.MASS))) * 0.001
            inertia = np.array(shape.matrix_of_inertia) * 1e-15 * density
            masses.append(mass)
            centers.append(center)
            inertias.append(inertia)
            names.append(key)
            cad_parts.append(shape)
            parts.append(
                dict(
                    name=key,
                    mesh="visual/" + key + ".obj",
                    cad_file="cad/" + key + ".step",
                    material=material,
                    faces=triangles,
                    volume_m3=shape.volume * 1e-9,
                    mass_kg=mass,
                    center_of_mass_m=center.tolist(),
                    inertia_kg_m2=inertia.tolist(),
                    collision=collisions,
                )
            )
        mass = sum(masses)
        center = np.average(centers, axis=0, weights=masses)
        inertia = np.zeros((3, 3))
        for m, c, i in zip(masses, centers, inertias):
            d = c - center
            inertia += i + m * (np.dot(d, d) * np.eye(3) - np.outer(d, d))
        links.append(
            dict(
                name=name,
                parent=None if joint is None else "dresser",
                position_m=position,
                joint=joint,
                parts=names,
                mass_kg=mass,
                center_of_mass_m=center.tolist(),
                inertia_kg_m2=inertia.tolist(),
            )
        )
        group = cad.Compound(label=name, children=cad_parts)
        group.location = cad.Location(np.asarray(position) * 1000)
        assembly.append(group)

    def panel(name, size, center, radius=1.0, material="oak"):
        return (
            name,
            box(size, center, radius),
            material,
            [
                dict(
                    type="box",
                    pos_m=(np.array(center) * 0.001).tolist(),
                    half_size_m=(np.array(size) * 0.0005).tolist(),
                )
            ],
        )

    frame = [
        panel("left-side", (18, 650, 755), (-501, 0, 457.5)),
        panel("right-side", (18, 650, 755), (501, 0, 457.5)),
        panel("back", (984, 18, 755), (0, 316, 457.5)),
        panel("bottom", (984, 614, 18), (0, 0, 106)),
        panel("top", (1050, 680, 30), (0, 0, 850), 2.0),
    ]
    for x in (-445, 445):
        for y in (-260, 260):
            frame.append(panel(f"foot-{x}-{y}", (52, 52, 97), (x, y, 48.5), 3.0))
    for i, z in enumerate((240, 480, 720)):
        for sign in (-1, 1):
            frame.append(
                panel(f"guide-{i}-{sign}", (10, 540, 18), (sign * 482, 0, z - 65), 0.5, "steel")
            )
    link("dresser", [0, 0, 0], None, frame)
    for name, z in [("bottom", 0.24), ("middle", 0.48), ("top", 0.72)]:
        items = [
            panel("floor", (940, 620, 8), (0, -25, -90), 0.5),
            panel("left-wall", (12, 620, 188), (-464, -25, 8), 0.7),
            panel("right-wall", (12, 620, 188), (464, -25, 8), 0.7),
            panel("back", (916, 12, 188), (0, 279, 8), 0.7),
        ]
        # A real recessed panel: four frame rails surround a thinner centre.
        for sign in (-1, 1):
            items.append(panel(f"front-stile-{sign}", (40, 18, 236), (sign * 465, -344, -5), 1.5))
            items.append(
                panel(f"front-rail-{sign}", (890, 18, 26), (0, -344, -5 + sign * 105), 1.5)
            )
        items.append(panel("front-panel", (890, 8, 184), (0, -339, -5), 0.7))
        for x in (-65, 65):
            # Cylinder's local Z rotates to the Y direction; the hand clearance
            # between the pull and the panel is explicit geometry.
            shape = cad.Cylinder(5, 35).rotate(cad.Axis.X, 90).moved(cad.Location((x, -369, -5)))
            items.append(
                (
                    f"pull-post-{x}",
                    shape,
                    "steel",
                    [
                        dict(
                            type="cylinder",
                            pos_m=[x * 0.001, -0.369, -0.005],
                            radius_m=0.005,
                            half_length_m=0.0175,
                            axis=[0, 1, 0],
                        )
                    ],
                )
            )
        shape = cad.Cylinder(6, 150).rotate(cad.Axis.Y, 90)
        shape = cad.fillet(shape.edges().filter_by(cad.GeomType.CIRCLE), 1.5).moved(
            cad.Location((0, -386.5, -5))
        )
        items.append(
            (
                "handle",
                shape,
                "steel",
                [
                    dict(
                        type="cylinder",
                        pos_m=[0, -0.3865, -0.005],
                        radius_m=0.006,
                        half_length_m=0.075,
                        axis=[1, 0, 0],
                    )
                ],
            )
        )
        link(
            "dresser-" + name,
            [0, 0, z],
            dict(
                type="slide",
                axis=[0, -1, 0],
                range=[0, 0.38],
                damping=6.0,
                frictionloss=0.6,
                armature=0.02,
            ),
            items,
        )
    cad.export_step(
        cad.Compound(label="CAD dresser assembly", children=assembly), out / "assembly.step"
    )
    manifest = dict(
        format="roboscenario-cad-assembly-v1",
        asset="cad-dresser-v1",
        license="Apache-2.0",
        units="m",
        cad_units="mm",
        cad_sources=["assembly.step"],
        authoring=dict(
            kernel="OpenCascade",
            build123d=cad.__version__,
            tessellation_linear_mm=0.12,
            tessellation_angular_rad=0.10,
            tessellation_relative=False,
            surface_normals="analytic CAD surface normals",
            tessellator_sha256=hashlib.sha256(
                Path(__file__).with_name("cad_tessellation.py").read_bytes()
            ).hexdigest(),
            source_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        ),
        materials=materials,
        densities_kg_m3=densities,
        parts=parts,
        links=links,
        physics_scope="Exact CAD solid mass properties with authored densities. Ideal prismatic guides; friction/damping are authored. No robot qualification.",
        qualification=dict(native=False, robot=False),
        files={
            str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in out.rglob("*")
            if p.is_file()
        },
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                output=str(out),
                parts=len(parts),
                visual_triangles=sum(p["faces"] for p in parts),
                link_masses_kg={link["name"]: link["mass_kg"] for link in links},
                recording=False,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
