"""Inspect the actual grasp, hinge swing, and base support in native breadbox archives."""

import argparse
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_tasks import STATION_BREADBOX_TASK, register_tasks


def replay(path):
    record = Episode(path)
    if record.spec.config.task != STATION_BREADBOX_TASK:
        raise ValueError("Expected a native original breadbox episode")
    env = make_environment(record.spec.config)
    try:
        for _ in range(6):
            obs = env.reset(record.manifest["seed"])
            if observation_hash(obs) == observation_hash(record.observation(0)):
                break
        else:
            raise ValueError("Could not match the physical archive's public reset")
        native = env.env
        for camera in record.spec.config.cameras:
            stream = native._observables[f"{camera}_image"]
            stream.set_enabled(False)
            stream.set_active(False)
        sim = native.sim
        robot = native.robots[0]
        root = native.obj_body_id["obj"]
        label = native.objects["obj"].naming_prefix
        bar = sim.model.geom_name2id(label+"grip_bar")
        pads = robot.gripper["right"].important_geoms
        jaws = tuple({sim.model.geom_name2id(name) for name in pads[key]}
                     for key in ("left_fingerpad","right_fingerpad"))
        start_xyz = sim.data.body_xpos[root].copy()

        def status(tick):
            groups = set()
            for contact in sim.data.contact[:sim.data.ncon]:
                if bar in (contact.geom1,contact.geom2):
                    groups.add(int(contact.geom2 if contact.geom1 == bar else contact.geom1))
            hinge = float(sim.data.get_joint_qpos(label+"lid_hinge"))
            wrist = robot.part_controllers["right"].ref_pos
            grip = sim.data.get_site_xpos(label+"grip_center")
            return {"tick": tick,"lid_rad": hinge,"grasp_bilateral": all(groups & jaw for jaw in jaws),
                    "box_translation_m": (sim.data.body_xpos[root]-start_xyz).tolist(),
                    "base_upright_cos": float(sim.data.body_xmat[root].reshape(3,3)[2,2]),
                    "wrist_handle_distance_m": float(np.linalg.norm(wrist-grip)),
                    "gripper_position": [float(sim.data.get_joint_qpos(name)) for name in robot.gripper["right"].joints]}

        rows = [status(0)]
        for tick,action in enumerate(record.data["action"],1):
            raw,reward,done,_ = native.step(action)
            actual = np.concatenate([np.asarray(raw[key]).ravel() for key in env.state_keys]).astype(np.float32)
            if not np.array_equal(actual,record.data["state"][tick]) or not np.isclose(reward,record.data["reward"][tick-1]):
                raise ValueError(f"Archived breadbox physics differs at step {tick}")
            rows.append(status(tick))
        solved = bool(native._check_success())
        if solved != record.summary()["success"]:
            raise ValueError("Terminal breadbox outcome changed on replay")
        peak = max(rows,key=lambda row:row["lid_rad"])
        return {"archive":str(path),"archive_sha256":file_hash(path),"steps":record.steps,"success":solved,
                "peak_opening":peak,"bilateral_grasp_steps":sum(r["grasp_bilateral"] for r in rows),
                "max_box_lift_m":max(r["box_translation_m"][2] for r in rows),"trace":rows}
    finally:
        env.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archives",type=Path,nargs="+")
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    register_tasks()
    write_json(args.output,{"scope":"Native breadbox replay with exact recorded RGB reset and proprioception",
                            "episodes":[replay(path) for path in args.archives]})


if __name__ == "__main__":
    main()
