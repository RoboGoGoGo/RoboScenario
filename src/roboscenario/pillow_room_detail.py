"""Full source pillow candidate with separate native concave rigid contacts.

This candidate is not enabled in public rooms until its room interactions pass.
The SDF is a rigid collision approximation, not a deformable fabric model.
"""

import copy
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

PILLOWS = (
    ("sofa-cushion-sage", "throw_pillow_01"),
    ("sofa-cushion-clay", "throw_pillow_02"),
)
PILLOW_CONTACT_BIT = 1 << 27
FURNITURE_CONTACT_BIT = 1 << 28


def add_pillow_furniture_contacts(root, plugin):
    """Use the same furniture hulls with exact SDF gradients only for pillows.

    The newer native mesh/SDF dispatcher uses a ray-based mesh gradient, which
    does not support the checked pillows reliably. Separate collision bits keep
    every original furniture interaction and its mass/inertia unchanged.
    """
    from .room_detail import FURNITURE, ROOT

    metadata = (
        Path(__file__).resolve().parents[2]
        / "runs/asset-candidates/pillow-furniture-halfspaces-v1/halfspaces.json"
    )
    # The standalone contact fixture has no furniture and needs no hull metadata.
    halfspaces = None

    for body_name, slug, _, _ in FURNITURE:
        body = root.find(f".//body[@name='{body_name}']")
        if body is None:
            continue
        if halfspaces is None:
            halfspaces = json.loads(metadata.read_text())["assets"]
        if (
            hashlib.sha256((ROOT / slug / "manifest.json").read_bytes()).hexdigest()
            != halfspaces[slug]["source_manifest_sha256"]
        ):
            raise ValueError("Prepared halfspaces belong to different source furniture.")
        for geom in list(body.findall("geom")):
            if geom.get("type") != "mesh" or "_contact_" not in geom.get("name", ""):
                continue
            if (geom.get("contype", "1"), geom.get("conaffinity", "1")) != ("1", "1"):
                raise ValueError("Preserve the declared furniture collision masks.")
            proxy = copy.deepcopy(geom)
            geom.set("contype", str(FURNITURE_CONTACT_BIT))
            geom.set("conaffinity", str(1 | FURNITURE_CONTACT_BIT))
            name = "pillow_surface_" + geom.get("name")
            proxy.set("name", name)
            proxy.set("type", "sdf")
            proxy.set("mass", "0")
            proxy.set("group", "3")
            proxy.set("rgba", "0 0 0 0")
            proxy.set("contype", "0")
            proxy.set("conaffinity", str(PILLOW_CONTACT_BIT))
            ET.SubElement(proxy, "plugin", instance=name)
            instance = ET.SubElement(plugin, "instance", name=name)
            ET.SubElement(instance, "config", key="convex", value="1")
            mesh = root.find(f"asset/mesh[@name='{geom.get('mesh')}']")
            # Mark the mesh as plugin supplied too. Otherwise newer MuJoCo
            # compilers build an additional native octree for every hull even
            # though its geom already has the explicit exact plugin.
            if mesh.find("plugin") is not None:
                raise ValueError("The furniture contact mesh already has a plugin binding.")
            ET.SubElement(mesh, "plugin", instance=name)
            source = Path(mesh.get("file"))
            data = halfspaces[slug]["contacts"][source.name]
            if hashlib.sha256(source.read_bytes()).hexdigest() != data["source_sha256"]:
                raise ValueError("The source furniture contact mesh changed.")
            if not np.array_equal(
                np.fromstring(mesh.get("scale", "1 1 1"), sep=" "), data["scale_m"]
            ):
                raise ValueError("The source furniture contact scale changed.")
            ET.SubElement(instance, "config", key="planes", value=numbers(data["planes_scaled"]))
            body.append(proxy)


def candidate_asset_root():
    return Path(__file__).resolve().parents[2] / "runs/asset-candidates/room-pillows-sdf-v4"


def numbers(values):
    return " ".join(format(float(value), ".17g") for value in np.asarray(values).ravel())


def import_pillow_sdf_assets(root, *, asset_root=None):
    assets = root.find("asset")
    extension = root.find("extension")
    if extension is None:
        extension = ET.SubElement(root, "extension")
    option = root.find("option")
    if option is None:
        option = ET.SubElement(root, "option")
    option.set("sdf_iterations", "20")
    option.set("sdf_initpoints", "8")
    for body_name, slug in PILLOWS:
        folder = Path(asset_root or candidate_asset_root()) / slug
        raw = (folder / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        plugin_name = manifest.get("collision_type")
        if plugin_name not in ("mujoco.sdf.sdflib", "roboscenario.sdf.mesh"):
            raise ValueError("Prepare the separately measured pillow SDF first.")
        if plugin_name == "roboscenario.sdf.mesh":
            from .mesh_sdf_plugin import load_mesh_sdf_plugin

            load_mesh_sdf_plugin()
        plugin = extension.find(f"plugin[@plugin='{plugin_name}']")
        if plugin is None:
            plugin = ET.SubElement(extension, "plugin", plugin=plugin_name)
        for name, expected in manifest["files"].items():
            if (
                Path(name).name != name
                or hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected
            ):
                raise ValueError("Original pillow asset bytes changed: " + name)
        body = root.find(f".//body[@name='{body_name}']")
        if body is None or body.find("body") is not None:
            raise ValueError("The source pillow needs its own existing movable body.")
        inertial = body.find("inertial")
        mass = (
            float(inertial.get("mass"))
            if inertial is not None
            else sum(float(g.get("mass", "0")) for g in body.findall("geom"))
        )
        if mass <= 0:
            raise ValueError("Preserve a positive declared pillow mass.")
        for child in list(body):
            if child.tag in ("geom", "inertial"):
                body.remove(child)
        inertia = np.asarray(manifest["inertia_per_kg_m2"]) * mass
        ET.SubElement(
            body,
            "inertial",
            mass=str(mass),
            pos=numbers(manifest["center_of_mass_m"]),
            fullinertia=numbers(inertia[[0, 1, 2, 0, 0, 1], [0, 1, 2, 1, 2, 2]]),
        )
        prefix = (
            "detail_" + body_name.replace("-", "_") + "_" + hashlib.sha256(raw).hexdigest()[:12]
        )
        visual, contact = prefix + "_visual_0", prefix + "_contact_0"
        instance = ET.SubElement(plugin, "instance", name=contact)
        ET.SubElement(instance, "config", key="aabb", value="0")
        ET.SubElement(assets, "mesh", name=visual, file=str(folder / "model.obj"))
        mesh = ET.SubElement(
            assets, "mesh", name=contact, file=str(folder / manifest["collision_mesh"])
        )
        ET.SubElement(mesh, "plugin", instance=contact)
        ET.SubElement(assets, "texture", name=visual, type="2d", file=str(folder / "texture.png"))
        ET.SubElement(
            assets, "material", name=visual, texture=visual, specular=".08", shininess=".05"
        )
        ET.SubElement(
            body,
            "geom",
            name=visual,
            type="mesh",
            mesh=visual,
            material=visual,
            contype="0",
            conaffinity="0",
            mass="0",
            group="1",
        )
        geom = ET.SubElement(
            body,
            "geom",
            name=contact,
            type="sdf",
            mesh=contact,
            rgba="0 0 0 0",
            mass="0",
            group="3",
            friction=".7 .015 .002",
            condim="6",
            solref=".025 1",
            solimp=".85 .95 .002",
            priority="1",
            contype=str(PILLOW_CONTACT_BIT),
            conaffinity=str(1 | PILLOW_CONTACT_BIT),
        )
        ET.SubElement(geom, "plugin", instance=contact)
    if plugin.get("plugin") == "roboscenario.sdf.mesh":
        add_pillow_furniture_contacts(root, plugin)
    if root.find(".//body[@name='sofa']") is not None:
        # The second source pillow leans toward its source frame's front edge.
        # Face that lean toward the backrest and move its authored starting frame
        # back onto the seat, before native compilation. Its old procedural
        # placement/orientation makes the complete scan roll to the floor.
        body = root.find(".//body[@name='sofa-cushion-clay']")
        point = np.fromstring(body.get("pos"), sep=" ")
        point[1] += 0.20
        body.set("pos", numbers(point))
        body.attrib.pop("euler", None)
        body.set("quat", "0 0 0 1")
    return root
