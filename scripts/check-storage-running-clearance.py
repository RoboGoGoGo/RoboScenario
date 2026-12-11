"""Measure source storage contact jamming under bounded native joint forces.

Writes diagnostic metrics and the tested model, never robot episodes or datasets.
No candidate is promoted to a room or robot task by this check.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.storage_mechanism import standalone


def check(folder, clearance, output):
    started = time.monotonic()
    xml, fixtures = standalone("painted_wooden_cabinet", folder=folder, contact_clearance=clearance)
    output.mkdir(exist_ok=False)
    (output / "model.xml").write_text(xml)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    joints = [model.joint(f["joint"]) for f in fixtures if f.get("joint")]
    qids = np.array([int(j.qposadr[0]) for j in joints])
    dofs = np.array([int(j.dofadr[0]) for j in joints])
    slide = np.array([int(j.type[0]) == mujoco.mjtJoint.mjJNT_SLIDE for j in joints])
    kp, kd = np.where(slide, 800.0, 40.0), np.where(slide, 50.0, 8.0)
    force_limit = np.where(slide, 40.0, 8.0)
    maximum_penetration = 0.0
    maximum_force = np.zeros(len(joints))
    targets = np.zeros(len(joints))

    def step():
        nonlocal maximum_penetration
        force = np.clip(
            kp * (targets - data.qpos[qids]) - kd * data.qvel[dofs], -force_limit, force_limit
        )
        data.qfrc_applied[dofs] = force
        maximum_force[:] = np.maximum(maximum_force, np.abs(force))
        mujoco.mj_step(model, data)
        maximum_penetration = max(
            maximum_penetration, max((-c.dist for c in data.contact), default=0.0)
        )
        if not np.isfinite(data.qpos).all() or any(w.number for w in data.warning):
            raise RuntimeError("Unstable native contact model")

    def drive(index, target):
        targets[index] = target
        for tick in range(8000):
            step()
            error = abs(data.qpos[qids[index]] - target)
            tolerance = 0.0025 if slide[index] else 0.012
            if tick > 100 and error < tolerance and abs(data.qvel[dofs[index]]) < 0.01:
                break
        return float(data.qpos[qids[index]])

    results = []
    mujoco.mj_forward(model, data)
    try:
        for index, joint in enumerate(joints):
            closed = drive(index, 0.0)
            upper = float(joint.range[1])
            opened = drive(index, 0.97 * upper)
            reclosed = drive(index, 0.0)
            tolerance = 0.004 if slide[index] else 0.025
            results.append(
                dict(
                    joint=joint.name,
                    closed=closed,
                    opened=opened,
                    reclosed=reclosed,
                    upper=upper,
                    passed=abs(closed) < tolerance
                    and opened > 0.9 * upper
                    and abs(reclosed) < tolerance,
                )
            )
    finally:
        data.qfrc_applied[:] = 0
    result = dict(
        passed=all(r["passed"] for r in results) and maximum_penetration < 0.003,
        candidate_clearance_m=clearance,
        results=results,
        maximum_native_penetration_m=maximum_penetration,
        maximum_drive_force=maximum_force.tolist(),
        force_limits=force_limit.tolist(),
        wall_seconds=time.monotonic() - started,
        native_seconds=float(data.time),
        native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
        native_version=mujoco.__version__,
        recording=False,
        pose_assistance=False,
        robot_manipulation_qualified=False,
        measured_material_calibration=False,
    )
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clearance", nargs="+", type=float, default=[0.0, 0.001, 0.0015, 0.002])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = [
        check(args.asset, gap, args.output / f"clearance-{gap:.6f}") for gap in args.clearance
    ]
    (args.output / "comparison.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
