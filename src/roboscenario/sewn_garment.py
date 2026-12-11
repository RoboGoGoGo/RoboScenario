"""Private area-weighted native cloth asset from an authored CAD cutting pattern."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def numbers(values):
    return " ".join(format(float(v), ".17g") for v in np.asarray(values).ravel())


def read_garment(folder=None):
    folder = Path(folder or ROOT / "runs/asset-candidates/sewn-cotton-tee-v1").resolve()
    receipt = json.loads((folder / "manifest.json").read_text())
    if (
        receipt.get("format") != "roboscenario-sewn-garment-v1"
        or receipt.get("openings") != 4
        or receipt.get("pinned_nodes") != 0
    ):
        raise ValueError("Choose a declared unpinned four-opening sewn garment")
    for name, digest in receipt["files"].items():
        path = (folder / name).resolve()
        if (
            not path.is_relative_to(folder)
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError("Garment source checksum mismatch")
    with np.load(folder / "garment.npz", allow_pickle=False) as source:
        mesh = {key: source[key].copy() for key in source.files}
    vertices, faces, masses = mesh["vertices_m"], mesh["triangles"], mesh["vertex_mass_kg"]
    if (
        not np.isfinite(vertices).all()
        or not np.isfinite(masses).all()
        or (masses <= 0).any()
        or not np.isclose(masses.sum(), receipt["mass_kg"], rtol=1e-12)
    ):
        raise ValueError("Garment source must retain finite positive area-lumped mass")
    if (
        vertices.shape != (len(masses), 3)
        or faces.shape != (receipt["triangles"], 3)
        or faces.min() < 0
        or faces.max() >= len(vertices)
    ):
        raise ValueError("Garment mesh indexing differs from its declared source")
    return mesh, receipt


def native_garment_xml(output, *, folder=None, timestep=0.001):
    """Compile once, then author the exact per-node masses into portable XML.

    No executing model is patched. Macro compilation supplies native 4.1 flex
    syntax; the final model includes explicit lumped masses and unpinned nodes.
    """
    import mujoco

    if mujoco.__version__ != "4.1.0":
        raise ValueError("Use the isolated native MuJoCo 4.1 garment worker")
    if timestep not in (0.0005, 0.001):
        raise ValueError("Choose a declared garment diagnostic timestep")
    output = Path(output)
    mesh, receipt = read_garment(folder)
    surface = ROOT / "src/roboscenario/assets/material_detail/cotton_jersey"
    material = json.loads((surface / "manifest.json").read_text())
    for name, record in material["source_maps"].items():
        if hashlib.sha256((surface / name).read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("Cotton-jersey source maps changed")
    root = ET.Element("mujoco", model="sewn-cotton-tee")
    ET.SubElement(root, "compiler", angle="radian", autolimits="true")
    ET.SubElement(
        root,
        "option",
        timestep=str(timestep),
        integrator="discrete",
        solver="Newton",
        jacobian="sparse",
        iterations="150",
    )
    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "global", offwidth="960", offheight="600")
    assets = ET.SubElement(root, "asset")
    ET.SubElement(
        assets, "texture", name="cotton_jersey", type="2d", file=str(surface / "color.png")
    )
    ET.SubElement(
        assets,
        "material",
        name="cotton_jersey",
        texture="cotton_jersey",
        texrepeat=numbers(np.array([880, 650]) / material["dimensions_mm"]),
        specular=".03",
        rgba="1 1 1 1",
    )
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(world, "light", pos="0 -1 2", dir="0 .5 -1", diffuse=".8 .8 .8")
    ET.SubElement(
        world,
        "geom",
        name="floor",
        type="box",
        pos="0 0 -.03",
        size="1 1 .03",
        rgba=".18 .22 .25 1",
        friction=".7 .01 .001",
    )
    ET.SubElement(
        world, "camera", name="overview", pos="1 -1 1.4", xyaxes=".707 .707 0 -.45 .45 .77"
    )
    ET.SubElement(world, "camera", name="top", pos="0 0 1.5", xyaxes="1 0 0 0 1 0")
    body = ET.SubElement(world, "body", name="cotton-tee", pos="0 0 .35")
    flex = ET.SubElement(
        body,
        "flexcomp",
        name="cotton_tee",
        type="direct",
        dim="2",
        point=numbers(mesh["vertices_m"]),
        element=" ".join(map(str, mesh["triangles"].ravel())),
        texcoord=numbers(mesh["texcoord"]),
        radius=".0015",
        mass=str(receipt["mass_kg"]),
        material="cotton_jersey",
    )
    ET.SubElement(
        flex,
        "elasticity",
        young="2e6",
        poisson=".3",
        thickness=".0006",
        elastic2d="bend",
        damping=".03",
    )
    ET.SubElement(
        flex, "edge", equality="true", solref="-100000000 -20000", solimp=".9999 .9999 .0001"
    )
    ET.SubElement(
        flex,
        "contact",
        selfcollide="auto",
        passive="true",
        condim="3",
        friction=".7 .01 .001",
        solref=".004 1",
        solimp=".99 .999 .0001",
    )
    source_xml = ET.tostring(root, encoding="unicode")
    model = mujoco.MjModel.from_xml_string(source_xml)
    canonical = output / "uniform-macro.xml"
    mujoco.mj_saveLastXML(str(canonical), model)
    root = ET.parse(canonical).getroot()
    first, count = int(model.flex_vertadr[0]), int(model.flex_vertnum[0])
    ids = model.flex_vertbodyid[first : first + count]
    if count != len(mesh["vertex_mass_kg"]) or not np.all(model.body_dofnum[ids] == 3):
        raise ValueError("Native garment compilation pinned or changed its nodes")
    for body_id, mass in zip(ids, mesh["vertex_mass_kg"]):
        node = root.find(".//body[@name='" + model.body(int(body_id)).name + "']")
        node.set("pos", numbers(model.body_pos[body_id]))
        inertial = node.find("inertial")
        inertial.set("mass", format(float(mass), ".17g"))
        inertial.set(
            "diaginertia", numbers(model.body_inertia[body_id] * mass / model.body_mass[body_id])
        )
    # Native XML serialization uses compact float formatting. Restore all
    # declared UV coordinates after compilation so appearance is not resampled.
    root.find("./deformable/flex").set("texcoord", numbers(mesh["texcoord"]))
    final_xml = ET.tostring(root, encoding="unicode")
    final = mujoco.MjModel.from_xml_string(final_xml)
    np.testing.assert_allclose(final.body_mass[ids], mesh["vertex_mass_kg"], rtol=1e-13)
    np.testing.assert_allclose(final.flex_vert[:count], model.flex_vert[:count], atol=1e-14)
    if not np.isclose(final.body_mass.sum(), receipt["mass_kg"], rtol=1e-12):
        raise ValueError("Compiled garment total mass does not close")
    (output / "model.xml").write_text(final_xml + "\n")
    (output / "macro-source.xml").write_text(source_xml + "\n")
    return final_xml, mesh, receipt, material
