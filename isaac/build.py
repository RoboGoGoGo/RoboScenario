"""Convert one settled snapshot to a portable, Z-up USD Physics stage."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
from pxr import Gf, Sdf, Tf, Usd, UsdLux, Vt
from pxr import UsdGeom as G
from pxr import UsdPhysics as P
from pxr import UsdShade as S

T = Sdf.ValueTypeNames


def vec(a):
    return Gf.Vec3f(*map(float, a))


def orient(matrix):
    return Gf.Quatf(Gf.Matrix3d(*matrix.T.flatten().tolist()).ExtractRotation().GetQuat())


def pose(obj, xyz, rotation):
    x = G.Xformable(obj)
    x.AddTranslateOp().Set(Gf.Vec3d(*map(float, xyz)))
    x.AddOrientOp(G.XformOp.PrecisionDouble).Set(
        Gf.Matrix3d(*rotation.T.flatten().tolist()).ExtractRotation().GetQuat()
    )


def mesh(stage, path, points, faces):
    obj = G.Mesh.Define(stage, path)
    obj.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points.astype("f")))
    obj.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(faces.flatten().astype("i")))
    obj.CreateFaceVertexCountsAttr(Vt.IntArray(len(faces), 3))
    obj.CreateSubdivisionSchemeAttr("none")
    obj.CreateDoubleSidedAttr(True)
    obj.CreateExtentAttr([vec(points.min(0)), vec(points.max(0))])
    return obj


def shape(stage, path, d, i):
    typ = int(d.geom_type[i])
    s = d.geom_size[i].tolist()
    if typ == 7:
        j = d.geom_dataid[i]
        a = d.mesh_vertadr[j]
        b = d.mesh_faceadr[j]
        f = slice(b, b + d.mesh_facenum[j])
        obj = mesh(stage, path, d.mesh_vert[a : a + d.mesh_vertnum[j]], d.mesh_face[f])
        if d.mesh_texcoordadr[j] >= 0 and d.geom_group[i] != 3:
            uv = d.mesh_texcoord[d.mesh_texcoordadr[j] + d.mesh_facetexcoord[f].flatten()].copy()
            uv[:, 1] = 1 - uv[:, 1]
            G.PrimvarsAPI(obj).CreatePrimvar("st", T.TexCoord2fArray, "faceVarying").Set(
                Vt.Vec2fArray.FromNumpy(uv)
            )
        if d.mesh_normaladr[j] >= 0 and d.geom_group[i] != 3:
            normals = d.mesh_normal[d.mesh_normaladr[j] + d.mesh_facenormal[f].flatten()]
            obj.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(normals))
            obj.SetNormalsInterpolation("faceVarying")
    elif typ == 6:
        obj = G.Cube.Define(stage, path)
        obj.CreateSizeAttr(2.0)
    elif typ in (3, 5):
        obj = (G.Capsule if typ == 3 else G.Cylinder).Define(stage, path)
        obj.CreateRadiusAttr(s[0])
        obj.CreateHeightAttr(2 * s[1])
        obj.CreateAxisAttr("Z")
    elif typ in (2, 4):
        obj = G.Sphere.Define(stage, path)
        obj.CreateRadiusAttr(s[0] if typ == 2 else 1.0)
    else:
        raise ValueError((typ, path))
    return obj


def material(stage, out, d, rgba, tex, cache):
    key = (tuple(rgba), tex)
    if key in cache:
        return cache[key]
    path = "/World/Looks/M" + str(len(cache))
    mat = S.Material.Define(stage, path)
    bsdf = S.Shader.Define(stage, path + "/Surface")
    bsdf.CreateIdAttr("UsdPreviewSurface")
    mat.CreateSurfaceOutput().ConnectToSource(bsdf.ConnectableAPI(), "surface")
    color = bsdf.CreateInput("diffuseColor", T.Color3f)
    color.Set(vec(rgba[:3]))
    bsdf.CreateInput("roughness", T.Float).Set(0.62)
    bsdf.CreateInput("opacity", T.Float).Set(float(rgba[3]))
    if tex >= 0 and d.tex_type[tex] == 0:
        file = out / "textures" / f"t{tex}.png"
        if not file.exists():
            h, w, c = map(int, (d.tex_height[tex], d.tex_width[tex], d.tex_nchannel[tex]))
            a = d.tex_adr[tex]
            img = Image.fromarray(d.tex_data[a : a + h * w * c].reshape(h, w, c).squeeze())
            img.save(file, compress_level=1)
        reader = S.Shader.Define(stage, path + "/UV")
        reader.CreateIdAttr("UsdPrimvarReader_float2")
        reader.CreateInput("varname", T.String).Set("st")
        texture = S.Shader.Define(stage, path + "/Texture")
        texture.CreateIdAttr("UsdUVTexture")
        texture.CreateInput("file", T.Asset).Set(Sdf.AssetPath("./textures/" + file.name))
        texture.CreateInput("st", T.Float2).ConnectToSource(reader.CreateOutput("result", T.Float2))
        texture.CreateInput("sourceColorSpace", T.Token).Set("sRGB")
        texture.CreateInput("scale", T.Float4).Set(Gf.Vec4f(*rgba.tolist()))
        color.ConnectToSource(texture.CreateOutput("rgb", T.Float3))
    cache[key] = mat
    return mat


def build(name):
    out = Path("runs/isaac") / name
    (out / "textures").mkdir(parents=True, exist_ok=True)
    (out / "checked.json").unlink(missing_ok=True)
    with np.load(Path("runs/isaac-source") / name / "native.npz") as raw:
        d = SimpleNamespace(**raw)
    stage = Usd.Stage.CreateInMemory()
    G.SetStageUpAxis(stage, G.Tokens.z)
    G.SetStageMetersPerUnit(stage, 1)
    P.SetStageKilogramsPerUnit(stage, 1)
    root = G.Xform.Define(stage, "/World").GetPrim()
    root.SetCustomDataByKey("sourceModel", str(d.source))
    stage.SetDefaultPrim(root)
    scene = P.Scene.Define(stage, "/World/Physics")
    scene.CreateGravityDirectionAttr((0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    for scope in ["Bodies", "Joints", "Looks", "Cameras"]:
        G.Scope.Define(stage, "/World/" + scope)
    light = UsdLux.DomeLight.Define(stage, "/World/Sky")
    light.CreateIntensityAttr(450.0)
    lamp = UsdLux.SphereLight.Define(stage, "/World/RoomLight")
    lamp.CreateIntensityAttr(1600.0)
    lamp.CreateRadiusAttr(0.25)
    lamp.AddTranslateOp().Set((0, 0, 2.45))
    # Flatten welded children onto their nearest rigid ancestor.
    paths = {0: "/World/Bodies/Fixed"}
    G.Xform.Define(stage, paths[0])
    owner = {0: 0}
    rot = d.xmat.reshape(-1, 3, 3)
    flex_bodies = set(d.flex_vertbodyid)
    for b in range(1, len(d.body_names)):
        parent = owner[d.body_parentid[b]]
        owner[b] = parent
        if (
            not d.body_jntnum[b]
            or d.body_names[b].startswith("phone_cord_")
            or b in flex_bodies
            and d.body_jntnum[b] > 1
        ):
            continue
        mobile = d.body_names[b] == "mobilebase0_base"
        if d.body_jntnum[b] != 1 and not mobile:
            raise ValueError(f"Unknown compound body {d.body_names[b]}")
        owner[b] = b
        label = str(d.body_names[b])
        path = paths[b] = f"/World/Bodies/B{b}_" + Tf.MakeValidIdentifier(label)
        body = G.Xform.Define(stage, path)
        body.GetPrim().SetDisplayName(label)
        pose(body, d.xpos[b], rot[b])
        P.RigidBodyAPI.Apply(body.GetPrim())
        if mobile:
            joint = P.Joint.Define(stage, "/World/Joints/MobileBase")
            joint.CreateBody1Rel().SetTargets([path])
            joint.CreateLocalPos0Attr(vec(d.xpos[b]))
            joint.CreateLocalRot0Attr(orient(rot[b]))
            joint.CreateLocalPos1Attr((0, 0, 0))
            joint.CreateLocalRot1Attr(Gf.Quatf(1))
            for axis in ("transZ", "rotX", "rotY"):
                limit = P.LimitAPI.Apply(joint.GetPrim(), axis)
                limit.CreateLowAttr(1.0)
                limit.CreateHighAttr(-1.0)
            for axis in ("transX", "transY", "rotZ"):
                drive = P.DriveAPI.Apply(joint.GetPrim(), axis)
                drive.CreateTypeAttr("acceleration")
                drive.CreateTargetPositionAttr(0.0)
                drive.CreateStiffnessAttr(4.0 if axis == "rotZ" else 150.0)
                drive.CreateDampingAttr(0.6 if axis == "rotZ" else 25.0)
            continue
        j = d.body_jntadr[b]
        typ = d.jnt_type[j]
        if typ == 0:
            continue
        if typ not in (2, 3):
            raise ValueError(label)
        hinge = typ == 3
        joint = (P.RevoluteJoint if hinge else P.PrismaticJoint).Define(
            stage, "/World/Joints/J" + str(j) + "_" + Tf.MakeValidIdentifier(str(d.joint_names[j]))
        )
        joint.GetPrim().SetDisplayName(str(d.joint_names[j]) or label)
        joint.CreateAxisAttr("X")
        if parent:
            joint.CreateBody0Rel().SetTargets([paths[parent]])
        joint.CreateBody1Rel().SetTargets([path])
        axis = Gf.Rotation(Gf.Vec3d(1, 0, 0), Gf.Vec3d(*d.xaxis[j].tolist())).GetQuat()
        for k, idx in enumerate((parent, b)):
            local = rot[idx].T
            q = orient(local) * Gf.Quatf(axis)
            getattr(joint, f"CreateLocalRot{k}Attr")().Set(Gf.Quatf(q))
            getattr(joint, f"CreateLocalPos{k}Attr")().Set(
                vec(local @ (d.xanchor[j] - d.xpos[idx]))
            )
        if d.jnt_limited[j]:
            lo, hi = d.jnt_range[j] - d.qpos[d.jnt_qposadr[j]]
            if hinge:
                lo, hi = np.degrees([lo, hi])
            joint.CreateLowerLimitAttr(float(lo))
            joint.CreateUpperLimitAttr(float(hi))
            drive = P.DriveAPI.Apply(joint.GetPrim(), "angular" if hinge else "linear")
            drive.CreateTypeAttr("acceleration")
            drive.CreateStiffnessAttr(6.0 if hinge else 350.0)
            drive.CreateDampingAttr(0.8 if hinge else 38.0)
            drive.CreateTargetPositionAttr(0.0)
    # Welded children contribute to the parent's total mass and inertia.
    for b, path in paths.items():
        if b == 0:
            continue
        members = [k for k, v in owner.items() if v == b and d.body_mass[k] > 0]
        masses = d.body_mass[members]
        coms = np.array([d.xpos[k] + rot[k] @ d.body_ipos[k] for k in members])
        center = np.average(coms, axis=0, weights=masses)
        tensor = np.zeros((3, 3))
        for k, mass, delta in zip(members, masses, coms - center):
            axes = rot[k] @ np.asarray(Gf.Matrix3d(Gf.Quatd(*d.body_iquat[k].tolist()))).T
            tensor += axes @ np.diag(d.body_inertia[k]) @ axes.T + mass * (
                (delta @ delta) * np.eye(3) - np.outer(delta, delta)
            )
        values, axes = np.linalg.eigh(rot[b].T @ tensor @ rot[b])
        if np.linalg.det(axes) < 0:
            axes[:, 0] *= -1
        api = P.MassAPI.Apply(stage.GetPrimAtPath(path))
        api.CreateMassAttr(float(masses.sum()))
        api.CreateCenterOfMassAttr(vec(rot[b].T @ (center - d.xpos[b])))
        api.CreateDiagonalInertiaAttr(vec(values))
        api.CreatePrincipalAxesAttr(orient(axes))
    cache = {}
    for i, b in enumerate(d.geom_bodyid):
        col = bool(d.geom_contype[i] or d.geom_conaffinity[i])
        mi = d.geom_matid[i]
        rgba = d.mat_rgba[mi] if mi >= 0 else d.geom_rgba[i]
        visible = d.geom_group[i] != 3 and rgba[3] > 0
        if not visible and not col:
            continue
        n = owner[b]
        local = rot[n].T
        obj = shape(stage, paths[n] + "/G" + str(i), d, i)
        pose(obj, local @ (d.geom_xpos[i] - d.xpos[n]), local @ d.geom_xmat[i].reshape(3, 3))
        if d.geom_type[i] in (4, 6):
            obj.AddScaleOp().Set(vec(d.geom_size[i]))
        prim = obj.GetPrim()
        if col:
            P.CollisionAPI.Apply(prim)
            if d.geom_type[i] == 7:
                P.MeshCollisionAPI.Apply(prim).CreateApproximationAttr("convexHull")
        if not visible:
            obj.CreateVisibilityAttr("invisible")
        else:
            tex = (
                d.mat_texid[mi, 1]
                if mi >= 0 and d.geom_type[i] == 7 and d.mesh_texcoordadr[d.geom_dataid[i]] >= 0
                else -1
            )
            S.MaterialBindingAPI.Apply(prim).Bind(material(stage, out, d, rgba, tex, cache))
            obj.CreateDisplayColorAttr([vec(rgba[:3])])
    for i, label in enumerate(d.flex_names):
        a = d.flex_vertadr[i]
        points = d.flexvert_xpos[a : a + d.flex_vertnum[i]]
        b = d.flex_elemdataadr[i]
        count = int(d.flex_dim[i]) + 1
        faces = d.flex_elem[b : b + count * d.flex_elemnum[i]].reshape(-1, count)
        path = "/World/" + Tf.MakeValidIdentifier(str(label))
        if count == 3:
            obj = mesh(stage, path, points, faces)
        else:
            obj = G.BasisCurves.Define(stage, path)
            obj.CreateTypeAttr("linear")
            obj.CreateCurveVertexCountsAttr([2] * len(faces))
            obj.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points[faces.flatten()].astype("f")))
            obj.CreateWidthsAttr([float(2 * d.flex_radius[i])])
            obj.SetWidthsInterpolation("constant")
        obj.GetPrim().SetCustomDataByKey("visualOnly", True)
        mi = d.flex_matid[i]
        rgba = d.mat_rgba[mi] if mi >= 0 else d.flex_rgba[i]
        S.MaterialBindingAPI.Apply(obj.GetPrim()).Bind(material(stage, out, d, rgba, -1, cache))
    for i, label in enumerate(d.camera_names):
        b = owner[d.cam_bodyid[i]] if hasattr(d, "cam_bodyid") else 0
        path = (
            (paths[b] if b else "/World/Cameras")
            + "/"
            + Tf.MakeValidIdentifier(str(label) or f"Camera{i}")
        )
        camera = G.Camera.Define(stage, path)
        pose(camera, rot[b].T @ (d.cam_xpos[i] - d.xpos[b]), rot[b].T @ d.cam_xmat[i].reshape(3, 3))
        camera.CreateClippingRangeAttr((0.01, 100))
        camera.CreateHorizontalApertureAttr(32.0)
        camera.CreateVerticalApertureAttr(20.0)
        camera.CreateFocalLengthAttr(float(10 / np.tan(np.radians(d.cam_fovy[i] / 2))))
    if not stage.GetRootLayer().Export(str(out / "room.usdc")):
        raise RuntimeError("Stage write failed")
    print(name, len(paths) - 1, "rigid bodies", len(cache), "materials", flush=True)


if __name__ == "__main__":
    build(sys.argv[1])
