"""Synchronized visual observations of native rooms, isolated from execution.

The caller must hold its simulation lock while sampling. This renderer owns a
model copy and scratch data; it never steps or forwards the executing data.
Depth is axial distance to the first visual surface, including glass, rather
than a model of a physical depth camera or a collision-distance measurement.
"""

import copy
import hashlib
import math
import re
import sys
import time

import numpy as np


def integration_state(model, data):
    import mujoco

    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    result = np.empty(mujoco.mj_stateSize(model, signature))
    mujoco.mj_getState(model, data, result, signature)
    return result


def camera_calibration(model, data, camera, width, height):
    """Pixel centers use (column + .5, row + .5); CV axes are right/down/forward."""
    if not isinstance(camera, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", camera):
        raise ValueError("Use a named native camera")
    cid = model.camera(camera).id
    if hasattr(model, "cam_orthographic") and model.cam_orthographic[cid]:
        raise ValueError("Qualify orthographic cameras separately")
    if hasattr(model, "cam_sensorsize") and np.any(model.cam_sensorsize[cid]):
        raise ValueError("Qualify physical-sensor intrinsics separately")
    fovy = float(model.cam_fovy[cid])
    if not math.isfinite(fovy) or not 0 < fovy < 180:
        raise ValueError("Use a finite pinhole field of view")
    fy = height / (2 * math.tan(math.radians(fovy) / 2))
    rotation = data.cam_xmat[cid].reshape(3, 3)
    cv_to_world = np.eye(4)
    cv_to_world[:3, :3] = rotation @ np.diag([1, -1, -1])
    cv_to_world[:3, 3] = data.cam_xpos[cid]
    return dict(
        name=camera,
        native_camera_id=int(cid),
        mount_body=model.body(int(model.cam_bodyid[cid])).name,
        width=width,
        height=height,
        K=[[fy, 0, width / 2], [0, fy, height / 2], [0, 0, 1]],
        camera_to_world_cv=cv_to_world.tolist(),
        world_to_camera_cv=np.linalg.inv(cv_to_world).tolist(),
        fovy_deg=fovy,
        near_clip_m=float(model.vis.map.znear * model.stat.extent),
        far_clip_m=float(model.vis.map.zfar * model.stat.extent),
        pixel_convention="centers at column+.5,row+.5; origin top left",
        axes="camera right/down/forward; native world metres",
        calibration="native simulation parameters; not measured hardware calibration",
    )


def unproject(depth, calibration):
    """Back-project axial depth to world points; missing pixels remain NaN."""
    height, width = depth.shape
    if (width, height) != (calibration["width"], calibration["height"]):
        raise ValueError("Depth and camera resolution differ")
    k = np.asarray(calibration["K"])
    rows, cols = np.mgrid[:height, :width]
    xyz = (
        np.stack(
            (
                (cols + 0.5 - k[0, 2]) / k[0, 0],
                (rows + 0.5 - k[1, 2]) / k[1, 1],
                np.ones_like(cols),
            ),
            axis=-1,
        )
        * depth[..., None]
    )
    transform = np.asarray(calibration["camera_to_world_cv"])
    return xyz @ transform[:3, :3].T + transform[:3, 3]


ILLUMINATION = {
    "daylight": dict(window=[9.0, 8.5, 7.5], sky=[0.35, 0.40, 0.48]),
    "overcast": dict(window=[3.0, 3.3, 3.8], sky=[0.45, 0.50, 0.60]),
    "evening": dict(window=[0.45, 0.25, 0.14], sky=[0.035, 0.045, 0.075]),
}


class RoomObservationRenderer:
    def __init__(
        self,
        model,
        *,
        width=256,
        height=192,
        hidden_groups=(3,),
        visible_names=(),
        illumination="daylight",
        appearance=None,
    ):
        import mujoco

        from .native_snapshot import renderer_library

        if (
            type(width) is not int
            or type(height) is not int
            or not (16 <= width <= 2048 and 16 <= height <= 2048)
        ):
            raise ValueError("Use integer observation dimensions between 16 and 2048")
        if illumination not in ILLUMINATION:
            raise ValueError("Choose daylight, overcast or evening illumination")
        library = renderer_library()
        if library.is_dir() and str(library) not in sys.path:
            sys.path.append(str(library))

        self.source_model, self.model = model, copy.copy(model)
        self.source_clips = dict(
            near_m=float(model.vis.map.znear * model.stat.extent),
            far_m=float(model.vis.map.zfar * model.stat.extent),
        )
        # Sensor-only clipping exposes close hand geometry instead of silently
        # hiding it behind the legacy room's roughly 10 cm near plane.
        self.model.vis.map.znear = 0.005 / model.stat.extent
        self.model.vis.map.zfar = 30.0 / model.stat.extent
        self.width, self.height = width, height
        self.data = mujoco.MjData(self.model)
        self.hidden_groups, self.visible_names = tuple(hidden_groups), tuple(visible_names)
        self.illumination = illumination
        # Only the render model's visibility flags change, never contact fields.
        for geom in range(model.ngeom):
            if (
                model.geom_group[geom] in hidden_groups
                and model.geom(geom).name not in visible_names
            ):
                self.model.geom_group[geom] = 3
        self.tracer = None
        self.appearance = appearance
        from .room_sensor_materials import detailed_tracer_type

        self.tracer_type = detailed_tracer_type(appearance)

    def capture(self, executing, cameras, *, samples=16, denoise=False):
        import mujoco

        from .room_illumination import install_room_lighting
        from .room_sensor_camera import render_camera

        if type(samples) is not int or not 1 <= samples <= 1024:
            raise ValueError("Use 1–1024 path samples")
        cameras = tuple(cameras)
        if not cameras or len(cameras) != len(set(cameras)):
            raise ValueError("Choose distinct native cameras")
        for camera in cameras:
            camera_calibration(self.model, executing, camera, self.width, self.height)
        started = time.monotonic()
        state = integration_state(self.source_model, executing)
        caches = {
            key: getattr(executing, key).copy()
            for key in (
                "qacc",
                "qacc_warmstart",
                "efc_force",
                "qfrc_constraint",
            )
        }
        # Preserve native switch/appearance state on the isolated render model.
        for key in ("mat_emission", "mat_rgba", "geom_rgba", "light_active"):
            if hasattr(self.model, key):
                getattr(self.model, key)[:] = getattr(self.source_model, key)
        mujoco.mj_setState(self.model, self.data, state, mujoco.mjtState.mjSTATE_INTEGRATION)
        mujoco.mj_forward(self.model, self.data)
        if self.tracer is None:
            self.tracer = self.tracer_type(
                self.model,
                self.data,
                width=self.width,
                height=self.height,
                circular_rods=True,
            )
            self.lights = install_room_lighting(self.tracer)
            profile = ILLUMINATION[self.illumination]
            self.tracer.definition["environment"]["radiance"]["value"] = profile["sky"]
            for light in self.lights:
                light["radiance_rgb"] = profile["window"]
                self.tracer.definition[light["kind"] + "_light"]["emitter"]["radiance"]["value"] = (
                    profile["window"]
                )
            self.tracer.scene = self.tracer.mi.load_dict(self.tracer.definition)
            self.tracer.parameters = self.tracer.mi.traverse(self.tracer.scene)
        tracer, results = self.tracer, {}
        # The qualified base renderer owns native rigid/flex/skin/rod updates.
        # One low-cost warm-up image calls that existing update path unchanged.
        tracer.render(camera=cameras[0], spp=1, denoise=False)
        for camera in cameras:
            calibration = camera_calibration(self.model, self.data, camera, self.width, self.height)
            transform = np.asarray(calibration["camera_to_world_cv"])
            eye, forward, up = transform[:3, 3], transform[:3, 2], -transform[:3, 1]
            pose = eye, eye + forward, up, calibration["fovy_deg"]
            rgb = render_camera(
                tracer.mi,
                tracer.scene,
                pose,
                width=self.width,
                height=self.height,
                spp=samples,
                denoise=denoise,
                near_clip=calibration["near_clip_m"],
                far_clip=calibration["far_clip_m"],
            )
            geometric = self._geometry(calibration)
            results[camera] = dict(rgb=rgb, calibration=calibration, **geometric)
        np.testing.assert_array_equal(state, integration_state(self.source_model, executing))
        for key, expected in caches.items():
            np.testing.assert_array_equal(getattr(executing, key), expected)
        receipt = dict(
            schema="roboscenario-room-observation-v1",
            time_s=float(executing.time),
            state_sha256=hashlib.sha256(state.tobytes()).hexdigest(),
            native_backend="mujoco-" + mujoco.__version__,
            width=self.width,
            height=self.height,
            samples=samples,
            denoised=denoise,
            wall_seconds=time.monotonic() - started,
            native_integration_state_and_solver_caches_unchanged=True,
            synchronized_camera_names=list(cameras),
            hidden_native_groups=list(self.hidden_groups),
            explicitly_visible_names=list(self.visible_names),
            lighting=self.lights,
            illumination=self.illumination,
            sky_radiance_rgb=ILLUMINATION[self.illumination]["sky"],
            lighting_and_materials_calibrated=False,
            source_native_clipping_m=self.source_clips,
            observation_clipping_m=dict(near_m=0.005, far_m=30.0),
            camera_mounts_changed=False,
            native_cylinder_end_caps_preserved=True,
            appearance=self.appearance.identity
            if self.appearance is not None
            else {"source": "native materials"},
            depth_definition="axial metres to first visual surface; includes glass; NaN is no hit",
            object_id_definition="body_id for rigid surfaces; flex_id/skin_id for deformables; -1 missing",
            robot_policy_observation_available=True,
            real_world_transfer_qualified=False,
            recording=False,
            generated_episodes=0,
        )
        return results, state, receipt

    def _geometry(self, calibration):
        """Use the RGB sensor's exact ray generator, without stochastic pixel jitter."""
        from .room_sensor_camera import make_camera

        mi, scene = self.tracer.mi, self.tracer.scene
        transform = np.asarray(calibration["camera_to_world_cv"])
        eye, forward = transform[:3, 3], transform[:3, 2]
        pose = eye, eye + forward, -transform[:3, 1], calibration["fovy_deg"]
        sensor = make_camera(
            mi,
            pose,
            width=self.width,
            height=self.height,
            spp=1,
            near_clip=calibration["near_clip_m"],
            far_clip=calibration["far_clip_m"],
        )
        depth = np.full((self.height, self.width), np.nan, dtype=np.float32)
        normals = np.full((*depth.shape, 3), np.nan, dtype=np.float32)
        geom_id = np.full(depth.shape, -1, dtype=np.int32)
        body_id = np.full_like(geom_id, -1)
        flex_id, skin_id = np.full_like(geom_id, -1), np.full_like(geom_id, -1)
        for row in range(self.height):
            for col in range(self.width):
                ray, _ = sensor.sample_ray(
                    0,
                    0,
                    mi.Point2f((col + 0.5) / self.width, (row + 0.5) / self.height),
                    mi.Point2f(0.5),
                )
                hit = scene.ray_intersect(ray)
                if not hit.is_valid():
                    continue
                depth[row, col] = np.dot(np.asarray(hit.p) - eye, forward)
                normals[row, col] = np.asarray(hit.n)
                node = hit.instance if hit.instance else hit.shape
                name = node.id()
                match = re.fullmatch(r"(?:geom|bulb)_(\d+)", name)
                if match:
                    geom = int(match[1])
                    geom_id[row, col] = geom
                    body_id[row, col] = int(self.model.geom_bodyid[geom])
                else:
                    geom_id[row, col] = body_id[row, col] = -2
                    flex = re.match(r"(?:flex|rod)_(\d+)(?:_|$)", name)
                    skin = re.fullmatch(r"(?:skin|native_skin)_(\d+)", name)
                    if flex:
                        flex_id[row, col] = int(flex[1])
                    if skin:
                        skin_id[row, col] = int(skin[1])
        return dict(
            depth_m=depth,
            normals_world=normals,
            geom_id=geom_id,
            body_id=body_id,
            flex_id=flex_id,
            skin_id=skin_id,
        )

    def ray_consistency(self, observation, *, columns=9, rows=7):
        """Compare independent native rigid-surface ray casts with rendered depth."""
        import mujoco

        calibration = observation["calibration"]
        transform = np.asarray(calibration["camera_to_world_cv"])
        points = unproject(observation["depth_m"], calibration)
        origin, forward = transform[:3, 3], transform[:3, 2]
        groups = np.array([1, 1, 1, 0, 1, 1], dtype=np.uint8)
        checks = []
        for row in np.linspace(0, self.height - 1, rows).astype(int):
            for col in np.linspace(0, self.width - 1, columns).astype(int):
                geom = int(observation["geom_id"][row, col])
                if geom < 0:
                    continue  # Flex/skin and light surfaces need different native ray APIs.
                direction = points[row, col] - origin
                direction /= np.linalg.norm(direction)
                hit = np.array([-1], dtype=np.int32)
                cosine = np.dot(direction, forward)
                near_origin = origin + direction * (calibration["near_clip_m"] / cosine)
                distance = mujoco.mj_ray(
                    self.model, self.data, near_origin, direction, groups, 1, -1, hit
                )
                native_depth = float(distance * cosine + calibration["near_clip_m"])
                checks.append(
                    dict(
                        pixel=[int(col), int(row)],
                        visual_geom_id=geom,
                        visual_geometry=self.model.geom(geom).name,
                        native_geom_id=int(hit[0]),
                        native_geometry=self.model.geom(int(hit[0])).name if hit[0] >= 0 else None,
                        native_hit=bool(distance >= 0),
                        same_geom=bool(hit[0] == geom),
                        depth_error_m=abs(native_depth - float(observation["depth_m"][row, col]))
                        if distance >= 0
                        else None,
                    )
                )
        errors = [row["depth_error_m"] for row in checks if row["same_geom"]]
        return dict(
            scope="sparse rigid visual-surface parity; not collision geometry accuracy",
            sampled_rays=len(checks),
            same_geom_rays=sum(row["same_geom"] for row in checks),
            maximum_same_geom_error_m=max(errors) if errors else None,
            checks=checks,
        )
