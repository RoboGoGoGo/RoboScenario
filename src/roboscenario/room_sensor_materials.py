"""Reuse checked browser architecture maps, metric UVs and CAD finish intent.

Mitsuba and Three.js use different BSDF implementations. This adapter preserves
the source geometry/maps/UVs and material factors; it does not claim identical
pixels, measured reflectance or exact glTF volume/occlusion semantics.
"""

import hashlib
import json
from pathlib import Path

import numpy as np


class RoomAppearance:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        raw = (self.folder / "manifest.json").read_bytes()
        self.manifest = json.loads(raw)
        for name, expected in self.manifest["files_sha256"].items():
            path = self.resource(name)
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError("The checked room appearance resource changed: " + name)
        self.document = json.loads(self.resource("scene.gltf").read_text())
        if len(self.document["buffers"]) != 1:
            raise ValueError("Qualify multi-buffer room appearance separately")
        self.buffer = self.resource(self.document["buffers"][0]["uri"]).read_bytes()
        self.architecture = {
            row["native_geom_id"]: row["node"]
            for row in self.manifest.get("architectural_appearance", {}).get("authored", [])
        }
        self.material_by_geom = {}
        for row in self.manifest["surface_records"]:
            node = self.document["nodes"][row["node"]]
            primitives = self.document["meshes"][node["mesh"]]["primitives"]
            if len(primitives) == 1:
                material = primitives[0]["material"]
                if self.document["materials"][material].get("name", "").startswith("cad_"):
                    self.material_by_geom[row["native_geom_id"]] = material
        self.identity = dict(
            artifact_manifest_sha256=hashlib.sha256(raw).hexdigest(),
            architectural_surfaces=len(self.architecture),
            cad_finish_geometries=len(self.material_by_geom),
            source_texture_resolution_preserved=True,
            source_architectural_uvs_preserved=True,
            shading_backend="Mitsuba principled / thin dielectric",
            pixel_parity_with_browser_qualified=False,
            gltf_volume_absorption_and_baked_occlusion_reproduced=False,
        )

    def resource(self, name):
        path = (self.folder / name).resolve()
        if not path.is_relative_to(self.folder) or not path.is_file():
            raise ValueError("Keep room appearance resources inside their checked artifact")
        return path

    def attribute(self, index):
        accessor = self.document["accessors"][index]
        block = self.document["bufferViews"][accessor["bufferView"]]
        if accessor["componentType"] != 5126 or "byteStride" in block or "sparse" in accessor:
            raise ValueError("Qualify strided, sparse or non-float room attributes separately")
        width = {"VEC2": 2, "VEC3": 3, "VEC4": 4}[accessor["type"]]
        return np.frombuffer(
            self.buffer,
            dtype="<f4",
            count=accessor["count"] * width,
            offset=block.get("byteOffset", 0) + accessor.get("byteOffset", 0),
        ).reshape(-1, width)

    def texture(self, mi, info, *, channel=None, factor=1):
        from PIL import Image

        if info.get("texCoord", 0) != 0:
            raise ValueError("Qualify additional texture coordinate sets separately")
        image = self.document["images"][self.document["textures"][info["index"]]["source"]]
        transform = info.get("extensions", {}).get("KHR_texture_transform", {})
        if transform.get("rotation", 0) or transform.get("texCoord", 0):
            raise ValueError("Qualify rotated or alternative-UV textures separately")
        uv = mi.ScalarTransform3f.translate(
            transform.get("offset", [0, 0])
        ) @ mi.ScalarTransform3f.scale(transform.get("scale", [1, 1]))
        with Image.open(self.resource(image["uri"])) as source:
            pixels = np.asarray(source.convert("RGB"), dtype=np.float32) / 255
        if channel is None:
            pixels = np.where(pixels <= 0.04045, pixels / 12.92, ((pixels + 0.055) / 1.055) ** 2.4)
        else:
            pixels = pixels[..., channel]
        pixels = pixels * np.asarray(factor, dtype=np.float32)
        return dict(
            type="bitmap", bitmap=mi.Bitmap(np.ascontiguousarray(pixels)), raw=True, to_uv=uv
        )

    def material(self, mi, index):
        original = self.document["materials"][index]
        pbr = original["pbrMetallicRoughness"]
        extensions = original.get("extensions", {})
        color = pbr.get("baseColorFactor", [1, 1, 1, 1])
        transmission = extensions.get("KHR_materials_transmission", {}).get("transmissionFactor", 0)
        if transmission or color[3] < 0.95:
            return mi.load_dict(
                dict(
                    type="thindielectric",
                    int_ior=extensions.get("KHR_materials_ior", {}).get("ior", 1.5),
                )
            )
        material = dict(
            type="principled",
            base_color=dict(type="rgb", value=color[:3]),
            roughness=pbr.get("roughnessFactor", 1),
            metallic=pbr.get("metallicFactor", 1),
        )
        if "baseColorTexture" in pbr:
            material["base_color"] = self.texture(mi, pbr["baseColorTexture"], factor=color[:3])
        if "metallicRoughnessTexture" in pbr:
            for key, channel, factor in (
                ("roughness", 1, pbr.get("roughnessFactor", 1)),
                ("metallic", 2, pbr.get("metallicFactor", 1)),
            ):
                material[key] = self.texture(
                    mi, pbr["metallicRoughnessTexture"], channel=channel, factor=factor
                )
        coat = extensions.get("KHR_materials_clearcoat")
        if coat:
            material.update(
                clearcoat=coat.get("clearcoatFactor", 0),
                clearcoat_gloss=1 - coat.get("clearcoatRoughnessFactor", 0),
            )
        if "normalTexture" in original:
            info = original["normalTexture"]
            # Data maps remain linear; preserve the original full-resolution bytes.
            image = self.document["images"][self.document["textures"][info["index"]]["source"]]
            transform = info.get("extensions", {}).get("KHR_texture_transform", {})
            material = dict(
                type="normalmap",
                normalmap=dict(
                    type="bitmap",
                    filename=str(self.resource(image["uri"])),
                    raw=True,
                    to_uv=mi.ScalarTransform3f.scale(transform.get("scale", [1, 1])),
                ),
                bsdf=material,
            )
        return mi.load_dict(dict(type="twosided", bsdf=material))


def detailed_tracer_type(appearance):
    from .room_pbr import RoomPathTracer

    class DetailedRoomPathTracer(RoomPathTracer):
        def __init__(self, *args, **kwargs):
            self.appearance, self.detailed_materials = appearance, {}
            super().__init__(*args, **kwargs)

        def appearance_material(self, index):
            if index not in self.detailed_materials:
                self.detailed_materials[index] = self.appearance.material(self.mi, index)
            return self.detailed_materials[index]

        def material(self, geom):
            if self.appearance is not None and geom in self.appearance.material_by_geom:
                return self.appearance_material(self.appearance.material_by_geom[geom])
            return super().material(geom)

        def shape(self, geom):
            if self.appearance is None or geom not in self.appearance.architecture:
                shapes = super().shape(geom)
                if int(self.model.geom_type[geom]) == int(self.mj.mjtGeom.mjGEOM_CYLINDER):
                    # Mitsuba cylinders are open; native cylinders have end caps.
                    # Omitting them lets rays and light pass through solid lids.
                    radius, half = self.model.geom_size[geom, :2]
                    transform = self.mi.ScalarTransform4f
                    for side in (-1, 1):
                        shapes[f"end_{side}"] = dict(
                            type="disk",
                            to_world=transform.translate([0, 0, float(side * half)])
                            @ transform.rotate([1, 0, 0], 180 if side < 0 else 0)
                            @ transform.scale([float(radius), float(radius), 1]),
                            bsdf=self.material(geom),
                        )
                return shapes
            node = self.appearance.document["nodes"][self.appearance.architecture[geom]]
            primitives = self.appearance.document["meshes"][node["mesh"]]["primitives"]
            shapes = {}
            for i, primitive in enumerate(primitives):
                if primitive.get("mode", 4) != 4 or "indices" in primitive:
                    raise ValueError("Use the checked unindexed native architectural triangles")
                attributes = primitive["attributes"]
                positions = self.appearance.attribute(attributes["POSITION"])
                normals = self.appearance.attribute(attributes["NORMAL"])
                uv = self.appearance.attribute(attributes["TEXCOORD_0"])
                props = self.mi.Properties()
                props["bsdf"] = self.appearance_material(primitive["material"])
                mesh = self.mi.Mesh(
                    f"architecture_{geom}_{i}",
                    len(positions),
                    len(positions) // 3,
                    props,
                    has_vertex_normals=True,
                    has_vertex_texcoords=True,
                )
                params = self.mi.traverse(mesh)
                params["vertex_positions"] = positions.ravel()
                params["vertex_normals"] = normals.ravel()
                params["vertex_texcoords"] = uv.ravel()
                params["faces"] = np.arange(len(positions), dtype=np.uint32)
                params.update()
                shapes[f"part_{i}"] = mesh
            return shapes

    return DetailedRoomPathTracer
