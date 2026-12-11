"""Private exact-mesh native-scene bridge to standard glTF PBR rendering.

This exports native geometry and observed poses, not an alternative physics
scene. Imported visual triangles/UVs/normals are retained, analytic primitives
declare their tessellation error, and original appearance maps are preserved.
"""

import hashlib
import io
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from .native_visual_surface import mesh_surface, primitive_surface, shell_surface
from .room_pbr import detail_surface_maps, flex_material_groups


class NativeGLTF:
    def __init__(self, model, data, output):
        self.model, self.data, self.output = model, data, Path(output)
        self.output.mkdir(parents=True, exist_ok=False)
        self.doc = dict(
            asset=dict(version="2.0", generator="RoboScenario native PBR bridge"),
            scene=0, scenes=[dict(nodes=[0])],
            nodes=[dict(name="Native Z-up to glTF Y-up", rotation=[-2**-0.5, 0, 0, 2**-0.5], children=[])],
            meshes=[], materials=[], images=[], textures=[],
            samplers=[dict(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)],
            accessors=[], bufferViews=[], buffers=[], extensionsUsed=["KHR_texture_transform"],
        )
        self.buffer = bytearray()
        self.materials, self.images, self.surfaces, self.bodies = {}, {}, {}, {}
        self.texture_records, self.surface_records, self.flex_bindings = [], [], []
        self.rod_bindings = []

    def attribute(self, values):
        array = np.asarray(values, dtype="<f4")
        if array.ndim != 2 or array.shape[1] not in (2, 3) or not np.isfinite(array).all():
            raise ValueError("Use finite native surface attributes")
        offset = len(self.buffer)
        self.buffer.extend(array.tobytes())
        self.doc["bufferViews"].append(dict(buffer=0, byteOffset=offset, byteLength=array.nbytes, target=34962))
        index = len(self.doc["accessors"])
        self.doc["accessors"].append(dict(
            bufferView=len(self.doc["bufferViews"])-1, componentType=5126, count=len(array),
            type="VEC"+str(array.shape[1]), min=array.min(0).tolist(), max=array.max(0).tolist(),
        ))
        return index

    def image(self, image, *, source=None, role="color"):
        if isinstance(image, Path):
            payload = image.read_bytes()
            with Image.open(image) as original:
                dimensions = list(original.size)
        else:
            stream = io.BytesIO()
            image.save(stream, format="PNG")
            payload, dimensions = stream.getvalue(), list(image.size)
        digest = hashlib.sha256(payload).hexdigest()
        if digest in self.images:
            return self.images[digest]
        name = "texture-"+digest+".png"
        (self.output / name).write_bytes(payload)
        self.doc["images"].append(dict(uri=name))
        index = len(self.doc["textures"])
        self.doc["textures"].append(dict(source=len(self.doc["images"])-1, sampler=0))
        self.images[digest] = index
        self.texture_records.append(dict(uri=name, sha256=digest, dimensions=dimensions, role=role, source=source, resampled=False))
        return index

    def texture_info(self, index, repeat):
        return dict(index=index, extensions={"KHR_texture_transform":dict(scale=np.asarray(repeat).tolist())})

    def material(self, mid, rgba):
        m = self.model
        key = int(mid), tuple(rgba)
        if key in self.materials:
            return self.materials[key]
        name = m.material(mid).name if mid >= 0 else "native-unassigned"
        repeat = m.mat_texrepeat[mid] if mid >= 0 else np.ones(2)
        roughness = float(np.clip(1-m.mat_shininess[mid], 0.18, 0.95)) if mid >= 0 else 0.75
        pbr = dict(baseColorFactor=np.asarray(rgba).tolist(), metallicFactor=0, roughnessFactor=roughness)
        material = dict(name=name, pbrMetallicRoughness=pbr, doubleSided=True)
        if rgba[3] < 0.95:
            material["alphaMode"] = "BLEND"
        if mid >= 0:
            valid = m.mat_texid[mid][m.mat_texid[mid] >= 0]
            if len(valid):
                tid = int(valid[0])
                width, height, channels, start = (int(getattr(m, "tex_"+field)[tid]) for field in ("width", "height", "nchannel", "adr"))
                pixels = m.tex_data[start:start+width*height*channels].reshape(height, width, channels)
                if int(m.tex_type[tid]) != 0:
                    raise ValueError("Qualify non-2D material textures before PBR export")
                pbr["baseColorTexture"] = self.texture_info(self.image(Image.fromarray(pixels.squeeze()), source="native tex_data:"+str(tid)), repeat)
            normal, rough = detail_surface_maps(name or "")
            if name in ("terry_cloth", "laundry_terry"):
                from .material_appearance import TERRY_ROOT

                normal, rough = TERRY_ROOT / "normal.png", TERRY_ROOT / "roughness.png"
            if normal is not None:
                material["normalTexture"] = self.texture_info(self.image(normal, source=str(normal), role="normal"), repeat)
            if rough is not None:
                pbr["metallicRoughnessTexture"] = self.texture_info(self.image(rough, source=str(rough), role="roughness-metallic"), repeat)
                pbr["roughnessFactor"] = 1
                # Scanned packed maps have blue metallic. The native towel's
                # original grayscale roughness is nonmetallic, with no repack.
                pbr["metallicFactor"] = 0 if name in ("terry_cloth", "laundry_terry") else 1
        index = len(self.doc["materials"])
        self.doc["materials"].append(material)
        self.materials[key] = index
        return index

    def surface(self, key, arrays):
        if key in self.surfaces:
            return self.surfaces[key]
        positions, normals, uv = arrays
        if positions.shape != normals.shape or len(positions) % 3:
            raise ValueError("Retain native triangle corner indexing")
        attributes = dict(POSITION=self.attribute(positions), NORMAL=self.attribute(normals))
        if uv is not None:
            attributes["TEXCOORD_0"] = self.attribute(uv)
        self.surfaces[key] = attributes
        return attributes

    def body(self, identity):
        if identity not in self.bodies:
            index = len(self.doc["nodes"])
            quat = self.data.xquat[identity]
            self.doc["nodes"].append(dict(
                name=self.model.body(identity).name or "body:"+str(identity),
                translation=self.data.xpos[identity].tolist(), rotation=quat[[1, 2, 3, 0]].tolist(),
                children=[], extras=dict(native_body_id=identity),
            ))
            self.doc["nodes"][0]["children"].append(index)
            self.bodies[identity] = index
        return self.bodies[identity]

    def add_geom(self, g):
        m = self.model
        mid = int(m.geom_matid[g])
        rgba = m.geom_rgba[g]
        if mid >= 0 and np.array_equal(rgba, [0.5, 0.5, 0.5, 1]):
            rgba = m.mat_rgba[mid]
        if rgba[3] <= 0:
            return
        name = m.geom(g).name or "geom:"+str(g)
        kind = int(m.geom_type[g])
        import mujoco

        if kind == mujoco.mjtGeom.mjGEOM_MESH:
            mesh = int(m.geom_dataid[g])
            key = ("mesh", mesh)
            arrays = None if key in self.surfaces else mesh_surface(m, mesh)
            record = dict(source="native imported mesh", source_mesh_id=mesh, source_faces=int(m.mesh_facenum[mesh]), decimated=False)
        else:
            uniform = bool(mid >= 0 and m.mat_texuniform[mid])
            key = ("primitive", kind, tuple(m.geom_size[g]), uniform)
            arrays = None if key in self.surfaces else primitive_surface(kind, m.geom_size[g], uniform_uv=uniform)
            record = dict(source="native analytic primitive", sagitta_m=0.0001)
        attributes = self.surfaces[key] if arrays is None else self.surface(key, arrays)
        primitive = dict(attributes=attributes, material=self.material(mid, rgba), mode=4)
        mesh_index = len(self.doc["meshes"])
        self.doc["meshes"].append(dict(name=name, primitives=[primitive]))
        node = len(self.doc["nodes"])
        self.doc["nodes"].append(dict(
            name=name, mesh=mesh_index, translation=m.geom_pos[g].tolist(),
            rotation=m.geom_quat[g][[1, 2, 3, 0]].tolist(), extras=dict(native_geom_id=g),
        ))
        self.doc["nodes"][self.body(int(m.geom_bodyid[g]))]["children"].append(node)
        count = self.doc["accessors"][attributes["POSITION"]]["count"]
        self.surface_records.append(dict(native_geom_id=g, node=node, faces=count//3, **record))

    def add_rod(self, f):
        import mujoco

        from .native_rod_visual import rod_nodes, segment_pose

        m = self.model
        points,edges,radius = rod_nodes(m,self.data,f)
        groups = flex_material_groups(m,f)
        if len(groups) != 1:
            raise ValueError("Qualify multiple-material native rods separately")
        mid = groups[0][0]
        material = self.material(mid,m.mat_rgba[mid] if mid>=0 else m.flex_rgba[f])
        meshes = {}
        for kind,geom,size in (
            ("node",mujoco.mjtGeom.mjGEOM_SPHERE,[radius,0,0]),
            ("edge",mujoco.mjtGeom.mjGEOM_CYLINDER,[radius,.5,0]),
        ):
            arrays = primitive_surface(geom,size)
            attributes = self.surface(("rod",f,kind),arrays)
            meshes[kind] = len(self.doc["meshes"])
            self.doc["meshes"].append(dict(name=f"native rod {f} {kind}",primitives=[dict(attributes=attributes,material=material,mode=4)]))
        name = mujoco.mj_id2name(m,mujoco.mjtObj.mjOBJ_FLEX,f) or "flex:"+str(f)
        nodes,cylinders = [],[]
        for vertex,p in enumerate(points):
            index = len(self.doc["nodes"])
            self.doc["nodes"].append(dict(name=f"{name}/node-{vertex}",mesh=meshes["node"],translation=p.tolist(),extras=dict(native_rod_node=dict(flex=f,vertex=vertex))))
            self.doc["nodes"][0]["children"].append(index)
            nodes.append(index)
        for edge,(a,b) in enumerate(edges):
            index = len(self.doc["nodes"])
            self.doc["nodes"].append(dict(name=f"{name}/edge-{edge}",mesh=meshes["edge"],**segment_pose(points[a],points[b]),extras=dict(native_rod_edge=dict(flex=f,vertices=[int(a),int(b)]))))
            self.doc["nodes"][0]["children"].append(index)
            cylinders.append(index)
        self.rod_bindings.append(dict(native_flex_id=f,radius_m=radius,node_spheres=nodes,edge_cylinders=cylinders,edge_vertex_ids=edges.tolist(),sagitta_m=.0001,twist_appearance_qualified=False))

    def export(self):
        import mujoco

        m = self.model
        if m.nskin:
            raise ValueError("Qualify native skinned visuals before exporting this profile")
        for g in range(m.ngeom):
            if m.geom_group[g] != 3:
                self.add_geom(g)
        for f in range(m.nflex):
            if m.flex_dim[f] == 1:
                self.add_rod(f)
                continue
            if m.flex_dim[f] != 2:
                raise ValueError("Qualify native volumes before exporting this profile")
            for mid, elements in flex_material_groups(m, f):
                p, n, uv, faces = shell_surface(m, self.data, f, elements)
                attributes = self.surface(("flex", f, mid), (p, n, uv))
                index = len(self.doc["meshes"])
                material = self.material(mid, m.mat_rgba[mid] if mid >= 0 else m.flex_rgba[f])
                name = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_FLEX, f) or "flex:"+str(f)
                self.doc["meshes"].append(dict(name=name, primitives=[dict(attributes=attributes, material=material, mode=4)]))
                node = len(self.doc["nodes"])
                self.doc["nodes"].append(dict(name=name, mesh=index, extras=dict(native_flex_id=f)))
                self.doc["nodes"][0]["children"].append(node)
                self.flex_bindings.append(dict(native_flex_id=f, node=node, elements=elements.tolist(), corner_vertex_ids=faces.ravel().tolist()))
        cameras = []
        for c in range(m.ncam):
            cameras.append(dict(name=m.camera(c).name, position_m=self.data.cam_xpos[c].tolist(), rotation_matrix=self.data.cam_xmat[c].reshape(3, 3).tolist(), yfov_rad=float(np.deg2rad(m.cam_fovy[c]))))
        self.doc["buffers"] = [dict(uri="scene.bin", byteLength=len(self.buffer))]
        (self.output / "scene.bin").write_bytes(self.buffer)
        (self.output / "scene.gltf").write_text(json.dumps(self.doc, separators=(",", ":")) + "\n")
        sources = Path(__file__).parent
        (self.output / "sources").mkdir()
        for name in ("native_gltf.py", "native_visual_surface.py", "native_rod_visual.py"):
            shutil.copy2(sources / name, self.output / "sources" / name)
        result = dict(
            schema="roboscenario-native-pbr-bridge-v1", native_time_s=float(self.data.time),
            native_geometry=m.ngeom, visible_geometry=len(self.surface_records),
            surface_records=self.surface_records, textures=self.texture_records,
            body_nodes={str(k):v for k, v in self.bodies.items()}, flex_bindings=self.flex_bindings,rod_bindings=self.rod_bindings,
            cameras=cameras, source_visual_decimation=False, physics_changed=False,
            renderer_qualified=False, robot_camera_observations_qualified=False,
            generated_episodes=0, recording=False,
        )
        result["files_sha256"] = {
            str(path.relative_to(self.output)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.output.rglob("*") if path.is_file()
        }
        (self.output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
        return result
