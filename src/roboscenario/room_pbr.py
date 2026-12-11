"""CPU path tracing of native MuJoCo geometry and camera poses.

This renderer consumes the actual model/state. It does not generate, edit or
replace scene imagery, nor does it change physics. Kept separate from the
qualified fast live renderer while its cost and image parity are measured.
"""

import hashlib
import json
from pathlib import Path

import numpy as np


def detail_surface_maps(name):
    from .laundry_detail import SOURCE_BASKET, SOURCE_BOTTLES
    from .pillow_room_detail import PILLOWS, candidate_asset_root
    from .room_detail import BEDROOM_FURNITURE, FURNITURE, ROOT
    from .source_pillow_detail import candidate_asset_root as convex_pillow_root
    from .storage_scene import FOLDER, NAME, SLUG

    profiles = [
        (body, slug, ROOT)
        for body, slug, _, _ in (*FURNITURE, *BEDROOM_FURNITURE, SOURCE_BASKET, *SOURCE_BOTTLES)
    ]
    profiles.extend((body, slug, candidate_asset_root()) for body, slug in PILLOWS)
    profiles.extend((body, slug, convex_pillow_root()) for body, slug in PILLOWS)
    profiles.append(
        (
            "lamp-rig",
            "desk_lamp_arm_01",
            Path(__file__).resolve().parents[2] / "runs/asset-candidates/room-detail",
        )
    )
    profiles.append((NAME, SLUG, FOLDER.parent))
    for body, slug, asset_root in profiles:
        if not name.startswith("detail_" + body.replace("-", "_") + "_"):
            continue
        folder = asset_root / slug
        try:
            raw = (folder / "manifest.json").read_bytes()
        except FileNotFoundError:
            continue
        prefix = "detail_" + body.replace("-", "_") + "_" + hashlib.sha256(raw).hexdigest()[:12]
        if not name.startswith(prefix + "_visual_"):
            continue
        index = int(name.rsplit("_visual_", 1)[1])
        parts = json.loads(raw)["parts"]
        part = parts[index]
        paths = []
        for key, default in (
            ("normal_texture", f"part-{index:02d}-normal.png"),
            ("metallic_roughness_texture", f"part-{index:02d}-metallic-roughness.png"),
        ):
            filename = part.get(key, default)
            path = (folder / filename).resolve() if filename else None
            if path is not None and not path.is_relative_to(folder.resolve()):
                raise ValueError("Surface maps must remain inside their asset directory.")
            paths.append(path if path is not None and path.is_file() else None)
        return tuple(paths)
    return None, None


def flex_material_groups(model, flex):
    """Return local element indices grouped by material across MuJoCo APIs."""
    count = int(model.flex_elemnum[flex])
    if len(model.flex_matid) == model.nflexelem:
        first = int(model.flex_elemadr[flex])
        materials = np.asarray(model.flex_matid[first : first + count])
    elif len(model.flex_matid) == model.nflex:
        materials = np.full(count, int(model.flex_matid[flex]))
    else:
        raise ValueError("Unsupported native flex material layout")
    return [(int(mid), np.flatnonzero(materials == mid)) for mid in np.unique(materials)]


class RoomPathTracer:
    def __init__(self, model, data, *, width=768, height=512, circular_rods=False):
        import drjit as dr
        import mitsuba as mi
        import mujoco

        # The scalar Embree backend avoids LLVM's large compilation footprint
        # for the many independently articulated shapes in household models.
        mi.set_variant("scalar_rgb")
        dr.set_thread_count(4)
        self.mi, self.mj, self.model, self.data = mi, mujoco, model, data
        self.width, self.height = width, height
        self.materials, self.instances, self.flexes, self.rods, self.bulbs = {}, [], [], [], {}
        self.flex_parts = []
        self.skins = []
        self.skin_scene = None
        self.definition = {
            "type": "scene",
            # Mitsuba 3.9.1's scalar AOV integrator rebuilds a shape-index map
            # for every camera sample, even when indices are not requested.
            # Avoid that overhead in rooms with hundreds of articulated shapes.
            "integrator": {"type": "path", "max_depth": 8},
            "environment": {
                "type": "constant",
                "radiance": {"type": "rgb", "value": [0.35, 0.40, 0.48]},
            },
        }
        # A broad source at the window and a soft interior fill, rather than
        # point-light highlights painted into the image.
        transform = mi.ScalarTransform4f
        fill_height = 2.7
        window_position = [0.25, 2.50, 1.85]
        fill_xy = [0, -1.0]
        ceiling = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "laundry_ceiling")
        if ceiling >= 0:
            fill_height = min(
                fill_height, float(data.geom_xpos[ceiling, 2] - model.geom_size[ceiling, 2] - 0.05)
            )
            window = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "window_panel")
            floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "room_floor")
            if window >= 0:
                window_position = (data.geom_xpos[window] + [0, 0.9, 0]).tolist()
            if floor >= 0:
                fill_xy = (data.geom_xpos[floor, :2] + [0, -1]).tolist()
        self.definition["window_light"] = {
            "type": "rectangle",
            "to_world": transform.translate(window_position)
            @ transform.rotate([1, 0, 0], 90)
            @ transform.scale([0.6, 0.45, 1]),
            "emitter": {"type": "area", "radiance": {"type": "rgb", "value": [9, 8.5, 7.5]}},
        }
        self.definition["ceiling_fill"] = {
            "type": "rectangle",
            "to_world": transform.translate([*fill_xy, fill_height])
            @ transform.rotate([1, 0, 0], 180)
            @ transform.scale([1, 0.7, 1]),
            "emitter": {"type": "area", "radiance": {"type": "rgb", "value": [2.0, 2.2, 2.5]}},
        }
        for g in range(model.ngeom):
            if model.geom_group[g] == 3 or self.rgba(g)[3] < 0.01:
                continue
            mid = int(model.geom_matid[g])
            if (
                mid >= 0
                and int(model.geom_type[g]) == int(mujoco.mjtGeom.mjGEOM_SPHERE)
                and (model.material(mid).name or "").endswith("_bulb_material")
            ):
                # Area emitters cannot be instanced in Mitsuba. Export the
                # actual bulb sphere directly and track its native pose.
                emission = float(model.mat_emission[mid])
                self.definition[f"bulb_{g}"] = {
                    "type": "sphere",
                    "to_world": self.pose(g) @ transform.scale([float(model.geom_size[g, 0])] * 3),
                    "bsdf": self.material(g),
                    "emitter": {
                        "type": "area",
                        "radiance": {
                            "type": "rgb",
                            "value": (self.rgba(g)[:3] * emission * 12).tolist(),
                        },
                        "sampling_weight": float(emission > 0),
                    },
                }
                self.bulbs[g] = mid
                continue
            shape = self.shape(g)
            if shape is None:
                raise ValueError("PBR export does not support geom: " + str(model.geom(g).name))
            group = "shape_" + str(g)
            self.definition[group] = {"type": "shapegroup", **shape}
            self.definition["geom_" + str(g)] = {
                "type": "instance",
                "shapegroup": {"type": "ref", "id": group},
                "to_world": self.pose(g),
            }
            self.instances.append(g)
        for f in range(model.nflex):
            if model.flex_group[f] == 3 or model.flex_rgba[f, 3] < 0.01:
                continue
            if model.flex_dim[f] == 2:
                self.flexes.append(f)
                groups = flex_material_groups(model, f)
                for index, (material, elements) in enumerate(groups):
                    key = "flex_" + str(f) + ("_part_" + str(index) if len(groups) > 1 else "")
                    self.definition[key] = self.flex_mesh(f, elements, material)
                    self.flex_parts.append((f, key, elements))
            elif model.flex_dim[f] == 1 and circular_rods:
                self.rod_shapes(f)
                self.rods.append(f)
            else:
                raise ValueError(
                    "Choose a supported cloth or explicit circular-rod rendering profile."
                )
        if model.nskin:
            self.skin_scene = mujoco.MjvScene(model, maxgeom=max(1000, model.ngeom + 100))
            self.skin_option = mujoco.MjvOption()
            self.skin_camera = mujoco.MjvCamera()
            self.update_skins()
            for skin in range(model.nskin):
                if model.skin_group[skin] == 3 or model.skin_rgba[skin, 3] < 0.01:
                    continue
                self.definition[f"skin_{skin}"] = self.skin_mesh(skin)
                self.skins.append(skin)
        self.scene = mi.load_dict(self.definition)
        self.parameters = mi.traverse(self.scene)

    def update_skins(self):
        # Native skinning preserves weighted bone transforms, inflation and
        # smooth normals. Updating a visualization scene does not step physics.
        self.mj.mjv_updateScene(
            self.model,
            self.data,
            self.skin_option,
            None,
            self.skin_camera,
            self.mj.mjtCatBit.mjCAT_ALL,
            self.skin_scene,
        )

    def skin_geometry(self, skin):
        start = int(self.skin_scene.skinvertadr[skin])
        count = int(self.skin_scene.skinvertnum[skin])
        positions = self.skin_scene.skinvert.reshape(-1, 3)[start : start + count]
        normals = self.skin_scene.skinnormal.reshape(-1, 3)[start : start + count].copy()
        # Some source vertices are unused by faces and have no native normal.
        normals[np.linalg.norm(normals, axis=1) < 1e-16] = [0, 0, 1]
        return positions.astype(np.float32).ravel(), normals.astype(np.float32).ravel()

    def skin_mesh(self, skin):
        m, mi = self.model, self.mi
        count, faces = int(m.skin_vertnum[skin]), int(m.skin_facenum[skin])
        tex_start = int(m.skin_texcoordadr[skin])
        props = mi.Properties()
        props["bsdf"] = self.surface_material(int(m.skin_matid[skin]), m.skin_rgba[skin])
        mesh = mi.Mesh(
            f"native_skin_{skin}",
            count,
            faces,
            props,
            has_vertex_normals=True,
            has_vertex_texcoords=tex_start >= 0,
        )
        params = mi.traverse(mesh)
        params["vertex_positions"], params["vertex_normals"] = self.skin_geometry(skin)
        start = int(m.skin_faceadr[skin])
        params["faces"] = m.skin_face[start : start + faces].astype(np.uint32).ravel()
        if tex_start >= 0:
            params["vertex_texcoords"] = (
                m.skin_texcoord[tex_start : tex_start + count].astype(np.float32).ravel()
            )
        params.update()
        return mesh

    def rgba(self, g):
        local = self.model.geom_rgba[g]
        mid = int(self.model.geom_matid[g])
        # Match native MuJoCo: a nondefault local RGBA overrides material color
        # and transparency while retaining its other surface properties.
        if mid >= 0 and np.array_equal(local, [0.5, 0.5, 0.5, 1]):
            return np.asarray(self.model.mat_rgba[mid])
        return np.asarray(local)

    def pose(self, g):
        matrix = np.eye(4)
        matrix[:3, :3] = self.data.geom_xmat[g].reshape(3, 3)
        matrix[:3, 3] = self.data.geom_xpos[g]
        return self.mi.ScalarTransform4f(matrix)

    def material(self, g):
        return self.surface_material(int(self.model.geom_matid[g]), self.rgba(g))

    def surface_material(self, mid, rgba):
        mi, m = self.mi, self.model
        key = mid, tuple(rgba)
        if key in self.materials:
            return self.materials[key]
        color = rgba[:3].tolist()
        if rgba[3] < 0.95:
            result = mi.load_dict({"type": "thindielectric", "int_ior": 1.5})
            self.materials[key] = result
            return result
        roughness = 0.75 if mid < 0 else float(np.clip(1 - m.mat_shininess[mid], 0.18, 0.95))
        material = {
            "type": "principled",
            "base_color": {"type": "rgb", "value": color},
            "roughness": roughness,
        }
        if mid >= 0:
            slots = np.asarray(m.mat_texid[mid]).reshape(-1)
            valid = slots[slots >= 0]
            if len(valid):
                tid = int(valid[0])
                width, height = int(m.tex_width[tid]), int(m.tex_height[tid])
                adr = int(m.tex_adr[tid])
                channels = int(m.tex_nchannel[tid]) if hasattr(m, "tex_nchannel") else 3
                pixels = m.tex_data[adr : adr + width * height * channels].reshape(
                    height, width, channels
                )[:, :, :3]
                normalized = pixels.astype(np.float32) / 255
                pixels = np.where(
                    normalized <= 0.04045, normalized / 12.92, ((normalized + 0.055) / 1.055) ** 2.4
                ) * np.asarray(color, dtype=np.float32)
                repeat = m.mat_texrepeat[mid]
                material["base_color"] = {
                    "type": "bitmap",
                    "bitmap": mi.Bitmap(pixels.copy()),
                    "raw": True,
                    "to_uv": mi.ScalarTransform3f.scale(repeat.tolist()),
                }
            name = m.material(mid).name or ""
            if name in ("terry_cloth", "laundry_terry"):
                from PIL import Image

                from .material_appearance import TERRY_ROOT

                source_roughness = np.asarray(Image.open(TERRY_ROOT / "roughness.png"))
                maximum = np.iinfo(source_roughness.dtype).max
                r = source_roughness.astype(np.float32) / maximum
                transform_uv = mi.ScalarTransform3f.scale(m.mat_texrepeat[mid].tolist())
                material["roughness"] = {
                    "type": "bitmap",
                    "bitmap": mi.Bitmap(r),
                    "raw": True,
                    "to_uv": transform_uv,
                }
                material = {
                    "type": "normalmap",
                    "normalmap": {
                        "type": "bitmap",
                        "filename": str(TERRY_ROOT / "normal.png"),
                        "raw": True,
                        "to_uv": transform_uv,
                    },
                    "bsdf": material,
                }
            if name.startswith("detail_"):
                normal, rough = detail_surface_maps(name)
                if rough is not None:
                    # glTF packing is linear: green roughness, blue metallic.
                    from PIL import Image

                    packed = np.asarray(Image.open(rough).convert("RGB")).astype(np.float32) / 255
                    for parameter, channel in (("roughness", 1), ("metallic", 2)):
                        material[parameter] = {
                            "type": "bitmap",
                            "bitmap": mi.Bitmap(packed[:, :, channel].copy()),
                            "raw": True,
                        }
                if normal is not None:
                    material = {
                        "type": "normalmap",
                        "normalmap": {"type": "bitmap", "filename": str(normal), "raw": True},
                        "bsdf": material,
                    }
        result = mi.load_dict({"type": "twosided", "bsdf": material})
        self.materials[key] = result
        return result

    def flex_geometry(self, f, elements=None):
        """Current native shell positions and smooth normals, without stepping."""
        m = self.model
        first, count = int(m.flex_vertadr[f]), int(m.flex_vertnum[f])
        points = self.data.flexvert_xpos[first : first + count]
        start, count = int(m.flex_elemdataadr[f]), int(m.flex_elemnum[f])
        faces = m.flex_elem[start : start + count * 3].reshape(-1, 3)
        triangles = points[faces]
        area_normals = np.cross(
            triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
        )
        normals = np.zeros_like(points)
        for corner in range(3):
            np.add.at(normals, faces[:, corner], area_normals)
        norms = np.linalg.norm(normals, axis=1)
        normals[norms < 1e-16] = [0, 0, 1]
        normals /= np.maximum(np.linalg.norm(normals, axis=1)[:, None], 1e-16)
        if elements is not None:
            triangles, faces = triangles[elements], faces[elements]
        return triangles.astype(np.float32).ravel(), normals[faces].astype(np.float32).ravel()

    def rod_transforms(self, f):
        """Analytic circular capsules following native rod nodes and radius."""
        m, transform = self.model, self.mi.ScalarTransform4f
        first, count = int(m.flex_vertadr[f]), int(m.flex_vertnum[f])
        points = self.data.flexvert_xpos[first : first + count]
        first, count = int(m.flex_elemdataadr[f]), int(m.flex_elemnum[f])
        edges = m.flex_elem[first : first + 2 * count].reshape(-1, 2)
        result = {
            f"rod_{f}_node_{i}": transform.translate(p.tolist()) for i, p in enumerate(points)
        }
        for i, (a, b) in enumerate(edges):
            direction = points[b] - points[a]
            length = float(np.linalg.norm(direction))
            if length < 1e-8:
                raise ValueError("The native rod contains a collapsed segment.")
            up = [0, 1, 0] if abs(direction[2] / length) > 0.95 else [0, 0, 1]
            result[f"rod_{f}_edge_{i}"] = transform.look_at(
                origin=points[a].tolist(),
                target=points[b].tolist(),
                up=up,
            ) @ transform.scale([1, 1, length])
        return result

    def rod_shapes(self, f):
        m = self.model
        groups = flex_material_groups(m, f)
        if len(groups) != 1:
            raise ValueError("Circular-rod snapshots require a uniform rod material")
        mid = groups[0][0]
        rgba = m.mat_rgba[mid] if mid >= 0 else m.flex_rgba[f]
        material = self.surface_material(mid, np.asarray(rgba))
        radius = float(m.flex_radius[f])
        cylinder, cap = f"rod_{f}_cylinder", f"rod_{f}_sphere"
        self.definition[cylinder] = {
            "type": "shapegroup",
            "surface": {
                "type": "cylinder",
                "p0": [0, 0, 0],
                "p1": [0, 0, 1],
                "radius": radius,
                "bsdf": material,
            },
        }
        self.definition[cap] = {
            "type": "shapegroup",
            "surface": {"type": "sphere", "radius": radius, "bsdf": material},
        }
        for key, pose in self.rod_transforms(f).items():
            self.definition[key] = {
                "type": "instance",
                "shapegroup": {"type": "ref", "id": cap if "_node_" in key else cylinder},
                "to_world": pose,
            }

    def flex_mesh(self, f, elements=None, material=None):
        mi, m = self.mi, self.model
        if elements is None:
            groups = flex_material_groups(m, f)
            if len(groups) != 1:
                raise ValueError("Choose a shell material group")
            material, elements = groups[0]
        count = len(elements)
        start = int(m.flex_elemdataadr[f])
        tex_indices = (
            m.flex_elemtexcoord[start : start + int(m.flex_elemnum[f]) * 3]
            .reshape(-1, 3)[elements]
            .ravel()
        )
        has_uv = int(m.flex_texcoordadr[f]) >= 0 and bool(np.all(tex_indices >= 0))
        mid = int(material)
        rgba = m.mat_rgba[mid] if mid >= 0 else m.flex_rgba[f]
        props = mi.Properties()
        props["bsdf"] = self.surface_material(mid, np.asarray(rgba))
        mesh = mi.Mesh(
            "native_flex_" + str(f),
            count * 3,
            count,
            props,
            has_vertex_normals=True,
            has_vertex_texcoords=has_uv,
        )
        params = mi.traverse(mesh)
        params["vertex_positions"], params["vertex_normals"] = self.flex_geometry(f, elements)
        params["faces"] = np.arange(count * 3, dtype=np.uint32)
        if has_uv:
            uv = m.flex_texcoord[int(m.flex_texcoordadr[f]) + tex_indices]
            params["vertex_texcoords"] = uv.astype(np.float32).ravel()
        params.update()
        return mesh

    def mesh(self, g):
        mi = self.mi
        m = self.model
        mesh_id = int(m.geom_dataid[g])
        first = int(m.mesh_faceadr[mesh_id])
        count = int(m.mesh_facenum[mesh_id])
        faces = m.mesh_face[first : first + count].copy()
        positions = m.mesh_vert[int(m.mesh_vertadr[mesh_id]) + faces].reshape(-1, 3)
        norm_indices = m.mesh_facenormal[first : first + count]
        normals = m.mesh_normal[int(m.mesh_normaladr[mesh_id]) + norm_indices].reshape(-1, 3)
        tex_indices = m.mesh_facetexcoord[first : first + count]
        has_uv = bool(np.all(tex_indices >= 0))
        props = mi.Properties()
        props["bsdf"] = self.material(g)
        mesh = mi.Mesh(
            "native_" + str(g),
            len(positions),
            count,
            props,
            has_vertex_normals=True,
            has_vertex_texcoords=has_uv,
        )
        params = mi.traverse(mesh)
        params["vertex_positions"] = positions.astype(np.float32).ravel()
        params["vertex_normals"] = normals.astype(np.float32).ravel()
        params["faces"] = np.arange(len(positions), dtype=np.uint32)
        if has_uv:
            uv = m.mesh_texcoord[int(m.mesh_texcoordadr[mesh_id]) + tex_indices].reshape(-1, 2)
            params["vertex_texcoords"] = uv.astype(np.float32).ravel()
        params.update()
        return mesh

    def shape(self, g):
        mi = self.mi
        size = self.model.geom_size[g]
        kind = int(self.model.geom_type[g])
        bsdf = self.material(g)
        T = mi.ScalarTransform4f
        if kind == int(self.mj.mjtGeom.mjGEOM_MESH):
            return {"mesh": self.mesh(g)}
        if kind == int(self.mj.mjtGeom.mjGEOM_BOX):
            return {"box": {"type": "cube", "to_world": T.scale(size.tolist()), "bsdf": bsdf}}
        if kind == int(self.mj.mjtGeom.mjGEOM_SPHERE):
            return {"sphere": {"type": "sphere", "radius": float(size[0]), "bsdf": bsdf}}
        if kind == int(self.mj.mjtGeom.mjGEOM_ELLIPSOID):
            # Mitsuba's analytic sphere does not support nonuniform scale.
            # Tessellate the actual ellipsoid with analytic smooth normals.
            columns, rows = 96, 48
            u, v = np.meshgrid(
                np.linspace(0, 2 * np.pi, columns, endpoint=False),
                np.linspace(-np.pi / 2, np.pi / 2, rows + 1),
            )
            points = (
                np.stack(
                    (np.cos(v) * np.cos(u), np.cos(v) * np.sin(u), np.sin(v)), axis=-1
                ).reshape(-1, 3)
                * size
            )
            normals = points / size**2
            normals /= np.linalg.norm(normals, axis=1)[:, None]
            faces = []
            for row in range(rows):
                for column in range(columns):
                    a = row * columns + column
                    b = row * columns + (column + 1) % columns
                    if row > 0:
                        faces.append((a, b, b + columns))
                    if row < rows - 1:
                        faces.append((a, b + columns, a + columns))
            faces = np.asarray(faces)
            props = mi.Properties()
            props["bsdf"] = bsdf
            mesh = mi.Mesh(
                "ellipsoid_" + str(g), len(faces) * 3, len(faces), props, has_vertex_normals=True
            )
            params = mi.traverse(mesh)
            params["vertex_positions"] = points[faces].astype(np.float32).ravel()
            params["vertex_normals"] = normals[faces].astype(np.float32).ravel()
            params["faces"] = np.arange(len(faces) * 3, dtype=np.uint32)
            params.update()
            return {"ellipsoid": mesh}
        if kind == int(self.mj.mjtGeom.mjGEOM_PLANE):
            return {
                "floor": {
                    "type": "rectangle",
                    "to_world": T.scale([float(size[0]) or 5, float(size[1]) or 5, 1]),
                    "bsdf": bsdf,
                }
            }
        if kind in (int(self.mj.mjtGeom.mjGEOM_CYLINDER), int(self.mj.mjtGeom.mjGEOM_CAPSULE)):
            out = {
                "cylinder": {
                    "type": "cylinder",
                    "p0": [0, 0, -float(size[1])],
                    "p1": [0, 0, float(size[1])],
                    "radius": float(size[0]),
                    "bsdf": bsdf,
                }
            }
            if kind == int(self.mj.mjtGeom.mjGEOM_CAPSULE):
                for side in (-1, 1):
                    out["cap_" + str(side)] = {
                        "type": "sphere",
                        "center": [0, 0, side * float(size[1])],
                        "radius": float(size[0]),
                        "bsdf": bsdf,
                    }
            return out
        return None

    def render(self, camera="overview", *, spp=16, denoise=False, camera_pose=None):
        mi = self.mi
        if self.skins:
            self.update_skins()
            for skin in self.skins:
                positions, normals = self.skin_geometry(skin)
                self.parameters[f"skin_{skin}.vertex_positions"] = positions
                self.parameters[f"skin_{skin}.vertex_normals"] = normals
        for g in self.instances:
            key = "geom_" + str(g) + ".to_world"
            self.parameters[key] = self.pose(g)
        for g, mid in self.bulbs.items():
            key = f"bulb_{g}"
            emission = float(self.model.mat_emission[mid])
            self.parameters[key + ".to_world"] = self.pose(g) @ mi.ScalarTransform4f.scale(
                [float(self.model.geom_size[g, 0])] * 3
            )
            self.parameters[key + ".emitter.radiance.value"] = mi.Color3f(
                (self.rgba(g)[:3] * emission * 12).tolist()
            )
            self.parameters[key + ".emitter.sampling_weight"] = float(emission > 0)
        for f, key, elements in self.flex_parts:
            positions, normals = self.flex_geometry(f, elements)
            self.parameters[key + ".vertex_positions"] = positions
            self.parameters[key + ".vertex_normals"] = normals
        for f in self.rods:
            for key, pose in self.rod_transforms(f).items():
                self.parameters[key + ".to_world"] = pose
        self.parameters.update()
        if camera_pose is None:
            cid = self.model.camera(camera).id
            position = self.data.cam_xpos[cid]
            rotation = self.data.cam_xmat[cid].reshape(3, 3)
            target, up = position - rotation[:, 2], rotation[:, 1]
            fovy = float(self.model.cam_fovy[cid])
        else:
            position, target, up, fovy = camera_pose
        from .path_traced_camera import render_camera

        return render_camera(
            mi,
            self.scene,
            (position, target, up, fovy),
            width=self.width,
            height=self.height,
            spp=spp,
            denoise=denoise,
        )
