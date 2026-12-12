"""Reconstruct a static room layer and evaluate independent image-only queries."""

import html
import json
import time
from pathlib import Path

import numpy as np

from .room_reconstruction_mesh import SurfaceRaycaster, evaluate_surface, export_surface
from .room_rgbd_capture import read_capture, sha256
from .room_rgbd_fusion import DenseTSDF
from .room_visual_localization import VisualLandmarkMap, pose_error


def evaluate_queries(output, frames, raycaster, visual_map):
    from PIL import Image

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for frame in frames:
        geometry, predicted = evaluate_surface(raycaster, frame)
        estimate = visual_map.localize(frame["rgb"], frame["calibration"]["K"])
        error = (
            pose_error(estimate["camera_to_world_cv"], frame["calibration"]["camera_to_world_cv"])
            if estimate["localized"]
            else None
        )
        localized = bool(error and error["translation_m"] <= 0.10 and error["rotation_deg"] <= 5.0)
        folder = output / frame["id"]
        folder.mkdir()
        Image.fromarray(frame["rgb"]).save(folder / "reference.png")
        Image.fromarray(predicted["rgb"]).save(folder / "reconstruction.png")
        valid = frame["static_mask"] & np.isfinite(frame["depth_m"])
        difference = np.abs(predicted["depth_m"] - frame["depth_m"])
        scale = np.clip(np.nan_to_num(difference, nan=0.15) / 0.15, 0, 1)
        error_image = np.stack((scale, 1 - scale, np.zeros_like(scale)), axis=-1)
        error_image[~valid] = 0
        Image.fromarray((error_image * 255).astype(np.uint8)).save(folder / "depth-error.png")
        np.savez_compressed(
            folder / "reprojection.npz",
            predicted_depth_m=predicted["depth_m"],
            reference_depth_m=frame["depth_m"],
            static_mask=frame["static_mask"],
        )
        results.append(
            dict(
                frame=frame["id"],
                split=frame["split"],
                geometry=geometry,
                image_only_localization=estimate,
                localization_error=error,
                localization_passed=localized,
                localization_acceptance=dict(maximum_translation_m=0.10, maximum_rotation_deg=5.0),
            )
        )
        print(
            f"Evaluated {frame['id']}: geometry={geometry['passed']}, image localization={localized}",
            flush=True,
        )
    return results


def write_inspector(output, result, mesh):
    output = Path(output)
    cards = []
    for query in result["queries"]:
        name = html.escape(query["frame"], quote=True)
        geometry = query["geometry"]
        translation = query["localization_error"]
        pose = (
            f"{translation['translation_m']:.3f} m, {translation['rotation_deg']:.2f}°"
            if translation
            else "Image localization rejected"
        )
        cards.append(f"""<article><h3>{name}</h3><div class="pair">
        <figure><img src="queries/{name}/reference.png" alt="Independent reference capture"><figcaption>Reference capture</figcaption></figure>
        <figure><img src="queries/{name}/reconstruction.png" alt="RGB fused static reconstruction"><figcaption>Static reconstruction</figcaption></figure></div>
        <p>Static coverage {geometry["reconstructed_static_coverage"]:.1%} · pose error {pose}</p></article>""")
    # A small self-contained point viewer works without external scripts, a GPU
    # renderer, or a network request. Full-resolution OBJ and arrays are retained.
    step = max(1, int(np.ceil(len(mesh["vertices"]) / 35000)))
    cloud = np.column_stack((mesh["vertices"][::step], mesh["colors"][::step])).round(4).tolist()
    document = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Room reconstruction</title><style>*{box-sizing:border-box}body{font:16px system-ui;background:#f5f3ee;color:#26382e;margin:0}
    main{max-width:1400px;margin:auto;padding:28px}p{line-height:1.6}article{background:#fff;border:1px solid #d5dbcf;border-radius:12px;padding:18px;margin:18px 0}
    .pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}figure{margin:0}img{width:100%}a{color:#31664a}
    canvas{width:100%;height:480px;background:#18241e;touch-action:none;border-radius:10px}figcaption{font-size:14px;color:#647266}
    @media(max-width:600px){.pair{grid-template-columns:1fr}main{padding:14px}canvas{height:340px}}</style><main>
    <h1>Reconstructed static room</h1><p>Rotate the captured surface with a drag; scroll to zoom.
    This view contains fused mapping pixels, not native scene meshes.</p><canvas id="surface" aria-label="Rotatable reconstructed surface points"></canvas>
    <p><a href="surface/surface.obj">Full surface OBJ</a> · <a href="surface/surface.png">RGB atlas</a> ·
    <a href="surface/model.xml">Static collision model</a> · <a href="reconstruction.json">Evidence and limits</a></p>"""
    document += "".join(cards)
    document += """<p>The static layer excludes articulated and movable assets. Baked RGB does not model changing reflections or lighting.
    These are controlled simulation results; real capture accuracy and robot policy transfer are not established.</p></main><script>
    const points=CLOUD,canvas=document.querySelector('#surface'),ctx=canvas.getContext('2d');
    const low=[0,1,2].map(i=>Math.min(...points.map(p=>p[i]))),high=[0,1,2].map(i=>Math.max(...points.map(p=>p[i])));
    const center=low.map((v,i)=>(v+high[i])/2),extent=Math.max(...low.map((v,i)=>high[i]-v));
    let yaw=.5,pitch=.6,zoom=1,drag=null;
    function draw(){const box=canvas.getBoundingClientRect();canvas.width=Math.round(box.width);canvas.height=Math.round(box.height);
    ctx.clearRect(0,0,canvas.width,canvas.height);const s=Math.min(canvas.width,canvas.height)*.82/extent*zoom,c=Math.cos(yaw),n=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
    const projected=points.map(p=>{const x=p[0]-center[0],y=p[1]-center[1],z=p[2]-center[2],a=c*x-n*y,b=n*x+c*y;return [a*s+canvas.width/2,(-z*cp+b*sp)*s+canvas.height/2,b*cp+z*sp,p]});
    projected.sort((a,b)=>a[2]-b[2]);for(const [x,y,z,p] of projected){ctx.fillStyle=`rgb(${p[3]},${p[4]},${p[5]})`;ctx.fillRect(x,y,2,2)}}
    canvas.addEventListener('pointerdown',e=>{drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)});
    canvas.addEventListener('pointermove',e=>{if(!drag)return;yaw+=(e.clientX-drag[0])*.008;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.clientY-drag[1])*.008));drag=[e.clientX,e.clientY];draw()});
    canvas.addEventListener('pointerup',()=>drag=null);canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.4,Math.min(4,zoom*Math.exp(-e.deltaY*.001)));draw()},{passive:false});
    new ResizeObserver(draw).observe(canvas);draw();</script></html>"""
    (output / "index.html").write_text(
        document.replace("CLOUD", json.dumps(cloud, separators=(",", ":")))
    )


def build_reconstruction(capture, output, *, voxel_size=0.03, evaluate_heldout=False):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    implementation = {
        name: sha256(Path(__file__).with_name(name))
        for name in (
            "room_rgbd_capture.py",
            "room_rgbd_fusion.py",
            "room_visual_localization.py",
            "room_photometric_pose.py",
            "room_reconstruction_mesh.py",
            "room_reconstruction_pipeline.py",
        )
    }
    try:
        metadata, mapping = read_capture(capture, split="mapping")
        volume = DenseTSDF.from_frames(mapping, voxel_size=voxel_size)
        for frame in mapping:
            volume.integrate(frame)
            print(f"Fused {frame['id']}", flush=True)
        mesh = volume.surface_mesh()
        boxes = volume.collision_boxes()
        surface = export_surface(output / "surface", mesh, boxes)
        visual = VisualLandmarkMap.from_frames(mapping)
        landmarks = visual.save(output / "visual-map")
        raycaster = SurfaceRaycaster(mesh)
        splits = ["development"] + (["heldout"] if evaluate_heldout else [])
        queries = []
        for split in splits:
            if any(row["split"] == split for row in metadata["frames"]):
                _, frames = read_capture(capture, split=split)
                queries.extend(frames)
        results = (
            evaluate_queries(output / "queries", queries, raycaster, visual) if queries else []
        )
        result = dict(
            schema="roboscenario-room-reconstruction-v1",
            built=True,
            passed=bool(
                results
                and all(row["geometry"]["passed"] and row["localization_passed"] for row in results)
            ),
            input_capture_sha256=sha256(Path(capture) / "capture.json"),
            provenance=metadata["provenance"],
            algorithms=dict(
                surface="projective TSDF / marching tetrahedra",
                localization="affine SIFT / reference hypotheses / PnP RANSAC / bounded RGB alignment",
            ),
            volume=dict(
                origin_m=volume.origin.tolist(),
                shape=list(volume.shape),
                voxel_size_m=volume.voxel_size,
                truncation_m=volume.truncation,
                observed_voxels=int((volume.weight > 0).sum()),
            ),
            surface=surface,
            visual_map=landmarks,
            queries=results,
            heldout_evaluated=evaluate_heldout,
            wall_seconds=time.monotonic() - started,
            used_native_geometry_for_fusion=False,
            used_query_pose_for_localization=False,
            gaussian_splat_model=False,
            real_world_transfer_qualified=False,
            current_rooms_promoted=False,
            implementation_sha256=implementation,
        )
        if any(
            sha256(Path(__file__).with_name(name)) != expected
            for name, expected in implementation.items()
        ):
            raise RuntimeError("Reconstruction source changed during execution; retain and rerun")
        (output / "reconstruction.json").write_text(
            json.dumps(result, indent=2, allow_nan=False) + "\n"
        )
        write_inspector(output, result, mesh)
        return result
    except BaseException as error:
        (output / "failure.json").write_text(
            json.dumps(dict(built=False, error=repr(error)), indent=2) + "\n"
        )
        raise
