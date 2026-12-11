"""Full source lamp visual/linkage diagnostic; no collision or wire qualification."""

import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
from PIL import Image

from roboscenario.lamp_linkage import source_lamp_linkage
from roboscenario.lamp_rig_surface import attach_lamp_source_surfaces, load_binding
from roboscenario.room_pbr import RoomPathTracer


def loop_gaps(model, data):
    gaps = []
    for i in range(model.neq):
        a, b = int(model.eq_obj1id[i]), int(model.eq_obj2id[i])
        first = data.xpos[a] + data.xmat[a].reshape(3, 3) @ model.eq_data[i, :3]
        second = data.xpos[b] + data.xmat[b].reshape(3, 3) @ model.eq_data[i, 3:6]
        gaps.append(float(np.linalg.norm(first - second)))
    return gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    folder = (
        Path(__file__).resolve().parents[1] / "runs/asset-candidates/desk-lamp-native-bindings-v1"
    )
    root, bodies, origins, manifest = source_lamp_linkage(folder)
    attach_lamp_source_surfaces(root, bodies, origins, manifest, folder)
    ET.SubElement(
        root.find("worldbody"),
        "geom",
        name="floor",
        type="plane",
        pos="0 0 -.10",
        size="2 2 .1",
        rgba=".34 .33 .30 1",
    )
    xml = ET.tostring(root, encoding="unicode")
    args.output.joinpath("model.xml").write_text(xml)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    for part in manifest["parts"]:
        arrays = load_binding(folder, part)
        for material in np.unique(arrays["material_ids"]):
            skin = model.skin(Path(part["mesh"]).stem + f"_{material}").id
            faces = model.skin_face[
                model.skin_faceadr[skin] : model.skin_faceadr[skin] + model.skin_facenum[skin]
            ]
            ids = faces.ravel()
            source = arrays["faces"][arrays["material_ids"] == material].ravel()
            positions = model.skin_vert[model.skin_vertadr[skin] + ids]
            uv = model.skin_texcoord[model.skin_texcoordadr[skin] + ids]
            np.testing.assert_allclose(positions, arrays["positions"][source], rtol=0, atol=4e-8)
            expected_uv = arrays["texcoords"][source].copy()
            expected_uv[:, 1] = 1 - expected_uv[:, 1]
            np.testing.assert_allclose(uv, expected_uv, rtol=0, atol=1e-7)
    assert model.nskinface == 25710 and abs(model.body_mass.sum() - 0.55) < 1e-12
    tracer = RoomPathTracer(model, data, width=768, height=768)
    camera = (
        np.array([1.15, -1.45, 0.95]),
        np.array([0.045, 0.035, 0.32]),
        np.array([0, 0, 1]),
        38,
    )

    def snapshot(name):
        spec = mujoco.mjtState.mjSTATE_INTEGRATION
        before = np.empty(mujoco.mj_stateSize(model, spec))
        mujoco.mj_getState(model, data, before, spec)
        image = tracer.render(spp=32, denoise=True, camera_pose=camera)
        after = np.empty_like(before)
        mujoco.mj_getState(model, data, after, spec)
        np.testing.assert_array_equal(before, after)
        Image.fromarray(image).save(args.output / f"{name}.png")

    snapshot("source-pose")
    maximum_gap, maximum_button_depth = 0.0, 0.0
    button = model.joint("button").qposadr[0]
    for i in range(12000):
        t = i * model.opt.timestep
        u = min(1.0, t / 3)
        weight = 10 * u**3 - 15 * u**4 + 6 * u**5
        for name, target in (
            ("base", 0.2),
            ("lower_b", 0.15),
            ("upper_b", -0.15),
            ("head_mount", 0.15),
            ("shade", 0.2),
        ):
            data.ctrl[model.actuator(name).id] = weight * target
        press = np.clip((t - 4.0) / 0.1, 0, 1) if t < 4.3 else np.clip((4.4 - t) / 0.1, 0, 1)
        data.ctrl[model.actuator("button").id] = -1.2 * (
            10 * press**3 - 15 * press**4 + 6 * press**5
        )
        mujoco.mj_step(model, data)
        maximum_gap = max(maximum_gap, *loop_gaps(model, data))
        maximum_button_depth = max(maximum_button_depth, -float(data.qpos[button]))
        if (
            not np.isfinite(data.qpos).all()
            or not np.isfinite(data.qvel).all()
            or any(w.number for w in data.warning)
        ):
            raise RuntimeError("The native source linkage became invalid.")
    snapshot("articulated")
    joints = {
        model.joint(i).name: float(data.qpos[model.jnt_qposadr[i]]) for i in range(model.njnt)
    }
    limit_error = max(
        0.0,
        float(np.max(model.jnt_range[:, 0] - data.qpos)),
        float(np.max(data.qpos - model.jnt_range[:, 1])),
    )
    tracking_error = max(
        abs(joints[name] - target)
        for name, target in (
            ("base", 0.2),
            ("lower_b", 0.15),
            ("upper_b", -0.15),
            ("head_mount", 0.15),
            ("shade", 0.2),
        )
    )
    minimum_surface_height = min(
        float(tracer.skin_geometry(i)[0].reshape(-1, 3)[:, 2].min()) for i in range(model.nskin)
    )
    passed = bool(
        maximum_gap < 0.001
        and 0.004 < maximum_button_depth <= 0.0063
        and abs(data.qpos[button]) < 0.001
        and limit_error < 0.005
        and tracking_error < 0.08
        and minimum_surface_height > -0.10
    )
    receipt = dict(
        passed=passed,
        scope="native closed linkages, spring tendons, driven button and full source visual/UV parity",
        native_version=mujoco.__version__,
        source_faces=int(model.nskinface),
        source_visuals_decimated=False,
        maximum_shared_pin_gap_m=maximum_gap,
        button_press_depth_m=maximum_button_depth,
        button_return_m=float(data.qpos[button]),
        button_protocol=dict(
            peak_force_N=1.2, ramp_seconds=0.1, abrupt_force_press_qualified=False
        ),
        joints=joints,
        maximum_joint_limit_error=limit_error,
        maximum_actuated_tracking_error_rad=tracking_error,
        minimum_visual_height_m=minimum_surface_height,
        mass_kg=float(model.body_mass.sum()),
        inertia_assumption="authored component masses; uniform surface geometry within each component",
        spring_parameters_calibrated=False,
        collision_geometry_qualified=False,
        wire_dynamics_qualified=False,
        robot_manipulation_qualified=False,
        public_profile_enabled=False,
        original_source_manifest_sha256=hashlib.sha256(
            (folder / "manifest.json").read_bytes()
        ).hexdigest(),
        model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
        rendering_preserves_native_state=True,
        recording=False,
    )
    args.output.joinpath("qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)
    if not passed:
        raise ValueError("The source linkage diagnostic failed.")


if __name__ == "__main__":
    main()
