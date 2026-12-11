"""Geometry-bound area lighting for explicit, state-preserving room renders.

Daylight radiance is an authored appearance assumption, not a measured light
fixture. The existing qualified interactive renderers stay intact.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np


def architectural_lights(model, data):
    """Resolve light frames from native world geometry, including body rotations."""

    def find(names):
        for name in names:
            try:
                return model.geom(name).id
            except KeyError:
                pass
        return None

    floor = find(("floor", "room_floor"))
    if floor is None:
        raise ValueError("Room lighting requires a named native floor")
    target = data.geom_xpos[floor].copy()
    target[2] += 1
    lights = []
    for names, kind, radiance in ((("window_glass", "window_panel"), "window", [9, 8.5, 7.5]),):
        identity = find(names)
        if identity is None:
            continue
        # These contracts describe box architecture, not arbitrary mesh bounds.
        if int(model.geom_type[identity]) != 6:
            raise ValueError("Area-light architecture must use native box geometry")
        size = model.geom_size[identity]
        thin = int(np.argmin(size))
        axes = [axis for axis in range(3) if axis != thin]
        rotation = data.geom_xmat[identity].reshape(3, 3)
        normal = rotation[:, thin].copy()
        center = data.geom_xpos[identity].copy()
        if np.dot(normal, target - center) < 0:
            normal *= -1
        u = rotation[:, axes[0]]
        v = np.cross(normal, u)
        half = size[axes].copy()
        # Just outside the glazing: native mullions and furnishings still
        # intercept light. No floating source inside the room's free space.
        center -= normal * (float(size[thin]) + 0.001)
        matrix = np.eye(4)
        matrix[:3, :3] = np.column_stack((u * half[0], v * half[1], normal))
        matrix[:3, 3] = center
        lights.append(
            dict(
                kind=kind,
                geometry=model.geom(identity).name,
                native_geom_id=int(identity),
                to_world=matrix.tolist(),
                radiance_rgb=radiance,
                area_m2=float(4 * np.prod(half)),
                calibrated=False,
            )
        )
    return lights


def install_room_lighting(tracer):
    """Replace legacy coordinate lights without changing geometry or native state."""
    lights = architectural_lights(tracer.model, tracer.data)
    tracer.definition.pop("window_light", None)
    tracer.definition.pop("ceiling_fill", None)
    for row in lights:
        tracer.definition[row["kind"] + "_light"] = dict(
            type="rectangle",
            to_world=tracer.mi.ScalarTransform4f(row["to_world"]),
            emitter=dict(type="area", radiance=dict(type="rgb", value=row["radiance_rgb"])),
        )
    tracer.scene = tracer.mi.load_dict(tracer.definition)
    tracer.parameters = tracer.mi.traverse(tracer.scene)
    return lights


def render_scene(scene, output, *, camera="overview", width=768, height=512, spp=32, denoise=True):
    """Render an inspected scene's reset geometry; never step or settle physics."""
    if not (64 <= width <= 4096 and 64 <= height <= 4096 and 1 <= spp <= 1024):
        raise ValueError("Use image dimensions 64–4096 and 1–1024 samples")
    output = Path(output)
    if output.exists():
        raise ValueError("Choose a new render directory to preserve earlier evidence")
    from .native_snapshot import renderer_library

    library = renderer_library()
    if library.is_dir() and str(library) not in sys.path:
        sys.path.append(str(library))
    import mujoco
    from PIL import Image

    from .room_pbr import RoomPathTracer

    model = mujoco.MjModel.from_xml_string(scene.xml)
    model.camera(camera)  # Reject missing camera names before building the renderer.
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    before = np.empty(mujoco.mj_stateSize(model, signature))
    mujoco.mj_getState(model, data, before, signature)
    tracer = RoomPathTracer(model, data, width=width, height=height, circular_rods=True)
    lights = install_room_lighting(tracer)
    image = tracer.render(camera, spp=spp, denoise=denoise)
    after = np.empty_like(before)
    mujoco.mj_getState(model, data, after, signature)
    np.testing.assert_array_equal(before, after)
    output.mkdir(parents=True, exist_ok=False)
    Image.fromarray(image).save(output / "view.png")
    receipt = dict(
        schema="roboscenario-room-lighting-render-v1",
        scene_lock=scene.lock(),
        native_model_sha256=hashlib.sha256(scene.xml.encode()).hexdigest(),
        native_backend="mujoco-" + mujoco.__version__,
        camera=camera,
        width=width,
        height=height,
        samples=spp,
        denoised=denoise,
        lights=lights,
        image_sha256=hashlib.sha256((output / "view.png").read_bytes()).hexdigest(),
        native_integration_state_unchanged=True,
        simulation_steps=0,
        state="native reset; not settled",
        physical_lighting_calibrated=False,
        interactive_renderer_changed=False,
        recording=False,
        generated_episodes=0,
        implementation_sha256={
            name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ("room_illumination.py", "room_pbr.py", "path_traced_camera.py")
        },
    )
    (output / "render.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return dict(
        directory=str(output), image=str(output / "view.png"), receipt=str(output / "render.json")
    )
