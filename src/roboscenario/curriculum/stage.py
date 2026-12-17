"""Session-only USD changes and measured joint position for offline task checks."""

import math

from .scene import file_hash


def configure(stage, package, task):
    from pxr import UsdPhysics as P

    if (
        sorted(file_hash(layer.realPath) for layer in stage.GetUsedLayers() if layer.realPath)
        != package["scene"]["layers"]
    ):
        raise ValueError("USD layers differ from scenario")
    stage.SetEditTarget(stage.GetSessionLayer())
    reset = task["reset"]
    if task["skill"] == "transfer":
        mass = P.MassAPI(stage.GetPrimAtPath(task["roles"]["item"]))
        ratio = reset["mass_kg"] / mass.GetMassAttr().Get()
        inertia = mass.GetDiagonalInertiaAttr()
        if inertia.HasAuthoredValueOpinion():
            inertia.Set(inertia.Get() * ratio)
        mass.GetMassAttr().Set(reset["mass_kg"])
        return
    joint = stage.GetPrimAtPath(reset["joint"])
    drive = P.DriveAPI(joint, "angular" if reset["kind"] == "hinge" else "linear")
    if not drive:
        raise ValueError("No drive for smoke trial")
    drive.GetTargetPositionAttr().Set(reset["start"])
    return drive


def position(stage, reset):
    from pxr import Gf, Usd, UsdGeom
    from pxr import UsdPhysics as P

    hinge = reset["kind"] == "hinge"
    joint = (P.RevoluteJoint if hinge else P.PrismaticJoint).Get(stage, reset["joint"])
    cache = UsdGeom.XformCache(Usd.TimeCode.Default())

    def frame(targets, pos, rot):
        transform = Gf.Matrix4d(1)
        if targets:
            transform = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(targets[0]))
        return transform.Transform(Gf.Vec3d(pos)), Gf.Rotation(
            transform.ExtractRotationQuat() * Gf.Quatd(rot)
        )

    a, r = frame(
        joint.GetBody0Rel().GetTargets(),
        joint.GetLocalPos0Attr().Get(),
        joint.GetLocalRot0Attr().Get(),
    )
    b, s = frame(
        joint.GetBody1Rel().GetTargets(),
        joint.GetLocalPos1Attr().Get(),
        joint.GetLocalRot1Attr().Get(),
    )
    axis = Gf.Vec3d.Axis("XYZ".index(joint.GetAxisAttr().Get()))
    if not hinge:
        return Gf.Dot(b - a, r.TransformDir(axis))
    q = (r.GetQuat().GetInverse() * s.GetQuat()).GetNormalized()
    angle = math.degrees(2 * math.atan2(Gf.Dot(q.GetImaginary(), axis), q.GetReal()))
    return (angle + 180) % 360 - 180


def draft(spec, output):
    """Create a separate world-fixed articulation proxy from a measured opening."""
    from pathlib import Path

    import numpy as np
    from pxr import Gf, Usd, UsdGeom
    from pxr import UsdPhysics as P

    from .scene import infer_motion

    track = np.array(spec["track_m"], float)
    motion = infer_motion(track)
    hinge = motion["kind"] == "hinge"
    bounds = np.asarray(spec["bounds_m"], float)
    if bounds.shape != (2, 3) or not np.isfinite(bounds).all() or np.any(bounds[1] <= bounds[0]):
        raise ValueError("Expected metric panel bounds")
    if np.any(track[0] < bounds[0] - 0.05) or np.any(track[0] > bounds[1] + 0.05):
        raise ValueError("Track must start on the closed panel")
    axis = np.array(motion["axis"])
    center = bounds.mean(0)
    pivot = np.asarray(motion.get("pivot_m", center))
    if hinge:
        vectors = track - pivot
        signed = np.cross(vectors[:-1], vectors[1:]) @ axis
        travel = motion["travel_deg"]
    else:
        signed = np.diff(track, axis=0) @ axis
        travel = motion["travel_m"]
    if signed.sum() < 0:
        axis = -axis
        signed = -signed
    if np.any(signed < 0) or (hinge and travel >= 180):
        raise ValueError("Supply one monotone opening below 180 degrees")
    obstacles = np.asarray(spec.get("obstacles_m", []), float).reshape(-1, 2, 3)
    if not np.isfinite(obstacles).all() or np.any(obstacles[:, 1] <= obstacles[:, 0]):
        raise ValueError("Invalid obstacle boxes")
    from itertools import product

    corners = np.array(list(product(*bounds.T)))
    for u in np.linspace(0, travel, 101):
        if hinge:
            angle = math.radians(u)
            v = corners - pivot
            points = (
                pivot
                + v * math.cos(angle)
                + np.cross(axis, v) * math.sin(angle)
                + np.outer(v @ axis, axis) * (1 - math.cos(angle))
            )
        else:
            points = corners + axis * u
        if np.any(
            np.all((points.max(0) > obstacles[:, 0]) & (points.min(0) < obstacles[:, 1]), axis=1)
        ):
            raise ValueError(f"Possible obstruction at {u:.4f} of observed travel")
    if Path(output).exists():
        raise FileExistsError(output)
    stage = Usd.Stage.CreateNew(str(output))
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    UsdGeom.SetStageUpAxis(stage, "Z")
    body = UsdGeom.Xform.Define(stage, "/Panel")
    body.AddTranslateOp().Set(Gf.Vec3d(*center))
    P.RigidBodyAPI.Apply(body.GetPrim())
    shape = UsdGeom.Cube.Define(stage, "/Panel/Proxy")
    shape.CreateSizeAttr(1)
    shape.AddScaleOp().Set(Gf.Vec3f(*(bounds[1] - bounds[0]).tolist()))
    P.CollisionAPI.Apply(shape.GetPrim())
    j = (P.RevoluteJoint if hinge else P.PrismaticJoint).Define(stage, "/Motion")
    j.CreateBody1Rel().SetTargets(["/Panel"])
    j.CreateAxisAttr("X")
    j.CreateLowerLimitAttr(0)
    j.CreateUpperLimitAttr(travel)
    rotation = Gf.Quatf(Gf.Rotation(Gf.Vec3d(1, 0, 0), Gf.Vec3d(*axis)).GetQuat())
    j.CreateLocalRot0Attr(rotation)
    j.CreateLocalRot1Attr(rotation)
    j.CreateLocalPos0Attr(Gf.Vec3f(*pivot.tolist()))
    j.CreateLocalPos1Attr(Gf.Vec3f(*(pivot - center).tolist()))
    drive = P.DriveAPI.Apply(j.GetPrim(), "angular" if hinge else "linear")
    drive.CreateTypeAttr("acceleration")
    drive.CreateStiffnessAttr(60)
    drive.CreateDampingAttr(15)
    drive.CreateTargetPositionAttr(0)
    stage.GetRootLayer().Save()
