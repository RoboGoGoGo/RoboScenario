"""CPU still rendering of the pinned native liquid workcell's render graph.

All geometry and poses come from Genesis, including its splashsurf liquid
surface. Water/glass appearance and area lighting are authored, not calibrated.
The adapter supports this single-environment workcell, not arbitrary assets.
"""

import base64
import io
import sys
import time

import numpy as np


def native_liquid_geometry(view):
    import genesis as gs
    from genesis.engine.render_context import DynamicMesh, StaticMeshBatch
    from genesis.utils.geom import trans_quat_to_T
    from genesis.utils.misc import tensor_to_array

    meshes = []
    for shape in view.scene.sim.render_context.get_shapes(debug=False):
        if isinstance(shape, StaticMeshBatch):
            for part in shape:
                geometry = part.geometry
                position, quaternion = tensor_to_array(part.pos), tensor_to_array(part.quat)
                if position.shape != (1, 3) or quaternion.shape != (1, 4):
                    raise ValueError("Detailed liquid rendering requires one native environment.")
                transform = trans_quat_to_T(position[0], quaternion[0])
                linear = transform[:3, :3]
                if part.scale is not None:
                    linear = linear @ tensor_to_array(part.scale)[0]
                points = tensor_to_array(geometry.verts) @ linear.T + transform[:3, 3]
                normals = tensor_to_array(geometry.normals) @ np.linalg.inv(linear)
                normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
                faces = tensor_to_array(geometry.faces)
                primitive = None if geometry.source is None else geometry.source.primitive
                if primitive is not None and primitive.geom_type == gs.GEOM_TYPE.BOX:
                    # Interpolated corner normals do not describe a sharp box.
                    # Split its existing triangles for planar face shading.
                    triangles = points[faces]
                    flat = np.cross(
                        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
                    )
                    flat /= np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-12)
                    points = triangles.reshape(-1, 3)
                    normals = np.repeat(flat, 3, axis=0)
                    faces = np.arange(len(points)).reshape(-1, 3)
                texture = geometry.surface.diffuse_texture
                if not hasattr(texture, "color"):
                    raise ValueError(
                        "This liquid snapshot profile requires native constant colours."
                    )
                opacity = float(geometry.surface.opacity_texture.color[0])
                # The vessel meshes use a transparent inspection material.
                # Fixture cylinders retain a solid supporting appearance.
                vessel = (
                    opacity < 1 and geometry.source is not None and geometry.source.file is not None
                )
                meshes.append(
                    dict(
                        points=points,
                        faces=faces,
                        normals=normals,
                        entity=geometry.seg_keys.entity,
                        liquid=False,
                        vessel=vessel,
                        color=list(texture.color[:3]),
                    )
                )
        elif isinstance(shape, DynamicMesh):
            if shape.seg_keys.entity != view.material.idx or shape.particles is None:
                raise ValueError("Detailed liquid rendering found an unsupported dynamic mesh.")
            points = tensor_to_array(shape.verts)
            if points.ndim != 3 or points.shape[0] != 1 or shape.verts_idx is not None:
                raise ValueError(
                    "Detailed liquid rendering requires one reconstructed fluid surface."
                )
            points = points[0]
            faces = tensor_to_array(shape.faces)
            normals = np.zeros_like(points)
            triangles = points[faces]
            face_normals = np.cross(
                triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
            )
            for corner in range(3):
                np.add.at(normals, faces[:, corner], face_normals)
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
            meshes.append(
                dict(
                    points=points,
                    faces=faces,
                    normals=normals,
                    entity=shape.seg_keys.entity,
                    liquid=True,
                    vessel=False,
                )
            )
        else:
            raise ValueError("Unsupported native liquid rendering shape: " + type(shape).__name__)
    if sum(mesh["liquid"] for mesh in meshes) != 1:
        raise ValueError("Detailed liquid rendering requires one native reconstructed surface.")
    return meshes


def render_liquid_snapshot(view, *, width=768, height=512, spp=32):
    from PIL import Image

    from .native_snapshot import renderer_library
    from .path_traced_camera import render_camera

    folder = renderer_library()
    if folder.is_dir() and str(folder) not in sys.path:
        sys.path.append(str(folder))
    import drjit as dr
    import mitsuba as mi

    mi.set_variant("scalar_rgb")
    dr.set_thread_count(4)
    started = time.monotonic()
    meshes = native_liquid_geometry(view)
    transform = mi.ScalarTransform4f
    definition = {
        "type": "scene",
        "integrator": {"type": "path", "max_depth": 12},
        "environment": {
            "type": "constant",
            "radiance": {"type": "rgb", "value": [0.3, 0.35, 0.42]},
        },
        "area_light": {
            "type": "rectangle",
            "to_world": transform.look_at(origin=[0, -1, 3], target=[0, 0, 0.8], up=[0, 1, 0])
            @ transform.scale([1.2, 0.8, 1]),
            "emitter": {"type": "area", "radiance": {"type": "rgb", "value": [7, 6.7, 6.2]}},
        },
    }
    water = mi.load_dict(
        {
            "type": "roughdielectric",
            "distribution": "ggx",
            "alpha": 0.015,
            "int_ior": 1.333,
            "ext_ior": 1.000277,
            "specular_transmittance": {"type": "rgb", "value": [0.97, 0.99, 1]},
        }
    )
    glass = mi.load_dict(
        {
            "type": "roughdielectric",
            "distribution": "ggx",
            "alpha": 0.025,
            "int_ior": 1.5,
            "ext_ior": 1.000277,
        }
    )
    for index, geometry in enumerate(meshes):
        properties = mi.Properties()
        properties["bsdf"] = (
            water
            if geometry["liquid"]
            else glass
            if geometry["vessel"]
            else mi.load_dict(
                {
                    "type": "diffuse",
                    "reflectance": {"type": "rgb", "value": geometry["color"]},
                }
            )
        )
        points, faces = geometry["points"], geometry["faces"]
        mesh = mi.Mesh(
            "native_liquid_" + str(index),
            len(points),
            len(faces),
            properties,
            has_vertex_normals=True,
        )
        parameters = mi.traverse(mesh)
        parameters["vertex_positions"] = np.asarray(points, dtype=np.float32).ravel()
        parameters["vertex_normals"] = np.asarray(geometry["normals"], dtype=np.float32).ravel()
        parameters["faces"] = np.asarray(faces, dtype=np.uint32).ravel()
        parameters.update()
        definition["native_" + str(index)] = mesh
    scene = mi.load_dict(definition)
    camera = view.camera
    pose = camera.pos, camera.lookat, camera.up, camera.fov
    rgb = render_camera(mi, scene, pose, width=width, height=height, spp=spp, denoise=True)
    stream = io.BytesIO()
    Image.fromarray(rgb).save(stream, format="JPEG", quality=95)
    liquid = next(mesh for mesh in meshes if mesh["liquid"])
    return dict(
        image=base64.b64encode(stream.getvalue()).decode(),
        rendering=dict(
            type="path-traced native liquid snapshot",
            samples=spp,
            denoised=True,
            simulation_time_s=view.ticks * 0.01,
            wall_seconds=time.monotonic() - started,
            rigid_meshes=sum(not mesh["liquid"] for mesh in meshes),
            liquid_triangles=len(liquid["faces"]),
            optical_profile="authored water and glass; uncalibrated lighting",
        ),
    )
