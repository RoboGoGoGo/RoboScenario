"""Explain native appliance-button control using the recorded physical trajectory."""

import argparse
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_audit import observation_hash


def diagnose(archive):
    source = Episode(archive)
    expected = observation_hash(source.observation(0))
    config = source.spec.config
    adapter = make_environment(config)
    try:
        for _ in range(8):
            if observation_hash(adapter.reset(source.manifest["seed"])) == expected:
                break
        else:
            raise ValueError("The archived appliance reset could not be reproduced")
        native = adapter.env
        for camera in config.cameras:
            sensor = native._observables[f"{camera}_image"]
            sensor.set_enabled(False)
            sensor.set_active(False)
        if config.task == "StartCoffeeMachine":
            machine = native.coffee_machine
            buttons = [f"{machine.naming_prefix}{name}" for name in machine._start_button_names]
        elif config.task == "TurnOnMicrowave":
            machine = native.microwave
            buttons = [f"{machine.name}_start_button"]
        else:
            raise ValueError("Pass a coffee-machine or microwave task archive")
        robot = native.robots[0]
        model, state = native.sim.model, native.sim.data
        arm = robot.part_controllers["right"]
        frame = state.get_body_xmat(machine.root_body)
        origin = state.get_body_xpos(machine.root_body)
        ids = [model.geom_name2id(name) for name in buttons]
        geoms = [{
            "name": name, "world_m": state.geom_xpos[idx].tolist(),
            "machine_frame_m": (frame.T @ (state.geom_xpos[idx] - origin)).tolist(),
            "rotation_in_machine": (frame.T @ state.geom_xmat[idx].reshape(3, 3)).tolist(),
            "size_m": model.geom_size[idx].tolist(), "type": int(model.geom_type[idx]),
        } for name, idx in zip(buttons, ids, strict=True)]
        gripper = {model.geom_name2id(name) for name in robot.gripper["right"].contact_geoms}
        base = robot.part_controllers.get("base")
        trace = []
        for tick, action in enumerate(source.data["action"], 1):
            native.step(action)
            if tick % 5 == 0 or tick == source.steps:
                nearest = min(ids, key=lambda idx: np.linalg.norm(state.geom_xpos[idx] - arm.ref_pos))
                contacts = []
                for item in state.contact[:state.ncon]:
                    if item.geom1 in gripper or item.geom2 in gripper:
                        contacts.append([model.geom_id2name(i) for i in (item.geom1, item.geom2)])
                trace.append({
                    "tick": tick, "tip_minus_button_machine_m":
                        (frame.T @ (arm.ref_pos - state.geom_xpos[nearest])).tolist(),
                    "base_minus_button_machine_m": (
                        frame.T @ (base.get_base_pose()[0] - state.geom_xpos[nearest])
                    ).tolist() if base is not None else None,
                    "contacts": contacts, "turned_on": bool(machine.get_state()["turned_on"]),
                })
        return {"archive_sha256": file_hash(archive), "task": config.task, "appliance": machine.name,
                "buttons": geoms, "trace": trace, "final_native_success": bool(native._check_success())}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write_json(args.output, {"scope": "Privileged post-rollout diagnosis",
                             "episodes": [diagnose(path) for path in args.archive]})


if __name__ == "__main__":
    main()
