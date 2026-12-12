"""Metric scene evidence. Only collision shapes can establish a receptacle."""

import hashlib
import json
from pathlib import Path

import numpy as np


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def box(bounds):
    return np.array([bounds.GetMin(), bounds.GetMax()])


def cavity(shapes):
    """Find a horizontal base surrounded by four overlapping wall panels."""
    for base in shapes:
        size = base[1] - base[0]
        if min(size[:2]) < max(0.08, 2 * size[2]):
            continue
        floor = base[1, 2]
        inner = base.copy()
        rims = []
        for axis in (0, 1):
            other = 1 - axis
            walls = [
                w
                for w in shapes
                if w[0, 2] <= floor + 0.005
                and w[1, 2] > floor + 0.04
                and w[1, axis] - w[0, axis] < 0.3 * size[axis]
                and w[0, other] <= base[0, other] + 0.1 * size[other]
                and w[1, other] >= base[1, other] - 0.1 * size[other]
            ]
            for side in (0, 1):
                for wall in walls:
                    if wall[0, axis] - 0.01 <= base[side, axis] <= wall[1, axis] + 0.01:
                        inner[side, axis] = wall[1 - side, axis]
                        rims.append(wall[1, 2])
                        break
        if len(rims) == 4:
            inner[0, :2] += 0.01
            inner[1, :2] -= 0.01
            inner[:, 2] = floor, min(rims)
            if np.all(inner[1] > inner[0]) and not any(
                np.all(np.minimum(w[1], inner[1]) - np.maximum(w[0], inner[0]) > 0.002)
                for w in shapes
            ):
                return inner.tolist()
    return None


def infer_motion(samples):
    """Fit a tracked feature to a line or planar arc. Travel is observed only."""
    points = np.asarray(samples, float)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 5 or not np.isfinite(points).all():
        raise ValueError("Supply at least five finite xyz samples in metres")
    center = points.mean(0)
    x = points - center
    _, _, basis = np.linalg.svd(x, full_matrices=False)
    uv = x @ basis[:2].T
    if np.ptp(uv[:, 0]) < 0.04:
        raise ValueError("Insufficient travel")
    if np.max(np.linalg.norm(x - uv[:, :1] * basis[0], axis=1)) < 0.002:
        return dict(kind="slide", axis=basis[0].tolist(), travel_m=float(np.ptp(uv[:, 0])))
    a, b, c = np.linalg.lstsq(
        np.column_stack((2 * uv, np.ones(len(x)))), (uv**2).sum(1), rcond=None
    )[0]
    pivot = center + np.array([a, b]) @ basis[:2]
    radii = np.linalg.norm(points - pivot, axis=1)
    travel = np.degrees(np.ptp(np.unwrap(np.arctan2(uv[:, 1] - b, uv[:, 0] - a))))
    if max(abs(x @ basis[2])) > 0.003 or np.ptp(radii) > 0.005 or travel < 20 or travel > 360:
        raise ValueError("Ambiguous motion, capture another opening sequence")
    return dict(
        kind="hinge", axis=basis[2].tolist(), pivot_m=pivot.tolist(), travel_deg=float(travel)
    )


def inventory(path, room, split, notes=None):
    from pxr import Usd, UsdGeom
    from pxr import UsdPhysics as P

    stage = Usd.Stage.Open(str(path))
    if not stage or not room.strip() or split not in ("train", "development", "heldout"):
        raise ValueError("Specify source room and split")
    if not (
        UsdGeom.StageHasAuthoredMetersPerUnit(stage)
        and stage.HasAuthoredMetadata("upAxis")
        and UsdGeom.GetStageUpAxis(stage) == "Z"
        and UsdGeom.GetStageMetersPerUnit(stage) == 1
    ):
        raise ValueError("Export an explicitly Z-up, metre-scale USD")
    notes = notes or {}
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default", "render", "proxy"], False, True)
    joints = {}
    for p in stage.Traverse():
        if p.IsA(P.Joint):
            j = P.Joint(p)
            for target in j.GetBody1Rel().GetTargets():
                joints.setdefault(str(target), []).append(p)
    objects = {}
    for p in stage.Traverse():
        key = str(p.GetPath())
        if not p.HasAPI(P.RigidBodyAPI) and key not in notes:
            continue
        label = p.GetDisplayName() or p.GetName()
        note = notes.get(key, {})
        bounds = cache.ComputeWorldBound(p).ComputeAlignedRange()
        if bounds.IsEmpty():
            continue
        shapes = [
            q
            for q in Usd.PrimRange(p)
            if q.HasAPI(P.CollisionAPI) and P.CollisionAPI(q).GetCollisionEnabledAttr().Get()
        ]
        cubes = [
            box(cache.ComputeWorldBound(q).ComputeAlignedRange())
            for q in shapes
            if q.IsA(UsdGeom.Cube)
        ]
        body = P.RigidBodyAPI(p)
        mass = P.MassAPI(p).GetMassAttr().Get()
        obj = objects[key] = dict(
            label=label,
            bounds=box(bounds).tolist(),
            mass_kg=mass,
            collisions=len(shapes),
            role="unknown",
            evidence="USD",
            blocked=note.get("blocked", False),
        )
        if "track_m" in note:
            obj["motion_proposal"] = infer_motion(note["track_m"])
        if note.get("exclude"):
            obj["reason"] = str(note["exclude"])
            continue
        if not shapes or label.startswith(("robot0_", "mobilebase0_", "gripper0_")):
            obj["reason"] = "missing collider or robot link"
            continue
        if key in joints:
            if len(joints[key]) != 1:
                continue
            joint = joints[key][0]
            hinge = joint.IsA(P.RevoluteJoint)
            if not hinge and not joint.IsA(P.PrismaticJoint):
                continue
            j = (P.RevoluteJoint if hinge else P.PrismaticJoint)(joint)
            lo, hi = j.GetLowerLimitAttr().Get(), j.GetUpperLimitAttr().Get()
            if not (np.isfinite([lo, hi]).all() and lo <= 0 <= hi and hi > lo):
                obj["reason"] = "unknown travel"
                continue
            obj.update(
                role="joint",
                kind="hinge" if hinge else "slide",
                joint=str(joint.GetPath()),
                limits=[lo, hi],
                axis=str(j.GetAxisAttr().Get()),
                anchor_local=list(j.GetLocalPos1Attr().Get()),
            )
        elif (inside := cavity(cubes)) is not None:
            obj.update(role="container", interior=inside, evidence="box collider floor and walls")
        elif any(word in label.lower() for word in ("basket", "hamper", "door", "drawer", "drum")):
            obj["reason"] = "unverified interior or motion"
        elif (
            body
            and body.GetRigidBodyEnabledAttr().Get()
            and not body.GetKinematicEnabledAttr().Get()
            and mass
            and mass > 0
        ):
            obj.update(role="item", grasp_candidate_m=np.mean(obj["bounds"], 0).tolist())
    for key, obj in objects.items():
        if obj["role"] != "item":
            continue
        pos = np.asarray(obj["grasp_candidate_m"])
        for candidate, part in objects.items():
            if (
                part["role"] != "joint"
                or part["kind"] != "hinge"
                or "door" not in part["label"].lower()
            ):
                continue
            low, high = np.asarray(part["bounds"])
            normal = int(np.argmin((high - low)[:2]))
            tangent = 1 - normal
            if (
                low[tangent] < pos[tangent] < high[tangent]
                and low[2] < pos[2] < high[2]
                and abs(pos[normal] - (low[normal] + high[normal]) / 2) < 0.5
            ):
                obj["access_candidate"] = candidate
                break
        if "access" in notes.get(key, {}):
            obj["access_candidate"] = notes[key]["access"]
        if (
            obj.get("access_candidate")
            and objects.get(obj["access_candidate"], {}).get("role") != "joint"
        ):
            raise ValueError("Access annotation must identify a joint body")
    if notes.keys() - objects.keys():
        raise ValueError("Annotation refers to missing or empty prim")
    if not objects:
        raise ValueError(
            "No functional evidence. Segment the reconstruction and supply prim annotations or physics."
        )
    layers = sorted(file_hash(layer.realPath) for layer in stage.GetUsedLayers() if layer.realPath)
    return dict(
        schema="scene-v1",
        room=room,
        split=split,
        source=str(Path(path)),
        layers=layers,
        frame="Z-up metres",
        annotations=notes,
        objects=objects,
    )


def mapping_evidence(scene, folder):
    """Count mapping views with depth points in each proposed world box."""
    from ..room_rgbd_capture import read_capture

    _, frames = read_capture(folder, split="mapping")
    views = {k: [] for k in scene["objects"]}
    for frame in frames:
        cal = frame["calibration"]
        d = frame["depth_m"][::4, ::4]
        v, u = np.where(np.isfinite(d))
        rays = np.stack((u * 4, v * 4, np.ones_like(u)))
        pose = np.asarray(cal["camera_to_world_cv"])
        xyz = (pose[:3, :3] @ np.linalg.solve(cal["K"], rays)) * d[v, u] + pose[:3, 3:4]
        for k, obj in scene["objects"].items():
            low, high = np.asarray(obj["bounds"])[:, :, None]
            if np.count_nonzero(((xyz >= low - 0.005) & (xyz <= high + 0.005)).all(0)) >= 5:
                views[k].append(frame["id"])
    return dict(mapping_views=views, capture=file_hash(Path(folder) / "capture.json"))
