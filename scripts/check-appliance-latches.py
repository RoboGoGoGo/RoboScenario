#!/usr/bin/env python3
"""Native latch disturbance, stopping and release checks on complete CAD assets."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.appliance_latch import DoorLatch, install_door_latch
from roboscenario.cad_contacts import resolve_asset
from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    assert mujoco.__version__ == "4.1.0"
    rows = []
    for appliance in ("washer", "dryer"):
        scene = resolve_asset(ROOT / "runs/asset-candidates" / ("cad-" + appliance + "-v3"))
        root = ET.fromstring(scene.xml)
        door, drum = appliance + "-door_joint", appliance + "-drum_joint"
        root.find(".//joint[@name='" + drum + "']").set("limited", "false")
        option = root.find("option")
        if option is None:
            option = ET.SubElement(root, "option")
        option.set("timestep", ".001")
        actuator = root.find("actuator")
        if actuator is None:
            actuator = ET.SubElement(root, "actuator")
        ET.SubElement(
            actuator,
            "motor",
            name="drum_motor",
            joint=drum,
            ctrllimited="true",
            ctrlrange="-3 3",
            forcelimited="true",
            forcerange="-3 3",
        )
        reference = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        install_door_latch(root, name="door_lock", door_joint=door)
        xml = ET.tostring(root, encoding="unicode")
        (args.output / (appliance + ".xml")).write_text(xml + "\n")
        m = mujoco.MjModel.from_xml_string(xml)
        for field in (
            "body_mass",
            "body_inertia",
            "body_ipos",
            "body_iquat",
            "geom_type",
            "geom_pos",
            "geom_quat",
            "geom_size",
            "geom_friction",
            "geom_solref",
            "geom_solimp",
            "geom_contype",
            "geom_conaffinity",
            "jnt_type",
            "jnt_range",
            "dof_armature",
            "dof_damping",
            "dof_frictionloss",
        ):
            np.testing.assert_array_equal(
                getattr(m, field), getattr(reference, field), err_msg=field
            )
        d = mujoco.MjData(m)
        mujoco.mj_forward(m, d)
        latch = DoorLatch(m, d, name="door_lock", door_joint=door, drum_joint=drum)
        motor = m.actuator("drum_motor").id
        drum_q = int(m.joint(drum).qposadr[0])
        latch.request_drive(True)
        try:
            latch.release()
        except ValueError:
            pass
        else:
            raise AssertionError("Door unlocked while drive was requested")
        peak_angle = peak_torque = 0.0
        for _ in range(1800):
            d.ctrl[motor] = np.clip(2.5 * (2 - d.qvel[latch.drum_dof]), -3, 3)
            d.qfrc_applied[latch.door_dof] = 14
            mujoco.mj_step(m, d)
            latch.observe_step()
            peak_angle = max(peak_angle, abs(float(d.qpos[latch.door_q])))
            peak_torque = max(peak_torque, abs(float(d.actuator_force[motor])))
            assert not d.warning.number.any() and np.isfinite(d.qpos).all()
        assert peak_angle < 0.01 and latch.engaged and peak_torque <= 3.000001
        speed = float(d.qvel[latch.drum_dof])
        assert 1.5 < speed < 2.1
        latch.request_drive(False)
        try:
            latch.release()
        except ValueError:
            pass
        else:
            raise AssertionError("Door unlocked before the drum stopped")
        d.qfrc_applied[:] = 0
        target = float(d.qpos[drum_q])
        for tick in range(2500):
            d.ctrl[motor] = np.clip(
                30 * (target - d.qpos[drum_q]) - 8 * d.qvel[latch.drum_dof], -3, 3
            )
            mujoco.mj_step(m, d)
            latch.observe_step()
            if latch.stopped_steps >= 20:
                break
        else:
            raise AssertionError("Native drum brake did not achieve stable rest")
        latch.release()
        assert not latch.engaged
        for _ in range(1800):
            d.qfrc_applied[latch.door_dof] = np.clip(
                90 * (1.2 - d.qpos[latch.door_q]) - 18 * d.qvel[latch.door_dof], -14, 14
            )
            mujoco.mj_step(m, d)
        assert d.qpos[latch.door_q] > 1.1
        try:
            latch.request_drive(True)
        except ValueError:
            pass
        else:
            raise AssertionError("Drive started with an open door")
        rows.append(
            dict(
                appliance=appliance,
                peak_door_opening_under_14nm_rad=peak_angle,
                spin_speed_rad_s=speed,
                peak_motor_torque_nm=peak_torque,
                brake_steps=tick + 1,
                stopped_stable_steps=latch.stopped_steps,
                released_door_angle_rad=float(d.qpos[latch.door_q]),
                native_warnings=d.warning.number.tolist(),
                exact_source_physical_fields=True,
            )
        )
    (args.output / "sources").mkdir()
    hashes = {}
    for name in ("appliance_latch.py", "cad_contacts.py", "cad_assembly.py"):
        path = ROOT / "src/roboscenario" / name
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copy2(path, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    result = dict(
        passed=True,
        rows=rows,
        source_sha256=hashes,
        scope="Private complete CAD appliance latch, bounded spinning, 14 Nm door disturbance, stable native braking and unlock/open controls. Authored equality-lock approximation, not a detailed bolt mechanism or measured break load. Whole-room, textile tumbling and wet operation remain unqualified.",
        current_room_promoted=False,
        recording=False,
        generated_episodes=0,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
