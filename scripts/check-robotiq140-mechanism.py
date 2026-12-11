"""Isolated native linkage/contact check; a fixed fixture, not a robot grasp."""

import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.material_robot_assets import panda_source
from roboscenario.robotiq140_mechanism import (
    REFERENCE_COMMIT,
    detailed_robotiq140_knuckle_contacts,
    reference_robotiq140_mechanism,
)


def initial_data(model):
    data = mujoco.MjData(model)
    joints = [model.joint(f"robot0_joint{i}").qposadr[0] for i in range(1, 8)]
    data.qpos[joints] = [0, 0.19634954, 0, -2.61799388, 0, 2.94159265, 0.78539816]
    mujoco.mj_forward(model, data)
    return data


def model_xml(*, repaired, fixture, contacts=None):
    root = panda_source(gripper="Robotiq140Gripper")
    if repaired:
        reference_robotiq140_mechanism(root)
        if contacts is not None:
            detailed_robotiq140_knuckle_contacts(root, contacts)
    option = root.find("option")
    if option is None:
        option = ET.SubElement(root, "option")
    option.set("timestep", ".00025")
    for motor in list(root.find("actuator")):
        if motor.get("name", "").startswith("gripper0_"):
            root.find("actuator").remove(motor)
            ET.SubElement(
                root.find("actuator"),
                "motor",
                name=motor.get("name"),
                joint=motor.get("joint"),
                ctrlrange="-.2 .2",
                ctrllimited="true",
                forcerange="-.2 .2",
                forcelimited="true",
            )
    if fixture:
        # Author the fixed bench fixture from the initial, unmodified open pads.
        model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        data = initial_data(model)
        for name, value in (
            ("finger_joint", 0.4),
            ("left_inner_finger_joint", 0.4),
            ("left_inner_knuckle_joint", -0.4),
            ("right_outer_knuckle_joint", -0.4),
            ("right_inner_finger_joint", 0.4),
            ("right_inner_knuckle_joint", -0.4),
        ):
            data.qpos[model.joint("gripper0_" + name).qposadr[0]] = value
        mujoco.mj_forward(model, data)
        pads = [model.geom(f"gripper0_{s}_fingerpad_collision").id for s in ("left", "right")]
        center = data.geom_xpos[pads].mean(0)
        closing = data.geom_xpos[pads[1]] - data.geom_xpos[pads[0]]
        closing /= np.linalg.norm(closing)
        frame = data.geom_xmat[pads[0]].reshape(3, 3)
        other = frame[:, np.argmin(abs(frame.T @ closing))].copy()
        other -= closing * (other @ closing)
        other /= np.linalg.norm(other)
        rotation = np.column_stack((closing, other, np.cross(closing, other)))
        quat = np.empty(4)
        mujoco.mju_mat2Quat(quat, rotation.ravel())
        ET.SubElement(
            root.find("worldbody"),
            "geom",
            name="fixed_probe",
            type="box",
            pos=" ".join(map(str, center)),
            quat=" ".join(map(str, quat)),
            size=".02 .01 .025",
            friction=".7 .01 .001",
            rgba=".4 .6 .8 1",
        )
    return ET.tostring(root, encoding="unicode")


def check(*, repaired, fixture, contacts=None):
    xml = model_xml(repaired=repaired, fixture=fixture, contacts=contacts)
    model = mujoco.MjModel.from_xml_string(xml)
    data = initial_data(model)
    joints = [model.joint(f"robot0_joint{i}").id for i in range(1, 8)]
    qi, vi = model.jnt_qposadr[joints], model.jnt_dofadr[joints]
    arm = [model.actuator(f"robot0_torq_j{i}").id for i in range(1, 8)]
    motors = [model.actuator(f"gripper0_finger_{i}").id for i in (1, 2)]
    fingers = [
        model.joint(n).qposadr[0]
        for n in ("gripper0_finger_joint", "gripper0_right_outer_knuckle_joint")
    ]
    pads = [model.geom(f"gripper0_{s}_fingerpad_collision").id for s in ("left", "right")]
    target = data.qpos[qi].copy()
    kp = np.array([900, 900, 800, 800, 600, 400, 200])
    kd = np.array([90, 90, 80, 80, 50, 40, 25])
    force = np.empty(6)
    snapshots = []
    for step in range(16000):
        torque = kp * (target - data.qpos[qi]) - kd * data.qvel[vi] + data.qfrc_bias[vi]
        data.ctrl[arm] = np.clip(
            torque, model.actuator_ctrlrange[arm, 0], model.actuator_ctrlrange[arm, 1]
        )
        t = step * model.opt.timestep
        if t < 2:
            drive = min(0.15, t)
            data.ctrl[motors] = [drive, -drive]
        else:
            data.ctrl[motors] = np.clip(
                -0.8 * data.qpos[fingers]
                - 0.03
                * data.qvel[
                    model.jnt_dofadr[
                        [
                            model.joint("gripper0_finger_joint").id,
                            model.joint("gripper0_right_outer_knuckle_joint").id,
                        ]
                    ]
                ],
                -0.15,
                0.15,
            )
        mujoco.mj_step(model, data)
        if (
            not np.isfinite(data.qpos).all()
            or not np.isfinite(data.qvel).all()
            or any(w.number for w in data.warning)
        ):
            raise ValueError("Native linkage state is invalid.")
        if (step + 1) in (4000, 8000, 16000):
            contacts = {}
            for i, contact in enumerate(data.contact):
                if contact.efc_address < 0:
                    continue
                mujoco.mj_contactForce(model, data, i, force)
                names = tuple(sorted(model.geom(int(g)).name for g in contact.geom))
                contacts[str(names)] = contacts.get(str(names), 0.0) + max(0.0, float(force[0]))
            pad_forces = []
            for pad in pads:
                name = model.geom(pad).name
                pad_forces.append(
                    sum(v for k, v in contacts.items() if name in k and "fixed_probe" in k)
                )
            snapshots.append(
                dict(
                    time_s=float(data.time),
                    gap_m=float(np.linalg.norm(data.geom_xpos[pads[1]] - data.geom_xpos[pads[0]])),
                    pad_forces_N=pad_forces,
                    contacts_N=contacts,
                    q=data.qpos[fingers].tolist(),
                )
            )
    closed, opened = snapshots[1:]
    passed = bool(
        repaired
        and (min(closed["pad_forces_N"]) > 0.05 if fixture else closed["gap_m"] < 0.01)
        and opened["gap_m"] > 0.10
        and max(opened["pad_forces_N"]) < 0.001
    )
    return dict(
        repaired=repaired,
        fixed_fixture=fixture,
        passed=passed,
        snapshots=snapshots,
        model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--contacts", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = [
        check(repaired=repaired, fixture=fixture, contacts=args.contacts)
        for repaired, fixture in ((False, False), (True, False), (True, True))
    ]
    passed = all(r["passed"] for r in results if r["repaired"])
    receipt = dict(
        passed=passed,
        reference_commit=REFERENCE_COMMIT,
        native_version=mujoco.__version__,
        fixed_fixture_only=True,
        qualified_robot_grasp=False,
        recording=False,
        results=results,
    )
    (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)
    if not passed:
        raise ValueError("The gentle native linkage/fixture check failed.")


if __name__ == "__main__":
    main()
