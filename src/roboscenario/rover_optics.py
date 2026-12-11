"""Authored wrist optics with native ray clearance and unchanged physical fields."""

import hashlib
from xml.etree import ElementTree as ET

import numpy as np

PHYSICAL_FIELDS = (
    "body_mass", "body_inertia", "body_pos", "body_quat", "body_ipos", "body_iquat",
    "geom_type", "geom_pos", "geom_quat", "geom_size", "geom_friction", "geom_contype",
    "geom_conaffinity", "geom_solref", "geom_solimp", "geom_bodyid", "geom_rgba", "geom_matid",
    "mesh_vert", "mesh_normal", "mesh_face", "mesh_facetexcoord", "tex_data",
    "flex_vert", "flex_elem", "flex_edge", "flex_radius", "dof_armature", "dof_damping",
    "dof_frictionloss", "jnt_range", "jnt_type", "jnt_axis", "jnt_pos", "eq_type",
    "eq_solref", "eq_solimp", "eq_data", "eq_active0", "actuator_trnid",
    "actuator_ctrlrange", "actuator_forcerange", "actuator_gainprm", "actuator_biasprm",
    "actuator_dynprm", "actuator_forcelimited", "actuator_ctrllimited",
)


def corrected_wrist_xml(xml, *, extent):
    if not np.isfinite(extent) or extent <= 0:
        raise ValueError("Use the native scene extent for clipping distances")
    root = ET.fromstring(xml)
    camera = root.find(".//body[@name='robot0_right_hand']/camera[@name='robot0_eye_in_hand']")
    if camera is None:
        raise ValueError("Qualify optics against the actual named hand camera")
    previous = dict(camera.attrib)
    # Set the lens beside the wrist and aim beyond the fingertips, leaving
    # room for the object being approached above the gripper in the image.
    position, target = np.array([0.08, 0, -0.04]), np.array([0.03, 0, 0.25])
    z = position-target
    z /= np.linalg.norm(z)
    x = np.cross([1, 0, 0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    camera.attrib.pop("quat", None)
    camera.set("pos", " ".join(format(v, ".17g") for v in position))
    camera.set("xyaxes", " ".join(format(v, ".17g") for v in np.r_[x,y]))
    visual = root.find("visual")
    if visual is None:
        raise ValueError("Retain the qualified room's existing visual profile")
    mapping = visual.find("map")
    map_created = mapping is None
    if mapping is None:
        mapping = ET.SubElement(visual, "map")
    previous_map = dict(mapping.attrib)
    mapping.set("znear", format(0.005/extent, ".17g"))
    mapping.set("zfar", format(30/extent, ".17g"))
    result = ET.tostring(root, encoding="unicode")
    # Structural proof: only camera attributes and visual clipping may differ.
    camera.attrib = previous
    if map_created:
        visual.remove(mapping)
    else:
        mapping.attrib = previous_map
    assert ET.tostring(root) == ET.tostring(ET.fromstring(xml))
    return result


def recompile_optics(model, data, xml):
    """Compile another model, retaining complete native state; never patch a model."""
    import mujoco

    changed = corrected_wrist_xml(xml, extent=float(model.stat.extent))
    new_model = mujoco.MjModel.from_xml_string(changed)
    for field in PHYSICAL_FIELDS:
        np.testing.assert_array_equal(getattr(model,field), getattr(new_model,field), err_msg=field)
    assert model.names == new_model.names
    signature = mujoco.mjtState.mjSTATE_INTEGRATION
    assert mujoco.mj_stateSize(model,signature) == mujoco.mj_stateSize(new_model,signature)
    before = np.empty(mujoco.mj_stateSize(model,signature))
    mujoco.mj_getState(model,data,before,signature)
    new_data = mujoco.MjData(new_model)
    mujoco.mj_setState(new_model,new_data,before,signature)
    mujoco.mj_forward(new_model,new_data)
    after = np.empty_like(before)
    mujoco.mj_getState(new_model,new_data,after,signature)
    np.testing.assert_array_equal(after,before)
    assert abs(new_model.vis.map.znear*new_model.stat.extent-.005)<1e-8
    assert abs(new_model.vis.map.zfar*new_model.stat.extent-30)<1e-5
    return new_model,new_data,changed


def wrist_clearance(model, data, *, grid=5):
    """Trace actual full visual surfaces, excluding only hidden collision debug geoms."""
    import mujoco

    camera = model.camera("robot0_eye_in_hand").id
    eye, rotation = data.cam_xpos[camera], data.cam_xmat[camera].reshape(3,3)
    tangent = np.tan(np.deg2rad(model.cam_fovy[camera])/2)
    group = np.array([1,1,1,0,1,1],dtype=np.uint8)
    rows = []
    for u in np.linspace(-.2,.2,grid):
        for v in np.linspace(-.2,.2,grid):
            direction = rotation @ np.array([u*tangent*1.5,v*tangent,-1])
            direction /= np.linalg.norm(direction)
            identity = np.array([-1],dtype=np.int32)
            distance = mujoco.mj_ray(model,data,eye,direction,group,1,-1,identity)
            name = model.geom(int(identity[0])).name if identity[0]>=0 else None
            blocker = bool(name and (name.startswith("gripper0_right_hand") or name.startswith("robot0_wrist")))
            rows.append(dict(uv=[float(u),float(v)],distance_m=float(distance),geometry=name,near_robot_occlusion=bool(0<=distance<.05 or blocker)))
    hand = model.body("robot0_right_hand").id
    hand_rotation = data.xmat[hand].reshape(3,3)
    workspace = []
    for depth in (.18, .23, .28):
        for horizontal in (-.02, 0, .02):
            for vertical in (-.02, 0, .02):
                offset = np.array([horizontal,vertical,depth])
                point = data.xpos[hand] + hand_rotation @ offset
                delta = point-eye
                distance = float(np.linalg.norm(delta))
                local = rotation.T @ delta
                ndc = np.array([local[0]/(-local[2]*tangent*1.5),local[1]/(-local[2]*tangent)])
                identity = np.array([-1],dtype=np.int32)
                hit = mujoco.mj_ray(model,data,eye,delta/distance,group,1,-1,identity)
                workspace.append(dict(
                    hand_local_m=offset.tolist(), ndc=ndc.tolist(), distance_m=distance,
                    first_hit_m=float(hit),
                    geometry=model.geom(int(identity[0])).name if identity[0]>=0 else None,
                    visible=bool(local[2]<0 and np.max(np.abs(ndc))<.85 and (hit<0 or hit>distance)),
                ))
    return dict(
        clear=not any(r["near_robot_occlusion"] for r in rows), rows=rows,
        finger_workspace_visible=all(r["visible"] for r in workspace),
        finger_workspace_rays=workspace,
        native_near_clip_m=float(model.vis.map.znear*model.stat.extent),
        native_far_clip_m=float(model.vis.map.zfar*model.stat.extent),
        source_visual_meshes_used=True, hidden_debug_colliders_excluded=True,
    )


def model_identity(xml):
    return hashlib.sha256(xml.encode()).hexdigest()


def install_view_optics(view):
    """Initialize corrected optics before opening a renderer or accepting commands."""
    import mujoco

    if view.renderer is not None:
        raise ValueError("Install optical calibration before the first rendered frame")
    model,data,xml = recompile_optics(view.model,view.data,view.rover.xml)
    view.optical_parent_identity = view.identity
    view.model,view.data = model,data
    view.rover.model,view.rover.data,view.rover.xml = model,data,xml
    view.rover.drive_scratch = mujoco.MjData(model)
    view.render_data = mujoco.MjData(model)
    view.identity = model_identity(xml)
    view.current = False
    return wrist_clearance(model,data)
