"""Private two-panel shell assembly with shared native seam bodies."""

import copy
from xml.etree import ElementTree as ET

import numpy as np

from .sewn_garment import numbers, read_garment


def split_panel_shells(xml):
    """Retain all cutting-pattern triangles and masses; separate panel bending.

    Sharing the existing seam bodies joins the panels without world pins or
    pose corrections. Each panel retains native edge constraints. This changes
    constitutive/contact topology and requires fresh physical qualification.
    """
    mesh,receipt = read_garment()
    root = ET.fromstring(xml)
    deformable = root.find("deformable")
    original = deformable.find("flex[@name='cotton_tee']")
    faces = np.fromstring(original.get("element"),sep=" ",dtype=int).reshape(-1,3)
    tex_faces = np.fromstring(original.get("elemtexcoord"),sep=" ",dtype=int).reshape(-1,3)
    uv = np.fromstring(original.get("texcoord"),sep=" ").reshape(-1,2)
    bodies = np.asarray(original.get("body").split())
    np.testing.assert_array_equal(faces,mesh["triangles"])
    np.testing.assert_array_equal(tex_faces,faces)
    np.testing.assert_array_equal(uv,mesh["texcoord"])
    assert len(bodies)==len(mesh["vertices_m"]) and original.get("vertex") is None
    count = len(mesh["front_panel_triangles"])
    np.testing.assert_array_equal(faces[:count],mesh["front_panel_triangles"])
    equality = root.find("equality")
    edge_constraint = equality.find("flex[@flex='cotton_tee']")
    assert edge_constraint is not None
    deformable.remove(original)
    equality.remove(edge_constraint)
    panels = []
    for side,selected in (("front",faces[:count]),("back",faces[count:])):
        vertices = np.unique(selected)
        inverse = np.full(len(bodies),-1,dtype=int)
        inverse[vertices] = np.arange(len(vertices))
        name = "cotton_tee_"+side
        flex = copy.deepcopy(original)
        local_faces = inverse[selected]
        flex.set("name",name)
        flex.set("body"," ".join(bodies[vertices]))
        flex.set("element"," ".join(map(str,local_faces.ravel())))
        flex.set("elemtexcoord"," ".join(map(str,local_faces.ravel())))
        flex.set("texcoord",numbers(uv[vertices]))
        deformable.append(flex)
        constraint = copy.deepcopy(edge_constraint)
        constraint.set("flex",name)
        equality.append(constraint)
        np.testing.assert_array_equal(vertices[local_faces],selected)
        panels.append(dict(name=name,source_vertex_ids=vertices.tolist(),triangles=len(selected)))
    shared = np.intersect1d(panels[0]["source_vertex_ids"],panels[1]["source_vertex_ids"])
    np.testing.assert_array_equal(shared,np.sort(mesh["seam_vertices"]))
    assert len(shared)==90 and sum(row["triangles"] for row in panels)==receipt["triangles"]
    return ET.tostring(root,encoding="unicode"),dict(panels=panels,shared_seam_bodies=len(shared),
        unique_physical_vertices=len(bodies),source_triangles=receipt["triangles"],
        cutting_pattern_positions_triangles_and_uv_preserved=True,source_mass_kg=receipt["mass_kg"],
        intrapanel_bending_preserved=True,cross_panel_bending_removed=True,
        seam_edge_constraints_duplicated_per_panel=True,world_pins_added=False,
        physical_material_calibrated=False,current_room_promoted=False)
