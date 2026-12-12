"""Load reconstructed collision surfaces and preserve native articulated assets.

The static reconstructed pack is portable. The hybrid candidate reuses prepared
native source resources and remains separate from current qualified rooms.
"""

import copy
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .room_observations import integration_state
from .room_rgbd_capture import local_file, sha256


def verify_surface(folder):
    folder = Path(folder).resolve()
    metadata = json.loads((folder / "surface.json").read_text())
    if metadata.get("schema") != "roboscenario-reconstructed-static-layer-v1":
        raise ValueError("Unsupported reconstructed surface pack")
    for name, expected in metadata["files_sha256"].items():
        if sha256(local_file(folder, name)) != expected:
            raise ValueError("Reconstructed surface resource changed: " + name)
    return metadata


def hybrid_xml(source_xml, disabled_geometry, surface_folder):
    surface_folder = Path(surface_folder).resolve()
    verify_surface(surface_folder)
    root = ET.fromstring(source_xml)
    seen = set()
    for geom in root.iter("geom"):
        name = geom.get("name")
        if name in disabled_geometry:
            geom.set("contype", "0")
            geom.set("conaffinity", "0")
            geom.set("group", "3")
            geom.set("rgba", "1 1 1 0")
            seen.add(name)
    if seen != set(disabled_geometry):
        raise ValueError("Native fixed geometry names differ from the reconstruction composition")
    contacts = root.find("contact")
    if contacts is not None:
        for pair in list(contacts):
            if pair.tag == "pair" and ({pair.get("geom1"), pair.get("geom2")} & seen):
                contacts.remove(pair)
    layer = ET.parse(surface_folder / "model.xml").getroot()
    destination = root.find("asset")
    if destination is None:
        destination = ET.SubElement(root, "asset")
    existing = {node.get("name") for node in destination if node.get("name")}
    for item in layer.find("asset"):
        if item.get("name") in existing:
            raise ValueError("Reconstruction asset names collide with source assets")
        item = copy.deepcopy(item)
        if item.get("file"):
            item.set("file", str(local_file(surface_folder, item.get("file"))))
        destination.append(item)
    root.find("worldbody").extend(copy.deepcopy(list(layer.find("worldbody"))))
    return ET.tostring(root, encoding="unicode")


def name_source_geometry(source_xml, original):
    """Add deterministic export names while proving compiled physics unchanged."""
    import mujoco

    root = ET.fromstring(source_xml)
    existing = {geom.get("name") for geom in root.iter("geom") if geom.get("name")}
    count = 0
    for geom in root.find("worldbody").iter("geom"):
        if not geom.get("name"):
            name = f"reconstruction_source_unnamed_{count}"
            while name in existing:
                count += 1
                name = f"reconstruction_source_unnamed_{count}"
            geom.set("name", name)
            existing.add(name)
            count += 1
    xml = ET.tostring(root, encoding="unicode")
    named = mujoco.MjModel.from_xml_string(xml)
    assert (original.nq, original.nv, original.nu, original.nbody, original.ngeom) == (
        named.nq,
        named.nv,
        named.nu,
        named.nbody,
        named.ngeom,
    )
    for field in (
        "geom_type",
        "geom_bodyid",
        "geom_dataid",
        "geom_pos",
        "geom_quat",
        "geom_size",
        "geom_contype",
        "geom_conaffinity",
        "geom_friction",
        "geom_solref",
        "geom_solimp",
        "body_mass",
        "body_inertia",
        "body_ipos",
        "body_iquat",
    ):
        np.testing.assert_array_equal(
            getattr(original, field), getattr(named, field), err_msg=field
        )
    return xml, named, count


def native_contact_probe(surface_folder, output):
    import mujoco

    surface_folder, output = Path(surface_folder).resolve(), Path(output)
    metadata = verify_surface(surface_folder)
    with np.load(surface_folder / "surface.npz", allow_pickle=False) as arrays:
        vertices, faces = arrays["vertices"], arrays["faces"]
    triangle = vertices[faces]
    normals = np.cross(triangle[:, 1] - triangle[:, 0], triangle[:, 2] - triangle[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    centers = triangle.mean(axis=1)
    candidates = np.flatnonzero(
        (normals[:, 2] > 0.9 * np.maximum(lengths, 1e-15))
        & (centers[:, 2] < vertices[:, 2].min() + 0.2)
    )
    if not len(candidates):
        raise ValueError("No reconstructed horizontal low surface supports a contact probe")
    with np.load(surface_folder / "collision.npz", allow_pickle=False) as arrays:
        box_centers, half = arrays["centers_m"], arrays["half_sizes_m"]
    midpoint = (vertices.min(0) + vertices.max(0)) / 2
    ordering = candidates[
        np.argsort(np.linalg.norm(centers[candidates, :2] - midpoint[:2], axis=1))
    ]
    selected = None
    for index in ordering[:: max(1, len(ordering) // 2000)]:
        start = centers[index] + [0, 0, 0.3]
        clearance = np.linalg.norm(np.maximum(np.abs(box_centers - start) - half, 0), axis=1)
        if len(clearance) and clearance.min() > 0.05:
            selected = int(index)
            break
    if selected is None:
        raise ValueError("No clear unassisted native probe start was found")
    target = centers[selected]
    root = ET.parse(surface_folder / "model.xml").getroot()
    # File paths remain inside the verified static pack.
    for element in root.findall("./asset/*[@file]"):
        element.set("file", str(local_file(surface_folder, element.get("file"))))
    body = ET.SubElement(
        root.find("worldbody"),
        "body",
        name="reconstruction_probe",
        pos=" ".join(map(str, target + [0, 0, 0.3])),
    )
    ET.SubElement(body, "freejoint", name="probe_joint")
    ET.SubElement(
        body,
        "geom",
        name="probe_geom",
        type="sphere",
        size=".025",
        mass=".1",
        friction=".8 .005 .0001",
    )
    xml = ET.tostring(root, encoding="unicode")
    (output / "probe.xml").write_text(xml)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    radius = 0.025
    probe = model.geom("probe_geom").id
    contacts = 0
    for _ in range(600):
        mujoco.mj_step(model, data)
        for contact in data.contact:
            if probe in contact.geom and any(
                (model.geom(int(g)).name or "").startswith("reconstruction_contact_")
                for g in contact.geom
                if g >= 0
            ):
                contacts += 1
    position = data.xpos[model.body("reconstruction_probe").id].copy()
    speed = float(np.linalg.norm(data.qvel[:3]))
    vertical_speed = float(abs(data.qvel[2]))
    gap = float(abs(position[2] - radius - target[2]))
    passed = bool(
        contacts > 0
        and vertical_speed < 0.02
        and gap <= 2 * metadata["voxel_size_m"]
        and np.isfinite(data.qpos).all()
        and not data.warning.number.any()
    )
    return dict(
        passed=passed,
        native_backend="mujoco-" + mujoco.__version__,
        target_surface_m=target.tolist(),
        final_probe_position_m=position.tolist(),
        native_contact_samples=contacts,
        final_speed_m_s=speed,
        final_vertical_speed_m_s=vertical_speed,
        at_rest=bool(speed < 0.02),
        scope="unassisted vertical support; a free sphere is allowed to roll",
        surface_height_error_m=gap,
        surface_tolerance_m=2 * metadata["voxel_size_m"],
        sphere_radius_m=radius,
        external_forces_applied=False,
        steps=600,
    )


def qualify_native_reconstruction(room, surface_folder, output):
    import mujoco

    from .room_sensor_session import open_room

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    try:
        surface = verify_surface(surface_folder)
        probe = native_contact_probe(surface_folder, output)
        with open_room(room) as view:
            model, data = view.model, view.data
            before = integration_state(model, data)
            moving = np.zeros(model.nbody, dtype=bool)
            for body in range(1, model.nbody):
                moving[body] = model.body_jntnum[body] > 0 or moving[int(model.body_parentid[body])]
            fixed = np.flatnonzero(~moving[model.geom_bodyid])
            names = [model.geom(int(g)).name for g in fixed]
            if room == "living-room":
                # robosuite's compiled XML save rounds values and drops the
                # original inertia group policy. Reuse the actual source and
                # its installed processors instead of changing robot physics.
                original_xml = view.env.model.get_xml()
                for processor in view.env._xml_processors:
                    original_xml = processor(original_xml)
            else:
                original_xml = view.rover.xml
            anonymous_count = 0
            if not all(names):
                original_xml, named, anonymous_count = name_source_geometry(original_xml, model)
                names = [named.geom(int(g)).name for g in fixed]
                if not all(names):
                    raise ValueError(
                        "Generated anonymous native geometry needs an explicit source name"
                    )
            xml = hybrid_xml(original_xml, names, surface_folder)
            (output / "hybrid.xml").write_text(xml)
            candidate = mujoco.MjModel.from_xml_string(xml)
            fields = (
                "body_mass",
                "body_inertia",
                "body_ipos",
                "body_iquat",
                "jnt_type",
                "jnt_axis",
                "jnt_range",
                "jnt_pos",
                "dof_damping",
                "dof_armature",
                "actuator_trnid",
                "actuator_gainprm",
                "actuator_biasprm",
                "actuator_ctrlrange",
                "actuator_forcerange",
            )
            for field in fields:
                original, rebuilt = getattr(model, field), getattr(candidate, field)
                if field.startswith("body_"):
                    original, rebuilt = original[moving], rebuilt[moving]
                np.testing.assert_array_equal(original, rebuilt, err_msg=field)
            assert (model.nq, model.nv, model.nu, model.nbody) == (
                candidate.nq,
                candidate.nv,
                candidate.nu,
                candidate.nbody,
            )
            scratch = mujoco.MjData(candidate)
            signature = mujoco.mjtState.mjSTATE_INTEGRATION
            assert len(before) == mujoco.mj_stateSize(candidate, signature)
            mujoco.mj_setState(candidate, scratch, before, signature)
            mujoco.mj_forward(candidate, scratch)
            for _ in range(20):
                mujoco.mj_step(candidate, scratch)
            finite = bool(
                np.isfinite(scratch.qpos).all()
                and np.isfinite(scratch.qvel).all()
                and not scratch.warning.number.any()
            )
            np.testing.assert_array_equal(before, integration_state(model, data))
            penetration = max([max(0.0, -float(c.dist)) for c in scratch.contact] or [0.0])
            np.savez_compressed(
                output / "hybrid-state.npz", integration_state=integration_state(candidate, scratch)
            )
            resources = {}
            for element in ET.fromstring(xml).findall("./asset/*[@file]"):
                path = Path(element.get("file")).resolve()
                if not path.is_file():
                    raise ValueError("Resolve every hybrid asset path before opening a room")
                resources[str(path)] = sha256(path)
            result = dict(
                schema="roboscenario-reconstruction-native-qualification-v1",
                room=room,
                passed=bool(probe["passed"] and finite),
                original_native_model_sha256=view.identity,
                scene_sha256=view.scene.lock()["scene_sha256"],
                reconstructed_surface_sha256=sha256(Path(surface_folder) / "surface.json"),
                disabled_original_static_geometries=len(names),
                anonymous_source_geometry_export_names_added=anonymous_count,
                source_geometry_naming_native_physics_unchanged=True,
                collision_boxes=surface["collision_boxes"],
                native_contact_probe=probe,
                dynamic_mass_joint_actuator_fields_preserved=list(fields),
                inertia_scope="bodies with moving ancestors; fixed-world furniture is replaced",
                dynamic_body_count=int(moving.sum()),
                surface_directory=str(Path(surface_folder).resolve()),
                source_resources_sha256=resources,
                candidate_files_sha256={
                    name: sha256(output / name) for name in ("hybrid.xml", "hybrid-state.npz")
                },
                native_state_actuator_dimensions_preserved=True,
                candidate_native_steps=20,
                candidate_finite=finite,
                maximum_candidate_contact_penetration_m=penetration,
                original_native_state_unchanged=True,
                hybrid_portable=False,
                static_pack_portable=True,
                current_rooms_promoted=False,
                full_task_policy_qualified=False,
                real_world_transfer_qualified=False,
            )
        (output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        return result
    except BaseException as error:
        (output / "failure.json").write_text(
            json.dumps(dict(passed=False, error=repr(error)), indent=2) + "\n"
        )
        raise
