"""Locate and verify camera-independent tool telemetry in native policy observations."""

import argparse
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.lerobot_export import dataset_contract
from scipy.spatial.transform import Rotation

from roboscenario.kitchen import write_json


def calibrate(config, seed):
    env = make_environment(TaskConfig.from_dict(config))
    try:
        obs = env.reset(seed)
        native = env.env
        raw = native._get_observations()
        slices = {}
        inputs = np.empty(0, dtype=np.float32)
        for key, value in raw.items():
            sensor = native._observables.get(key)
            if sensor is None or sensor.modality != "robot0_proprio":
                continue
            field = np.asarray(value, dtype=np.float32).ravel()
            slices[key] = [len(inputs), len(inputs) + len(field)]
            inputs = np.r_[inputs, field]
        if not np.array_equal(obs.state, inputs):
            raise ValueError("Named native proprioception does not reconstruct the public state vector")
        names = dict(base_q="robot0_base_quat", tool_xyz="robot0_base_to_eef_pos",
                     tool_q="robot0_base_to_eef_quat_site")
        sensor_values = {role: raw[key] for role, key in names.items()}
        robot = native.robots[0]
        ctrl = robot.part_controllers["right"]
        base_tri = Rotation.from_quat(sensor_values["base_q"]).as_matrix()
        controller_from_base = ctrl.origin_ori.T @ base_tri
        xyz = ctrl.origin_ori.T @ (ctrl.ref_pos - ctrl.origin_pos)
        bias = xyz - controller_from_base @ sensor_values["tool_xyz"]
        tool_rot = ctrl.origin_ori.T @ ctrl.ref_ori_mat
        measured = controller_from_base @ Rotation.from_quat(sensor_values["tool_q"]).as_matrix()
        error = float(Rotation.from_matrix(measured @ tool_rot.T).magnitude())
        if error > 1e-5:
            raise ValueError("Public tool orientation and controller site disagree")
        return {
            "contract": dataset_contract(env.spec), "state_slices": {role: slices[key] for role, key in names.items()},
            "controller_from_base": controller_from_base.tolist(), "origin_bias_m": bias.tolist(),
            "action_slices": {name: list(robot.composite_controller._action_split_indexes[name])
                              for name in ("right", "right_gripper")},
            "orientation_mismatch_rad": error,
        }
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", default="TurnOnMicrowave")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    groups = [row for row in plan["groups"] if row["split"] == "training"
              and row["config"]["task"] == args.task][:2]
    if args.task.startswith("RoboScenario"):
        from roboscenario.kitchen_tasks import register_tasks

        register_tasks()
    evidence = [(row["id"], calibrate(row["config"], plan["suite"]["seeds"][0])) for row in groups]
    if len(evidence) != 2:
        raise ValueError("Need two calibration rooms")
    profile = evidence[0][1]
    for _, current in evidence[1:]:
        for key in ("contract", "state_slices", "action_slices"):
            if current[key] != profile[key]:
                raise ValueError(f"Public telemetry binding changed between calibration rooms: {key}")
        for key in ("controller_from_base", "origin_bias_m"):
            if not np.allclose(current[key], profile[key], atol=1e-5):
                raise ValueError(f"The reported controller frame is not invariant: {key}")
    write_json(args.output, {"schema": "roboscenario-proprio-tool-frame-v1", **profile,
                             "verified_training_groups": [name for name, _ in evidence]})


if __name__ == "__main__":
    main()
