"""Isolated CAD authoring helpers. Runtime simulation never imports this module."""

import hashlib
import json
from pathlib import Path

import build123d as cad
import numpy as np
from cad_tessellation import mesh_file


def panel(name, size, center, material="oak", radius=1):
    shape = cad.Box(*size)
    if radius:
        shape = cad.fillet(shape.edges(), radius)
    shape = shape.moved(cad.Location(center))
    return (
        name,
        shape,
        material,
        [
            dict(
                type="box",
                pos_m=(np.array(center) * 0.001).tolist(),
                half_size_m=(np.array(size) * 0.0005).tolist(),
            )
        ],
    )


def rod(name, radius, length, center, axis="z", material="brass", bevel=0):
    shape = cad.Cylinder(radius, length)
    if bevel:
        shape = cad.fillet(shape.edges().filter_by(cad.GeomType.CIRCLE), bevel)
    if axis == "x":
        shape = shape.rotate(cad.Axis.Y, 90)
    elif axis == "y":
        shape = shape.rotate(cad.Axis.X, 90)
    shape = shape.moved(cad.Location(center))
    return (
        name,
        shape,
        material,
        [
            dict(
                type="cylinder",
                pos_m=(np.array(center) * 0.001).tolist(),
                radius_m=radius * 0.001,
                half_length_m=length * 0.0005,
                axis={"x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1]}[axis],
            )
        ],
    )


class Assembly:
    def __init__(self, output, name, materials, densities):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=False)
        (self.output / "cad").mkdir()
        (self.output / "visual").mkdir()
        self.name, self.materials, self.densities = name, materials, densities
        self.parts, self.links, self.groups = [], [], []

    def link(self, name, parent, position, joint, parts):
        solids, names, properties = [], [], []
        for label, solid, material, collision in parts:
            assert solid.is_valid and solid.volume > 0, label
            key = name + "-" + label
            solid.label = key
            solid.color = cad.Color(*self.materials[material]["rgba"])
            cad.export_step(solid, self.output / "cad" / (key + ".step"))
            faces = mesh_file(solid, self.output / "visual" / (key + ".obj"))
            mass = solid.volume * 1e-9 * self.densities[material]
            center = np.array(tuple(solid.center(cad.CenterOf.MASS))) * 0.001
            inertia = np.array(solid.matrix_of_inertia) * 1e-15 * self.densities[material]
            properties.append((mass, center, inertia))
            self.parts.append(
                dict(
                    name=key,
                    mesh="visual/" + key + ".obj",
                    cad_file="cad/" + key + ".step",
                    material=material,
                    faces=faces,
                    volume_m3=solid.volume * 1e-9,
                    mass_kg=mass,
                    center_of_mass_m=center.tolist(),
                    inertia_kg_m2=inertia.tolist(),
                    collision=collision,
                )
            )
            solids.append(solid)
            names.append(key)
        mass = sum(m for m, _, _ in properties)
        center = sum(m * c for m, c, _ in properties) / mass
        inertia = np.zeros((3, 3))
        for m, c, i in properties:
            offset = c - center
            inertia += i + m * (np.dot(offset, offset) * np.eye(3) - np.outer(offset, offset))
        self.links.append(
            dict(
                name=name,
                parent=parent,
                position_m=position,
                joint=joint,
                parts=names,
                mass_kg=mass,
                center_of_mass_m=center.tolist(),
                inertia_kg_m2=inertia.tolist(),
            )
        )
        group = cad.Compound(label=name, children=solids)
        group.location = cad.Location(np.array(position) * 1000)
        self.groups.append(group)

    def finish(self, source, scope, design):
        cad.export_step(
            cad.Compound(label=self.name, children=self.groups), self.output / "assembly.step"
        )
        manifest = dict(
            format="roboscenario-cad-assembly-v1",
            asset=self.name,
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
                source_script_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),
                helper_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            ),
            materials=self.materials,
            densities_kg_m3=self.densities,
            parts=self.parts,
            links=self.links,
            design=design,
            physics_scope=scope,
            qualification=dict(native=False, robot=False),
            files={
                str(p.relative_to(self.output)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.output.rglob("*")
                if p.is_file()
            },
        )
        (self.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(
            json.dumps(
                dict(
                    output=str(self.output),
                    parts=len(self.parts),
                    visual_triangles=sum(p["faces"] for p in self.parts),
                    masses_kg={p["name"]: p["mass_kg"] for p in self.links},
                    recording=False,
                )
            ),
            flush=True,
        )
