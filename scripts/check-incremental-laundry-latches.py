#!/usr/bin/env python3
"""Check responsive brake/open commands against native complete CAD appliances."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.appliance_latch import DoorLatch, install_door_latch
from roboscenario.cad_contacts import resolve_asset
from roboscenario.laundry_latched_interactive import (
    InteractiveLatchDynamics,
    InteractiveLatchedLaundryRoom,
)
from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []
    for appliance in ("washer", "dryer"):
        scene = resolve_asset(ROOT / "runs/asset-candidates" / ("cad-" + appliance + "-v3"))
        root = ET.fromstring(scene.xml)
        for part, alias in (("door", "_hinge"), ("drum", "_drum")):
            joint = root.find(".//joint[@name='" + appliance + "-" + part + "_joint']")
            joint.set("name", appliance + alias)
            if part == "drum":
                joint.set("limited", "false")
        option = root.find("option")
        if option is None:
            option = ET.SubElement(root, "option")
        option.set("timestep", ".001")
        actuators = root.find("actuator")
        if actuators is None:
            actuators = ET.SubElement(root, "actuator")
        ET.SubElement(
            actuators,
            "motor",
            name="drum_motor",
            joint=appliance + "_drum",
            ctrllimited="true",
            ctrlrange="-3 3",
            forcelimited="true",
            forcerange="-3 3",
        )
        install_door_latch(root, name="door_lock", door_joint=appliance + "_hinge")
        xml = ET.tostring(root, encoding="unicode")
        (args.output / (appliance + ".xml")).write_text(xml + "\n")
        m = mujoco.MjModel.from_xml_string(xml)
        d = mujoco.MjData(m)
        mujoco.mj_forward(m, d)
        room = InteractiveLatchedLaundryRoom.__new__(InteractiveLatchedLaundryRoom)
        room.model, room.data, room.np = m, d, np
        dof = int(m.joint(appliance + "_drum").dofadr[0])
        motor = m.actuator("drum_motor").id
        room.drums, room.running, room.drum_hold = (
            {appliance: (dof, motor)},
            {appliance: False},
            {appliance: 0.0},
        )
        room.hands = SimpleNamespace(held=None, before_step=lambda: None)
        room.motions, room.braking, room.pending_doors = {}, set(), {}
        room.latches = {
            appliance: DoorLatch(
                m,
                d,
                name="door_lock",
                door_joint=appliance + "_hinge",
                drum_joint=appliance + "_drum",
            )
        }
        room.mj = InteractiveLatchDynamics(room, mujoco)
        # The isolated complete appliance contains no loose laundry inventory.
        room.unqualified_contents = lambda name: []
        room.set_drum(appliance, True)
        room.mj.mj_step(m, d, nstep=1400)
        assert d.qvel[dof] > 1.5
        clock = float(d.time)
        started = time.monotonic()
        room.go_door(True) if appliance == "washer" else room.move_fixture(appliance, True)
        command_wall_s = time.monotonic() - started
        assert d.time == clock and room.latches[appliance].engaged
        assert appliance in room.braking and room.pending_doors[appliance]
        unlock = None
        for tick in range(10000):
            room.mj.mj_step(m, d)
            latch = room.latches[appliance]
            if not latch.engaged and unlock is None:
                unlock = dict(
                    speed_rad_s=float(d.qvel[dof]),
                    stable_native_steps=latch.stopped_steps,
                    elapsed_simulation_s=float(d.time - clock),
                )
                assert abs(unlock["speed_rad_s"]) < 0.01 and unlock["stable_native_steps"] >= 20
            assert abs(d.actuator_force[motor]) <= 3.000001
            assert abs(d.qfrc_applied[latch.door_dof]) <= 14.000001
            assert not d.warning.number.any()
            if not room.braking and not room.motions:
                break
        else:
            raise AssertionError("Incremental brake/open sequence did not terminate")
        assert unlock and d.qpos[latch.door_q] > 1.4
        rows.append(
            dict(
                appliance=appliance,
                command_stepped_physics=False,
                sampled_command_wall_s=command_wall_s,
                unlock=unlock,
                final_opening_rad=float(d.qpos[latch.door_q]),
                native_steps=tick + 1,
            )
        )
    (args.output / "sources").mkdir()
    hashes = {}
    for name in (
        "appliance_latch.py",
        "laundry_latched_interactive.py",
        "laundry_latched_runtime.py",
        "laundry_latched_scene.py",
    ):
        path = ROOT / "src/roboscenario" / name
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copy2(path, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    result = dict(
        passed=True,
        rows=rows,
        source_sha256=hashes,
        nonblocking_stop=True,
        native_stable_stop_before_unlock=True,
        opening_after_unlock=True,
        scope="Incremental brake and pending-open controls on complete isolated CAD appliances, bounded native torques and twenty-step stable stop. Full furnished-room frontend checked separately.",
        current_room_promoted=False,
        recording=False,
        generated_episodes=0,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
