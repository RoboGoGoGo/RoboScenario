"""A source scan must replace the complete procedural toy, including wheels."""

import json
from xml.etree import ElementTree as ET

import numpy as np
import pytest


def test_rigid_scan_replaces_children_retains_mass_and_robot_inertia(tmp_path, monkeypatch):
    mj = pytest.importorskip("mujoco")
    from roboscenario import scanned_room_detail as detail

    monkeypatch.setattr(detail, "detailed_room_xml", lambda xml: xml)
    root = ET.fromstring("""<mujoco><compiler inertiagrouprange="0 0"/>
      <asset/><worldbody><body name="robot0_arm" pos="0 0 1">
        <joint name="robot0_joint" type="hinge" range="-1 1"/>
        <geom type="box" size=".1 .1 .1" mass="1.3" group="0"/>
      </body></worldbody><actuator>
        <motor joint="robot0_joint" ctrlrange="-2 2" ctrllimited="true"/>
      </actuator></mujoco>""")
    for index, (name, slug, _, _) in enumerate(detail.SCANNED_TOYS):
        body = ET.SubElement(root.find("worldbody"), "body", name=name, pos=f"{index} 0 .2")
        ET.SubElement(body, "freejoint", name=name + "_free")
        ET.SubElement(body, "inertial", mass=".22", pos="0 0 0", diaginertia=".01 .01 .01")
        ET.SubElement(body, "geom", type="box", size=".1 .1 .1", group="0")
        wheel = ET.SubElement(body, "body", name=name + "_old_wheel")
        ET.SubElement(wheel, "joint", type="hinge")
        ET.SubElement(wheel, "geom", type="sphere", size=".03", mass=".025", group="0")
        folder = tmp_path / slug
        folder.mkdir()
        (folder / "model.obj").write_text(
            "v 0 0 0\nv .05 0 0\nv 0 .05 0\nv 0 0 .05\nf 1 3 2\nf 1 2 4\nf 2 3 4\nf 3 1 4\n"
        )
        (folder / "manifest.json").write_text(
            json.dumps(
                dict(
                    parts=[dict(mesh="model.obj", texture=None)],
                    collision_meshes=["model.obj"],
                    collision_volume_m3=[1.0],
                )
            )
        )
    xml = ET.tostring(root, encoding="unicode")
    original = mj.MjModel.from_xml_string(xml)
    result = detail.scanned_toy_room_xml(xml, asset_root=tmp_path)
    candidate = mj.MjModel.from_xml_string(result)
    assert candidate.njnt == original.njnt - 4
    assert "_old_wheel" not in result
    assert ET.fromstring(result).find("compiler").get("inertiagrouprange") == "0 0"
    for name, _, _, _ in detail.SCANNED_TOYS:
        old, new = original.body(name).id, candidate.body(name).id
        assert candidate.body_mass[new] == pytest.approx(original.body_subtreemass[old])
        assert candidate.body_mass[new] == pytest.approx(0.245)
        assert np.all(candidate.body_inertia[new] > 0)
        geoms = np.flatnonzero(candidate.geom_bodyid == new)
        assert len(geoms) == 2
        physical = geoms[candidate.geom_contype[geoms] != 0]
        assert len(physical) == 1 and candidate.geom_group[physical[0]] == 0
    a, b = original.body("robot0_arm").id, candidate.body("robot0_arm").id
    for field in ("body_mass", "body_inertia", "body_ipos", "body_iquat"):
        np.testing.assert_array_equal(getattr(original, field)[a], getattr(candidate, field)[b])
    np.testing.assert_array_equal(original.actuator_ctrlrange, candidate.actuator_ctrlrange)
