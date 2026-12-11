"""Render native kitchens from varied viewpoints for contact-detector pretraining."""

import argparse
import hashlib
import json
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import mujoco
import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from scipy.spatial.transform import Rotation

from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_affordances import AffordanceLabels, project_target
from roboscenario.kitchen_tasks import (
    STATION_CLOSE_TASK,
    STATION_MUG_TASK,
    STATION_PANTRY_TASK,
    register_tasks,
)

SUPPORTED_TASKS = ("TurnOnMicrowave", "CloseDrawer", STATION_CLOSE_TASK, STATION_MUG_TASK, STATION_PANTRY_TASK)


def camera_frame(eye, look):
    direction = look - eye
    direction /= np.linalg.norm(direction)
    right = np.cross(direction, [0.0, 0.0, 1.0])
    if np.linalg.norm(right) < 1e-7:
        right = np.cross(direction, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right)
    return np.column_stack((right, np.cross(right, direction), -direction))


def put_camera(model, data, camera, eye, frame):
    body = model.cam_bodyid[camera]
    parent = data.xmat[body].reshape(3, 3)
    model.cam_pos[camera] = parent.T @ (eye - data.xpos[body])
    model.cam_quat[camera] = Rotation.from_matrix(parent.T @ frame).as_quat()[[3, 0, 1, 2]]
    mujoco.mj_forward(model, data)


def sample_supported_placement(adapter, initial, rng):
    """Vary known training objects on the worktop, preserving physical support."""
    env = adapter.env
    sim = env.sim
    item = env.objects["obj"]
    joint = item.joints[0]
    p0, px, py, _ = env.source_counter.get_ext_sites(relative=False)
    directions = np.array([px-p0, py-p0])
    widths = np.linalg.norm(directions, axis=1)
    directions /= widths[:, None]
    initial_rotation = Rotation.from_quat(initial[[4, 5, 6, 3]])
    shift_bounds = np.minimum(widths*.24, [.32, .32])
    for _ in range(24):
        shift = rng.uniform(-shift_bounds, shift_bounds)
        if np.linalg.norm(shift) < .075:
            continue
        rotation = Rotation.from_euler("z", rng.uniform(-.95, .95)) * initial_rotation
        position = initial[:3] + shift @ directions
        corners = np.asarray(item.get_bbox_points(trans=position, rot=rotation.as_quat()))
        support_xy = (corners-p0) @ directions.T
        if not (np.all(support_xy > .025) and np.all(support_xy < widths-.025)):
            continue
        trial = np.r_[position, rotation.as_quat()[[3, 0, 1, 2]]]
        sim.data.set_joint_qpos(joint, trial)
        sim.forward()
        item_body = env.obj_body_id["obj"]
        if any(contact.dist < -.003 and item_body in (
            sim.model.geom_bodyid[contact.geom1], sim.model.geom_bodyid[contact.geom2],
        ) for contact in sim.data.contact[:sim.data.ncon]):
            continue
        return True
    sim.data.set_joint_qpos(joint, initial)
    sim.forward()
    return False


def simulate(group, seed, count, size, *, semantic=False, mount_only=False, placement_variation=False):
    config = TaskConfig.from_dict(group["config"])
    headless = {k: v for k, v in config.kwargs.items() if k != "camera_vertical_fov_deg"}
    adapter = make_environment(replace(config, cameras=(), kwargs=headless))
    try:
        adapter.reset(seed)
        labels = AffordanceLabels(adapter)
        m, d = adapter.env.sim.model._model, adapter.env.sim.data._data
        for name, angle in config.kwargs.get("camera_vertical_fov_deg", {}).items():
            m.cam_fovy[m.camera(name).id] = angle
        target, front = labels.target_pose()
        original_target = target.copy()
        if labels.object_id is None:
            prefix = labels.fixture.name + "_"
            across = adapter.env.sim.data.get_body_xmat(labels.fixture.root_body)[:, 0]
        else:
            prefix = adapter.env.objects["obj"].naming_prefix
            across = np.cross([0., 0., 1.], front)
            across /= max(1e-6, np.linalg.norm(across))
        touched = [i for i in range(m.ngeom) if m.geom(i).name.startswith(prefix)]
        cams = [m.camera(name).id for name in config.cameras if "agentview" in name]
        if len(cams) != 2:
            raise ValueError("Use both native externally mounted RGB views")
        originals = {idx: (m.cam_pos[idx].copy(), m.cam_quat[idx].copy(), d.cam_xpos[idx].copy(),
                           d.cam_xmat[idx].reshape(3, 3).copy()) for idx in cams}
        right = adapter.env.robots[0].part_controllers["right"]
        relative = right.origin_ori.T
        moving = placement_variation and group["split"] == "training"
        if moving:
            obj_joint = adapter.env.objects["obj"].joints[0]
            initial_object = d.qpos[m.joint(obj_joint).qposadr[0]:][:7].copy()
        target_by_frame = np.empty((count, 3), dtype=np.float32)
        package_axes = np.empty((count,3),dtype=np.float32) if config.task==STATION_PANTRY_TASK else None
        placement_changed = np.zeros(count, dtype=bool)
        m.vis.global_.offwidth, m.vis.global_.offheight = size, size
        rng = np.random.default_rng(int.from_bytes(hashlib.sha256(
            f"{group['id']}/{seed}".encode()
        ).digest()[:8], "big"))
        obs = np.empty((count, size, size, 3), dtype=np.uint8)
        pix = np.full((count, 2), np.nan, dtype=np.float32)
        in_frame = np.zeros(count, dtype=bool)
        direct = np.zeros(count, dtype=bool)
        extrinsics = np.empty((count, 12), dtype=np.float32)
        fov = np.empty(count, dtype=np.float32)
        modes = np.empty(count, dtype=np.uint8)
        camera_indices = np.empty(count, dtype=np.uint8)
        fixture_masks = np.empty((count, size, size), dtype=bool) if semantic else None
        with ExitStack() as context:
            renderer = context.enter_context(mujoco.Renderer(m, height=size, width=size))
            mask_renderer = None
            if semantic:
                samples = m.vis.quality.offsamples
                # Discrete object IDs must not be blended by multisample edge smoothing.
                m.vis.quality.offsamples = 0
                mask_renderer = context.enter_context(mujoco.Renderer(m, height=size, width=size))
                m.vis.quality.offsamples = samples
                mask_renderer.enable_segmentation_rendering()
            option = mujoco.MjvOption()
            option.geomgroup[0], option.geomgroup[1] = 0, 1
            for i in range(count):
                if moving and i >= 2:
                    placement_changed[i] = (sample_supported_placement(adapter, initial_object, rng) if i % 2 == 0
                                            else placement_changed[i-1])
                    target, front = labels.target_pose()
                target_by_frame[i] = relative @ (target - right.origin_pos)
                if package_axes is not None:
                    package_axes[i] = relative@front
                camera_indices[i] = i % 2
                cam = cams[i % 2]
                pos, quat, eye, optical = originals[cam]
                mode = i % 5
                if i < 2:
                    m.cam_pos[cam], m.cam_quat[cam] = pos, quat
                    mujoco.mj_forward(m, d)
                    modes[i] = 0
                elif mount_only or mode < (4 if semantic else 2):
                    offset = rng.normal(0, 0.028 if mount_only else 0.063 if semantic else 0.084, 3)
                    angle = rng.normal(0, 3 if mount_only else 5 if semantic else 8, 3)
                    rotation = Rotation.from_euler("xyz", angle, degrees=True).as_matrix()
                    put_camera(m, d, cam, eye + offset, optical @ rotation)
                    modes[i] = 1
                else:
                    eye = target + front * rng.uniform(0.34, 1.48) + across * rng.uniform(-0.55, 0.65)
                    eye += [0.0, 0.0, rng.uniform(-0.28, 0.39)]
                    look = target + across * rng.uniform(-0.42, 0.52)
                    look += [0.0, 0.0, rng.uniform(-0.36, 0.36)]
                    if mode == 4:
                        look -= across * 0.48
                    put_camera(m, d, cam, eye, camera_frame(eye, look))
                    modes[i] = 2
                renderer.update_scene(d, camera=cam, scene_option=option)
                obs[i] = renderer.render()
                if mask_renderer is not None:
                    mask_renderer.update_scene(d, camera=cam, scene_option=option)
                    segments = mask_renderer.render()
                    fixture_masks[i] = (segments[:, :, 1] == mujoco.mjtObj.mjOBJ_GEOM) & np.isin(
                        segments[:, :, 0], touched
                    )
                eye = d.cam_xpos[cam].copy()
                camera_rot = d.cam_xmat[cam].reshape(3, 3)
                point = project_target(target, eye, camera_rot, m.cam_fovy[cam], (size, size))
                fov[i] = m.cam_fovy[cam]
                extrinsics[i] = np.r_[relative @ (eye - right.origin_pos), (relative @ camera_rot).ravel()]
                if point["uv_px"] is not None:
                    pix[i] = point["uv_px"]
                if point["in_frame"]:
                    in_frame[i] = True
                    delta = target - eye
                    distance = np.linalg.norm(delta)
                    gid = np.zeros(1, dtype=np.int32)
                    hit = mujoco.mj_ray(m, d, eye, delta / distance, None, True, -1, gid)
                    name = m.geom(gid[0]).name if gid[0] >= 0 else ""
                    at_handle = ((config.task in ("CloseDrawer", STATION_CLOSE_TASK)
                                  and name.startswith(prefix + "door_handle_"))
                                 or (config.task == STATION_MUG_TASK and name.startswith(prefix)
                                     and ("_handle_collision_" in name or "_handle_visual_" in name)))
                    hits_package = config.task==STATION_PANTRY_TASK and name.startswith(prefix)
                    direct[i] = hit < 0 or hit >= distance - 0.013 or at_handle or hits_package
        return {"rgb": obs, "uv_px": pix, "in_frame": in_frame, "ray_visible": direct,
                "camera_in_robot_frame": extrinsics, "camera_vertical_fov": fov,
                "camera_index": camera_indices, "camera_mode": modes,
                "target_xyz_base_m": relative @ (original_target - right.origin_pos),
                **({"frame_target_xyz_base_m": target_by_frame, "placement_changed": placement_changed}
                   if placement_variation else {}),
                **({"frame_package_narrow_axis_base":package_axes,
                    "pantry_preset":np.asarray(adapter.env.package.name)} if package_axes is not None else {}),
                **({"fixture_mask": fixture_masks} if fixture_masks is not None else {})}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=56)
    parser.add_argument("--size", type=int, default=160)
    parser.add_argument("--split", choices=("all", "training", "evaluation"), default="all")
    parser.add_argument("--semantic", action="store_true", help="Add native fixture masks and emphasize mount variation")
    parser.add_argument("--mount-only", action="store_true",
                        help="Use only native views and nearby mount perturbations")
    parser.add_argument("--mug-placement-variation", action="store_true",
                        help="Vary supported object pose only in noncanonical training renders")
    parser.add_argument("--package-placement-variation",action="store_true",
                        help="Vary supported package pose only in noncanonical training renders")
    parser.add_argument("--task", choices=SUPPORTED_TASKS, default=SUPPORTED_TASKS[0])
    parser.add_argument("--room", action="append", help="Restrict a worker to listed rooms")
    args = parser.parse_args()
    if args.frames < 2 or not 32 <= args.size <= 512:
        raise ValueError("Use at least two frames and a supported image size")
    if args.mug_placement_variation and (args.task != STATION_MUG_TASK or not args.mount_only):
        parser.error("Mug placement variation uses native-mounted camera pairs on the mug task")
    if args.package_placement_variation and (args.task!=STATION_PANTRY_TASK or not args.mount_only):
        parser.error("Package placement variation uses native-mounted camera pairs on the package task")
    plan = json.loads(args.plan.read_text())
    rows = [g for g in plan["groups"] if g["config"]["task"] == args.task
            and (args.split == "all" or g["split"] == args.split)
            and (not args.room or g["room"] in args.room)]
    if not rows:
        raise ValueError(f"Need a native {args.task} group")
    if args.room and set(args.room) != {g["room"] for g in rows}:
        raise ValueError("Requested room missing from this vision plan")
    if args.task in (STATION_CLOSE_TASK, STATION_MUG_TASK, STATION_PANTRY_TASK):
        register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "plan.json", plan)
    all_cases = []
    for group in rows:
        for seed in plan["suite"]["seeds"]:
            row = {"group": group["id"], "split": group["split"], "seed": seed}
            try:
                packet = simulate(group, seed, args.frames, args.size,
                                  semantic=args.semantic, mount_only=args.mount_only,
                                  placement_variation=args.mug_placement_variation or args.package_placement_variation)
                path = args.output / f"{group['id']}-seed-{seed}.npz"
                with path.open("xb") as stream:
                    np.savez_compressed(stream, **packet)
                row.update({"archive": path.name, "sha256": file_hash(path),
                            "frames": args.frames, "direct_projection_count": int(packet["ray_visible"].sum())})
                if args.semantic:
                    row["fixture_visible_count"] = int(packet["fixture_mask"].any(axis=(1, 2)).sum())
                if args.mug_placement_variation or args.package_placement_variation:
                    row["changed_placement_frames"] = int(packet["placement_changed"].sum())
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {error}"
            all_cases.append(row)
            write_json(args.output / f"{group['id']}-seed-{seed}.json", row)
            print(json.dumps(row), flush=True)
    write_json(args.output / "summary.json", {
        "scope": "Privileged static visual pretraining renders, no robot action demonstrations",
        "plan_sha256": digest(plan), "shader_views": {0: "native", 1: "mount perturbation", 2: "virtual orbit"},
        "source_sha256": file_hash(__file__), "size": args.size, "semantic": args.semantic,
        "mount_only": args.mount_only,
        "mug_placement_variation": args.mug_placement_variation,
        **({"package_placement_variation": True} if args.package_placement_variation else {}),
        "target_task": args.task,
        "episodes": all_cases,
    })
    return int(any("error" in row for row in all_cases))


if __name__ == "__main__":
    raise SystemExit(main())
