"""Portable, calibrated room observation bundles and an offline visual inspector."""

import hashlib
import html
import json
import re
from pathlib import Path

import numpy as np

from .room_observations import unproject


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_observation_bundle(
    output,
    observations,
    state,
    receipt,
    *,
    room,
    scene_lock,
    native_model_sha256,
    ray_checks=None,
    snapshot_data=None,
):
    """Create a new evidence bundle; never overwrite an earlier run."""
    from PIL import Image

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    views = []
    for camera, observation in observations.items():
        if not re.fullmatch(r"[A-Za-z0-9_-]+", camera):
            raise ValueError("Use a safe native camera name")
        if observation["calibration"]["name"] != camera:
            raise ValueError("Observation camera identity differs from calibration")
        folder = output / camera
        folder.mkdir()
        rgb, depth = observation["rgb"], observation["depth_m"]
        Image.fromarray(rgb).save(folder / "rgb.png")
        arrays = {
            key: observation[key]
            for key in (
                "depth_m",
                "normals_world",
                "geom_id",
                "body_id",
                "flex_id",
                "skin_id",
            )
        }
        np.savez_compressed(folder / "geometry.npz", **arrays)
        valid = np.isfinite(depth)
        max_depth = max(1e-6, float(np.percentile(depth[valid], 98))) if valid.any() else 1.0
        shade = np.clip(np.nan_to_num(depth, nan=max_depth) / max_depth, 0, 1)
        colors = np.stack((1 - shade, np.sin(shade * np.pi), shade), axis=-1)
        colors[~valid] = 0
        Image.fromarray((colors * 255).astype(np.uint8)).save(folder / "depth.png")
        normal = np.nan_to_num(observation["normals_world"] * 0.5 + 0.5)
        Image.fromarray((np.clip(normal, 0, 1) * 255).astype(np.uint8)).save(folder / "normals.png")
        ids = observation["body_id"].astype(np.int64)
        labels = ids.copy()
        for key, offset in (("flex_id", 100000), ("skin_id", 200000)):
            selected = observation[key] >= 0
            labels[selected] = observation[key][selected] + offset
        instance = np.stack(
            ((labels * 73 + 41) % 256, (labels * 151 + 97) % 256, (labels * 199 + 137) % 256),
            axis=-1,
        ).astype(np.uint8)
        instance[labels < 0] = 0
        Image.fromarray(instance).save(folder / "instances.png")
        # A point-cloud artifact connects the appearance and metric geometry.
        points = unproject(depth, observation["calibration"])
        np.savez_compressed(
            folder / "points.npz",
            xyz_world_m=points[valid].astype(np.float32),
            rgb=rgb[valid],
            native_body_id=ids[valid].astype(np.int32),
            native_flex_id=observation["flex_id"][valid],
            native_skin_id=observation["skin_id"][valid],
        )
        (folder / "camera.json").write_text(json.dumps(observation["calibration"], indent=2) + "\n")
        views.append(
            dict(
                camera=camera,
                calibration=observation["calibration"],
                valid_depth_fraction=float(valid.mean()),
                depth_preview_max_m=max_depth,
                visible_body_ids=np.unique(ids[ids >= 0]).tolist(),
                native_visual_ray_comparison=(ray_checks or {}).get(camera),
            )
        )
    np.savez_compressed(output / "state.npz", integration_state=state, **(snapshot_data or {}))
    (output / "scene-lock.json").write_text(json.dumps(scene_lock, indent=2) + "\n")
    index = dict(
        room=room,
        native_model_sha256=native_model_sha256,
        views=views,
        scene_sha256=scene_lock["scene_sha256"],
        files_sha256={
            str(file.relative_to(output)): digest(file)
            for file in sorted(output.rglob("*"))
            if file.is_file()
        },
        implementation_sha256={
            name: digest(Path(__file__).with_name(name))
            for name in (
                "room_observations.py",
                "room_sensor_session.py",
                "room_observation_export.py",
                "room_pbr.py",
                "room_illumination.py",
                "room_sensor_camera.py",
                "room_sensor_materials.py",
            )
        },
    )
    index = {**receipt, **index}
    (output / "observation.json").write_text(json.dumps(index, indent=2, allow_nan=False) + "\n")
    write_inspector(output, index)
    return index


def verify_observation_bundle(output):
    """Verify saved bytes, axial geometry and camera/point-cloud correspondence."""
    from PIL import Image

    output = Path(output).resolve()
    index = json.loads((output / "observation.json").read_text())
    if index.get("schema") != "roboscenario-room-observation-v1":
        raise ValueError("Unsupported room observation schema")
    for name, expected in index["files_sha256"].items():
        path = (output / name).resolve()
        if not path.is_relative_to(output) or not path.is_file() or digest(path) != expected:
            raise ValueError("Observation file changed or is missing: " + name)
    with np.load(output / "state.npz", allow_pickle=False) as saved:
        if (
            hashlib.sha256(saved["integration_state"].tobytes()).hexdigest()
            != index["state_sha256"]
        ):
            raise ValueError("Observation state identity differs")
    cameras = []
    for view in index["views"]:
        camera = view["camera"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", camera) or camera in cameras:
            raise ValueError("Invalid or duplicate saved camera")
        cameras.append(camera)
        folder = output / camera
        calibration = json.loads((folder / "camera.json").read_text())
        if calibration != view["calibration"] or calibration["name"] != camera:
            raise ValueError("Saved camera calibration differs from observation")
        width, height = calibration["width"], calibration["height"]
        if (width, height) != (index["width"], index["height"]):
            raise ValueError("Saved camera and observation resolution differ")
        rgb = np.asarray(Image.open(folder / "rgb.png"))
        if rgb.shape != (height, width, 3):
            raise ValueError("Saved RGB resolution differs from camera")
        transform = np.asarray(calibration["camera_to_world_cv"])
        np.testing.assert_allclose(
            transform @ np.asarray(calibration["world_to_camera_cv"]), np.eye(4), atol=1e-10
        )
        np.testing.assert_allclose(transform[:3, :3].T @ transform[:3, :3], np.eye(3), atol=1e-10)
        with np.load(folder / "geometry.npz", allow_pickle=False) as arrays:
            depth = arrays["depth_m"]
            if depth.shape != (height, width) or np.isinf(depth).any():
                raise ValueError("Invalid saved depth")
            valid = np.isfinite(depth)
            if valid.any():
                if depth[valid].min() < calibration["near_clip_m"] - 1e-5 or (
                    depth[valid].max() > calibration["far_clip_m"] + 1e-4
                ):
                    raise ValueError("Saved depth lies outside the camera frustum")
                np.testing.assert_allclose(
                    np.linalg.norm(arrays["normals_world"][valid], axis=-1), 1, atol=1e-5
                )
            points = unproject(depth, calibration)[valid].astype(np.float32)
            for key in ("geom_id", "body_id", "flex_id", "skin_id"):
                if arrays[key].shape != depth.shape or arrays[key].dtype.kind != "i":
                    raise ValueError("Invalid native geometry labels")
            with np.load(folder / "points.npz", allow_pickle=False) as cloud:
                np.testing.assert_array_equal(cloud["xyz_world_m"], points)
                np.testing.assert_array_equal(cloud["rgb"], rgb[valid])
                np.testing.assert_array_equal(cloud["native_body_id"], arrays["body_id"][valid])
    if cameras != index["synchronized_camera_names"]:
        raise ValueError("Saved synchronized camera set differs")
    return dict(
        passed=True,
        room=index["room"],
        cameras=cameras,
        verified_files=len(index["files_sha256"]),
        state_sha256=index["state_sha256"],
    )


def write_inspector(output, index):
    cards = []
    for view in index["views"]:
        camera = html.escape(view["camera"], quote=True)
        cards.append(f'''<article><h2>{camera}</h2>
          <img src="{camera}/rgb.png" alt="{camera} native room observation">
          <nav>{"".join(f'<button data-image="{camera}/{kind}.png">{label}</button>' for kind, label in (("rgb", "RGB"), ("depth", "Depth"), ("normals", "Normals"), ("instances", "Objects")))}</nav>
          <a href="{camera}/camera.json">Camera calibration</a> ·
          <a href="{camera}/geometry.npz">Depth and labels</a> ·
          <a href="{camera}/points.npz">Point cloud</a></article>''')
    title = html.escape(index["room"].replace("-", " ").title())
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1">
      <title>{title} · Room observations</title>
      <style>
      *{{box-sizing:border-box}}body{{margin:0;background:#f5f3ee;color:#26382e;font:16px system-ui}}
      main{{max-width:1400px;margin:auto;padding:28px}}h1{{margin-bottom:8px}}p{{line-height:1.6}}
      .views{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:20px}}
      article{{background:white;padding:20px;border:1px solid #d6d9ce;border-radius:12px}}
      article img{{display:block;width:100%;aspect-ratio:{index["width"]}/{index["height"]};object-fit:contain;background:#202822}}
      h2{{font-size:18px}}nav{{display:flex;gap:8px;margin:14px 0;flex-wrap:wrap}}
      button{{padding:8px 12px;background:#e7ece4;border:1px solid #b9c9b9;border-radius:6px;cursor:pointer}}
      a{{color:#31664a}}small{{display:block;line-height:1.6}}code{{overflow-wrap:anywhere}}
      </style><main><h1>{title}</h1>
      <p>RGB and metric geometry from one native state at {index["time_s"]:.4f} seconds.
      Lighting: {html.escape(index["illumination"])}. All cameras use the same physical state.</p>
      <div class="views">{"".join(cards)}</div>
      <p><a href="observation.json">Observation manifest</a> · <a href="scene-lock.json">Scene identity</a>
      · <a href="state.npz">Native state</a></p>
      <small>Depth is the first visual surface, including glass. Normals use world axes.
      Object colours identify native bodies, cloth/rod flexes and skins; black is unlabelled.
      Lighting and materials are authored. This inspection does not establish real-world transfer.</small>
      <small>Scene <code>{index["scene_sha256"]}</code></small></main>
      <script>document.querySelectorAll('button[data-image]').forEach(button=>button.addEventListener('click',()=>{{
      const image=button.closest('article').querySelector('img');image.src=button.dataset.image;
      image.alt=button.textContent+' observation';}}));</script></html>"""
    (Path(output) / "index.html").write_text(document)


def export_room(
    room,
    output,
    *,
    width=256,
    height=192,
    samples=16,
    denoise=False,
    cameras=None,
    illumination="daylight",
):
    from .room_sensor_session import open_room, sensor_renderer

    output = Path(output)
    if output.exists():
        raise ValueError("Choose a new observation directory to preserve earlier evidence")
    with open_room(room) as view:
        renderer = sensor_renderer(
            view, room, width=width, height=height, illumination=illumination
        )
        selected = cameras or ("overview", "rover_front", "robot0_eye_in_hand")
        observations, state, receipt = renderer.capture(
            view.data, selected, samples=samples, denoise=denoise
        )
        checks = {name: renderer.ray_consistency(value) for name, value in observations.items()}
        model = view.model
        receipt["native_objects"] = [
            dict(
                native_body_id=i,
                name=model.body(i).name or f"body:{i}",
            )
            for i in range(model.nbody)
        ]
        import mujoco

        receipt["native_flexes"] = [
            dict(
                native_flex_id=i,
                name=mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_FLEX, i),
                dimension=int(model.flex_dim[i]),
            )
            for i in range(model.nflex)
        ]
        index = write_observation_bundle(
            output,
            observations,
            state,
            receipt,
            room=room,
            scene_lock=view.scene.lock(),
            native_model_sha256=view.identity,
            ray_checks=checks,
            snapshot_data=dict(
                qpos=view.data.qpos.copy(), qvel=view.data.qvel.copy(), ctrl=view.data.ctrl.copy()
            ),
        )
        verification = verify_observation_bundle(output)
    return dict(
        room=room,
        directory=str(output),
        inspector=str(output / "index.html"),
        cameras=len(index["views"]),
        time_s=index["time_s"],
        wall_seconds=index["wall_seconds"],
        scene_sha256=index["scene_sha256"],
        native_state_unchanged=index["native_integration_state_and_solver_caches_unchanged"],
        real_world_transfer_qualified=False,
        bundle_verified=verification["passed"],
    )
