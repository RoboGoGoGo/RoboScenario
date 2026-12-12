"""Inspect stage dependencies, physics descriptors, poses and drive frames offline."""

import json
import sys
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdUtils
from pxr import UsdGeom as G
from pxr import UsdPhysics as P

ROOMS = ["living-room", "bedroom", "laundry"]


def check(name):
    path = Path("runs/isaac") / name / "room.usdc"
    (path.parent / "checked.json").unlink(missing_ok=True)
    s = Usd.Stage.Open(str(path))
    root = s.GetDefaultPrim()
    assert (
        root.GetPath() == "/World"
        and G.GetStageMetersPerUnit(s) == 1
        and G.GetStageUpAxis(s) == "Z"
    )
    _, assets, missing = UsdUtils.ComputeAllDependencies(str(path))
    assert not missing, missing
    assert all(Path(p).is_file() for p in assets)
    descriptors = P.UsdPhysicsLoadStageFromPrimRange(s, [Sdf.Path.absoluteRootPath])
    counts = {str(k): len(rows) for k, (_, rows) in descriptors.items()}
    assert all(row.isValid for _, rows in descriptors.values() for row in rows)
    assert counts["Scene"] == 1 and counts["RigidBody"] > 10
    room = name.removesuffix("-robot")
    release = json.loads(
        (
            Path("src/roboscenario/assets/room_detail") / (room.split("-")[0] + "-pbr-current.json")
        ).read_text()
    )
    assert (
        root.GetCustomDataByKey("sourceModel")
        == release[
            "native_model_sha256" if name.endswith("-robot") else "manual_native_model_sha256"
        ]
    )
    assert s.GetPrimAtPath("/World/Cameras/overview")
    with np.load(Path("runs/isaac-source") / name / "native.npz") as data:
        positions = data["geom_xpos"]
        orientations = data["geom_xmat"].reshape(-1, 3, 3)
        assert sum(n for k, n in counts.items() if k.endswith("Shape")) == np.count_nonzero(
            data["geom_contype"] | data["geom_conaffinity"]
        )
        cameras = dict(zip(data["camera_names"], data["cam_xpos"]))
    cache = G.XformCache()
    joints = 0
    for prim in s.Traverse():
        if prim.HasAPI(P.RigidBodyAPI):
            m = P.MassAPI(prim)
            assert m.GetMassAttr().Get() > 0 and min(m.GetDiagonalInertiaAttr().Get()) > 0, prim
        if prim.IsA(G.Camera):
            c = cache.GetLocalToWorldTransform(prim)
            np.testing.assert_allclose(
                c.ExtractTranslation(), cameras.pop(prim.GetName()), atol=1e-5
            )
        if prim.IsA(G.Mesh):
            mesh = G.Mesh(prim)
            pts = mesh.GetPointsAttr().Get()
            idx = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
            assert (
                len(pts) > 0
                and idx.min() >= 0
                and idx.max() < len(pts)
                and np.isfinite(np.asarray(pts)).all()
            )
            uv = G.PrimvarsAPI(prim).GetPrimvar("st")
            if uv:
                assert len(uv.Get()) == len(idx)
        if prim.GetName().startswith("G") and prim.GetName()[1:].isdigit():
            i = int(prim.GetName()[1:])
            mat = cache.GetLocalToWorldTransform(prim)
            np.testing.assert_allclose(mat.ExtractTranslation(), positions[i], atol=1e-5)
            basis = np.asarray(mat.ExtractRotationMatrix()).T
            np.testing.assert_allclose(
                basis / np.linalg.norm(basis, axis=0), orientations[i], atol=1e-5
            )
        if prim.IsA(P.Joint):
            frames = []
            for k in (0, 1):
                targets = prim.GetRelationship(f"physics:body{k}").GetTargets()
                base = (
                    cache.GetLocalToWorldTransform(s.GetPrimAtPath(targets[0]))
                    if targets
                    else Gf.Matrix4d(1)
                )
                q = prim.GetAttribute(f"physics:localRot{k}").Get()
                p = prim.GetAttribute(f"physics:localPos{k}").Get()
                frames.append(np.array(Gf.Matrix4d(Gf.Matrix3d(Gf.Quatd(q)), Gf.Vec3d(p)) * base))
            np.testing.assert_allclose(*frames, atol=1e-5)
            joints += 1
    assert not cameras
    if name.endswith("-robot"):
        assert counts["D6Joint"] == 1
    result = dict(
        stage=str(path),
        physics=counts,
        joints=joints,
        assets=len(assets),
        openusd=Usd.GetVersion(),
        isaac_runtime_tested=False,
    )
    (path.parent / "checked.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result, flush=True)


if __name__ == "__main__":
    for name in sys.argv[1:] or ROOMS + [r + "-robot" for r in ROOMS]:
        check(name)
