from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario.material_robot_assets import panda_source
from roboscenario.robotiq140_mechanism import (
    detailed_robotiq140_knuckle_contacts,
    reference_robotiq140_mechanism,
    reference_robotiq140_pad_path,
)


def test_native_reference_linkage_keeps_pads_parallel_and_preserves_physical_assets():
    mujoco = pytest.importorskip("mujoco")
    if not (
        Path(__file__).resolve().parents[1] / "runs/material-robots/panda-robotiq140/manifest.json"
    ).exists():
        pytest.skip("requires the separately prepared full native gripper")
    original = panda_source(gripper="Robotiq140Gripper")
    source = ET.tostring(original)
    root = reference_robotiq140_mechanism(ET.fromstring(source))
    original_model = mujoco.MjModel.from_xml_string(source.decode())
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    for name in (
        "body_mass",
        "body_inertia",
        "body_ipos",
        "body_iquat",
        "geom_contype",
        "geom_conaffinity",
        "geom_friction",
        "actuator_ctrlrange",
        "mesh_vert",
        "mesh_face",
    ):
        np.testing.assert_array_equal(getattr(original_model, name), getattr(model, name))
    assert model.nexclude == original_model.nexclude + 2
    data = mujoco.MjData(model)
    joints = [
        model.joint(n).qposadr[0]
        for n in (
            "gripper0_finger_joint",
            "gripper0_left_inner_finger_joint",
            "gripper0_left_inner_knuckle_joint",
            "gripper0_right_outer_knuckle_joint",
            "gripper0_right_inner_finger_joint",
            "gripper0_right_inner_knuckle_joint",
        )
    ]
    pads = [model.geom(f"gripper0_{side}_fingerpad_collision").id for side in ("left", "right")]
    orientations = None
    gaps = []
    for angle in np.linspace(0, 0.65, 8):
        data.qpos[joints] = [angle, angle, -angle, -angle, angle, -angle]
        mujoco.mj_forward(model, data)
        gaps.append(np.linalg.norm(data.geom_xpos[pads[1]] - data.geom_xpos[pads[0]]))
        if orientations is None:
            orientations = data.geom_xmat[pads].copy()
        np.testing.assert_allclose(data.geom_xmat[pads], orientations, rtol=0, atol=1e-12)
        np.testing.assert_allclose(data.ten_length, 0, rtol=0, atol=1e-12)
    assert np.all(np.diff(gaps) < 0) and gaps[-1] < 0.02
    assert ET.tostring(original) == source
    qpos_before, qvel_before = data.qpos.copy(), data.qvel.copy()
    _, gaps, offsets = reference_robotiq140_pad_path(model, data)
    assert gaps[0] > 0.12 and gaps[-1] < 0.01
    assert np.linalg.norm(offsets[-1] - offsets[0]) > 0.02
    np.testing.assert_array_equal(data.qpos, qpos_before)
    np.testing.assert_array_equal(data.qvel, qvel_before)


def test_optional_knuckle_contacts_preserve_visuals_inertia_and_object_masks():
    mujoco = pytest.importorskip("mujoco")
    folder = (
        Path(__file__).resolve().parents[1] / "runs/robot-mechanisms/robotiq140-knuckle-contacts-v1"
    )
    if not (folder / "manifest.json").exists():
        pytest.skip("requires the separately prepared full-source contact candidate")
    root = reference_robotiq140_mechanism(panda_source(gripper="Robotiq140Gripper"))
    before = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    detailed_robotiq140_knuckle_contacts(root, folder)
    after = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    for name in (
        "body_mass",
        "body_inertia",
        "body_ipos",
        "body_iquat",
        "actuator_ctrlrange",
        "exclude_signature",
    ):
        np.testing.assert_array_equal(getattr(before, name), getattr(after, name))
    for i in range(before.ngeom):
        name = before.geom(i).name
        j = after.geom(name).id
        np.testing.assert_array_equal(before.geom_pos[i], after.geom_pos[j])
        np.testing.assert_array_equal(before.geom_quat[i], after.geom_quat[j])
        np.testing.assert_array_equal(before.geom_friction[i], after.geom_friction[j])
        if name.endswith(("outer_knuckle_collision", "inner_knuckle_collision")):
            assert after.geom_contype[j] == after.geom_conaffinity[j] == 0
        else:
            assert before.geom_contype[i] == after.geom_contype[j]
            assert before.geom_conaffinity[i] == after.geom_conaffinity[j]
    for i in range(before.nmesh):
        j = after.mesh(before.mesh(i).name).id
        for array, adr, num in (
            ("mesh_vert", "mesh_vertadr", "mesh_vertnum"),
            ("mesh_face", "mesh_faceadr", "mesh_facenum"),
        ):
            a, n = int(getattr(before, adr)[i]), int(getattr(before, num)[i])
            b, k = int(getattr(after, adr)[j]), int(getattr(after, num)[j])
            np.testing.assert_array_equal(
                getattr(before, array)[a : a + n], getattr(after, array)[b : b + k]
            )
