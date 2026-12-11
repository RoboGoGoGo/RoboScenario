"""Recover appliance-relative contact paths from successful native training episodes."""

import argparse
import json
from pathlib import Path

from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_audit import observation_hash


def extract(path, row):
    episode = Episode(path)
    if episode.spec.config.task!="TurnOnMicrowave" or not episode.summary()["success"]:
        raise ValueError("Press templates require a successful recorded training microwave activation")
    original = observation_hash(episode.observation(0))
    adapter = make_environment(episode.spec.config)
    try:
        for _ in range(8):
            if observation_hash(adapter.reset(episode.manifest["seed"]))==original:
                break
        else:
            raise ValueError("The original successful reset could not be reproduced")
        env = adapter.env
        for camera in episode.spec.config.cameras:
            sensor = env._observables[camera+"_image"]
            sensor.set_enabled(False)
            sensor.set_active(False)
        sim, fixture = env.sim,env.microwave
        arm = env.robots[0].part_controllers["right"]
        button = sim.model.geom_name2id(fixture.name+"_start_button")
        basis = sim.data.get_body_xmat(fixture.root_body).copy()
        reference = []
        for tick, action in enumerate(episode.data["action"],1):
            env.step(action)
            position = basis.T@(arm.ref_pos-sim.data.geom_xpos[button])
            orientation = basis.T@arm.ref_ori_mat
            reference.append({"tick":tick,"position_m":position.tolist(),"rotation":orientation.tolist()})
            if fixture.get_state()["turned_on"]:
                break
        else:
            raise ValueError("Native replay did not reproduce the switch event")
        event = reference[-1]["tick"]
        indices = [max(1,event-delta) for delta in (45,32,22,14,8,3,0)]
        poses = [reference[i-1] for i in sorted(set(indices))]
        return {"archive_sha256":row["archive_sha256"],"group":row["group"],"seed":row["seed"],
                "exact_sensor_start":original,"switch_tick":event,"poses":poses,
                "layout":episode.spec.config.kwargs["layout_and_style_ids"][0][0]}
    finally:
        adapter.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("training",type=Path)
    p.add_argument("--layout",type=int,action="append",required=True)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    root = args.training.resolve()
    summary = json.loads((root/"summary.json").read_text())
    plan = json.loads((root/"plan.json").read_text())
    layouts = {g["id"]:g["config"]["kwargs"]["layout_and_style_ids"][0][0] for g in plan["groups"]
               if g["split"]=="training" and g["config"]["task"]=="TurnOnMicrowave"}
    cases = []
    for row in summary["episodes"]:
        if row["success"] and not row["error"] and layouts.get(row["group"]) in args.layout:
            archive = (root/row["archive"]).resolve()
            if not archive.is_relative_to(root) or file_hash(archive)!=row["archive_sha256"]:
                raise ValueError("Successful contact reference archive changed")
            cases.append(extract(archive,row))
    if {row["layout"] for row in cases}!=set(args.layout):
        raise ValueError("Each selected training layout needs at least one verified successful replay")
    write_json(args.output,{"scope":"Privileged native appliance contact motion; original task successes only",
                            "schema":"roboscenario-appliance-contact-template-v1","task":"TurnOnMicrowave",
                            "source_summary_sha256":file_hash(root/"summary.json"),"replay_templates":cases})


if __name__=="__main__":
    main()
