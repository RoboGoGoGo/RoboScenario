"""Controlled simulated scan views, separate from reconstruction and its inputs."""

import hashlib
import time
from pathlib import Path

import numpy as np

from .room_observations import integration_state
from .room_rgbd_capture import read_capture, sha256, write_capture


def look_at_calibration(position, target, *, width, height, fovy=70):
    position, target = np.asarray(position, dtype=float), np.asarray(target, dtype=float)
    forward = target - position
    if forward.shape != (3,) or not np.isfinite(forward).all() or np.linalg.norm(forward) < 0.01:
        raise ValueError("Use distinct finite camera and target positions")
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 0, 1])
    if np.linalg.norm(right) < 0.01:
        raise ValueError("Choose a scan direction away from the world vertical axis")
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    pose = np.eye(4)
    pose[:3, :3] = np.column_stack((right, down, forward))
    pose[:3, 3] = position
    focal = height / (2 * np.tan(np.deg2rad(fovy) / 2))
    return dict(
        width=width,
        height=height,
        K=[[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1]],
        camera_to_world_cv=pose.tolist(),
        world_to_camera_cv=np.linalg.inv(pose).tolist(),
        fovy_deg=fovy,
        near_clip_m=0.005,
        far_clip_m=12.0,
        calibration="authored metric scan viewpoint in simulation; no physical camera trajectory",
    )


def static_geometry_mask(model):
    """Keep only opaque geometry whose body has no moving ancestor."""
    moving = np.zeros(model.nbody, dtype=bool)
    for body in range(1, model.nbody):
        moving[body] = model.body_jntnum[body] > 0 or moving[int(model.body_parentid[body])]
    opaque = model.geom_rgba[:, 3].copy()
    inherited = np.all(model.geom_rgba == [0.5, 0.5, 0.5, 1], axis=1) & (model.geom_matid >= 0)
    opaque[inherited] = model.mat_rgba[model.geom_matid[inherited], 3]
    return ~moving[model.geom_bodyid] & (opaque >= 0.95) & (model.geom_group != 3)


def planned_views(model, data, *, width=320, height=240):
    try:
        floor = model.geom("room_floor")
    except KeyError:
        floor = model.geom("floor")
    center = data.geom_xpos[floor.id].copy()
    half = model.geom_size[floor.id, :2]
    views = []
    for split, angles in (
        ("mapping", np.arange(0, 360, 30)),
        ("development", np.array([8, 128, 248])),
        ("heldout", np.array([15, 135, 255])),
    ):
        for index, degrees in enumerate(angles):
            angle = np.deg2rad(degrees)
            eye = center + [half[0] * 0.67 * np.cos(angle), half[1] * 0.67 * np.sin(angle), 1.45]
            target = center + [-0.3 * np.cos(angle), -0.3 * np.sin(angle), 0.85]
            views.append(
                dict(
                    id=f"{split}-{index:02d}",
                    split=split,
                    calibration=look_at_calibration(eye, target, width=width, height=height),
                )
            )
    return views


def planned_validation_views(model, data, *, width, height, seed):
    """Freeze new query viewpoints independently of localization outcomes."""
    try:
        floor = model.geom("room_floor")
    except KeyError:
        floor = model.geom("floor")
    center = data.geom_xpos[floor.id].copy()
    half = model.geom_size[floor.id, :2]
    rng = np.random.default_rng(seed)
    angles = np.arange(6) * 60 + rng.uniform(7, 23, 6)
    radii = rng.uniform(0.64, 0.67, 6)
    heights = rng.uniform(1.30, 1.60, 6)
    targets = rng.uniform(0.75, 0.95, 6)
    rows = []
    for index, degrees in enumerate(angles):
        angle = np.deg2rad(degrees)
        eye = center + [
            half[0] * radii[index] * np.cos(angle),
            half[1] * radii[index] * np.sin(angle),
            heights[index],
        ]
        target = center + [-0.3 * np.cos(angle), -0.3 * np.sin(angle), targets[index]]
        rows.append(
            dict(
                id=f"validation-{index:02d}",
                split="heldout",
                calibration=look_at_calibration(eye, target, width=width, height=height),
            )
        )
    return rows


def capture_room_scan(
    room,
    output,
    *,
    width=320,
    height=240,
    samples=24,
    validation_from=None,
    validation_seed=20261212,
):
    from .room_sensor_camera import render_camera
    from .room_sensor_session import open_room, sensor_renderer

    with open_room(room) as view:
        renderer = sensor_renderer(view, room, width=width, height=height)
        _, initial_state, initial = renderer.capture(view.data, ["overview"], samples=1)
        static = static_geometry_mask(renderer.model)
        frames, timing, history = [], [], {}
        if validation_from:
            source, previous = read_capture(validation_from)
            if (
                source["provenance"].get("room") != room
                or source["provenance"].get("native_model_sha256") != view.identity
            ):
                raise ValueError("Fresh validation must use the same source room and native model")
            if (
                source["provenance"].get("native_state_sha256")
                != hashlib.sha256(initial_state.tobytes()).hexdigest()
            ):
                raise ValueError("Fresh validation must use the same frozen source state")
            for frame in previous:
                if frame["split"] == "heldout":
                    frame = dict(frame, id="regression-" + frame["id"], split="development")
                frames.append(frame)
            planned = planned_validation_views(
                renderer.model, renderer.data, width=width, height=height, seed=validation_seed
            )
            history = dict(
                parent_capture_sha256=sha256(Path(validation_from) / "capture.json"),
                prior_reserved_queries_now_development=True,
                validation_seed=validation_seed,
                fresh_query_count=len(planned),
                query_plan="six seeded ring sectors; varied radius, height and target",
            )
        else:
            planned = planned_views(renderer.model, renderer.data, width=width, height=height)
        for row in planned:
            started = time.monotonic()
            calibration = row["calibration"]
            pose = np.asarray(calibration["camera_to_world_cv"])
            eye, forward, up = pose[:3, 3], pose[:3, 2], -pose[:3, 1]
            rgb = render_camera(
                renderer.tracer.mi,
                renderer.tracer.scene,
                (eye, eye + forward, up, calibration["fovy_deg"]),
                width=width,
                height=height,
                spp=samples,
                denoise=True,
                near_clip=0.005,
                far_clip=12.0,
            )
            observation = renderer._geometry(calibration)
            ids = observation["geom_id"]
            mask = np.zeros(ids.shape, dtype=bool)
            found = ids >= 0
            mask[found] = static[ids[found]]
            mask &= np.isfinite(observation["depth_m"])
            frames.append(dict(row, rgb=rgb, depth_m=observation["depth_m"], static_mask=mask))
            timing.append(
                dict(
                    id=row["id"],
                    wall_seconds=time.monotonic() - started,
                    static_depth_fraction=float(mask.mean()),
                )
            )
            print(f"{room}: captured {row['id']} ({mask.mean():.0%} static depth)", flush=True)
        np.testing.assert_array_equal(initial_state, integration_state(view.model, view.data))
        return write_capture(
            output,
            frames,
            provenance=dict(
                kind="controlled-simulated-rgbd",
                room=room,
                scene_sha256=view.scene.lock()["scene_sha256"],
                native_model_sha256=view.identity,
                native_state_sha256=hashlib.sha256(initial_state.tobytes()).hexdigest(),
                native_state_unchanged=True,
                native_geometry_given_to_reconstruction=False,
                static_mask_source="native opaque fixed-body labels; explicit simulation supervision",
                camera_trajectory="authored independent scan cameras; not robot navigation",
                samples=samples,
                denoised=True,
                appearance=initial["appearance"],
                frames=timing,
                **history,
            ),
        )
