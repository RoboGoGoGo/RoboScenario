"""Absolute-tolerance CAD tessellation with analytic surface normals."""

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepLib import BRepLib_ToolTriangulatedShape
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_Orientation
from OCP.TopLoc import TopLoc_Location


def mesh_file(shape, path, tolerance_mm=0.12, angle_rad=0.1):
    # build123d.Shape.mesh uses relative deflection. Explicit absolute meshing
    # keeps small bevels and their neighboring large faces on the same budget.
    BRepTools.Clean_s(shape.wrapped)
    BRepMesh_IncrementalMesh(shape.wrapped, tolerance_mm, False, angle_rad, True)
    vertices, normals, faces = [], [], []
    for face in shape.faces():
        location = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face.wrapped, location)
        if poly is None:
            raise ValueError("A CAD face has no triangulation")
        BRepLib_ToolTriangulatedShape.ComputeNormals_s(face.wrapped, poly)
        reverse = face.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
        transform = location.Transformation()
        offset = len(vertices)
        for index in range(1, poly.NbNodes() + 1):
            point = poly.Node(index).Transformed(transform)
            normal = poly.Normal(index).Transformed(transform)
            factor = -1 if reverse else 1
            vertices.append([point.X() * 0.001, point.Y() * 0.001, point.Z() * 0.001])
            normals.append([factor * normal.X(), factor * normal.Y(), factor * normal.Z()])
        for triangle in poly.Triangles():
            indices = [triangle.Value(i) + offset - 1 for i in [1, 2, 3]]
            if reverse:
                indices[1], indices[2] = indices[2], indices[1]
            faces.append(indices)
    vertices, normals, faces = np.asarray(vertices), np.asarray(normals), np.asarray(faces)
    cross = np.cross(
        vertices[faces[:, 1]] - vertices[faces[:, 0]], vertices[faces[:, 2]] - vertices[faces[:, 0]]
    )
    faces = faces[np.linalg.norm(cross, axis=1) > 1e-18]
    with path.open("w") as out:
        for v in vertices:
            out.write("v " + " ".join(format(x, ".15g") for x in v) + "\n")
        for n in normals:
            out.write("vn " + " ".join(format(x, ".15g") for x in n) + "\n")
        uv = 1
        for triangle in faces:
            normal = normals[triangle].mean(0)
            axes = ((1, 2), (0, 2), (0, 1))[int(np.argmax(abs(normal)))]
            for v in vertices[triangle]:
                out.write(f"vt {v[axes[0]] / 0.35:.12g} {v[axes[1]] / 0.35:.12g}\n")
            out.write(
                "f " + " ".join(f"{i + 1}/{uv + j}/{i + 1}" for j, i in enumerate(triangle)) + "\n"
            )
            uv += 3
    return len(faces)
