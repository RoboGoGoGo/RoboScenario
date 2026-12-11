"""Locate physical package losses in exact-start authored trajectory replays."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from robocasa.utils.object_utils import check_obj_fixture_contact
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_stages import verify_stages
from roboscenario.kitchen_tasks import STATION_PANTRY_TASK, register_tasks


def trace(path, *, teacher_stages=True):
    ep = Episode(path)
    config = ep.spec.config
    if config.task != STATION_PANTRY_TASK or config.robots != ("PandaOmron",):
        raise ValueError("Provide a native PandaOmron package trajectory")
    source_sha = file_hash(path)
    segments = (verify_stages(json.loads(path.with_name(path.stem+"-stages.json").read_text()),
                             archive_sha256=source_sha,task=config.task,steps=ep.steps) if teacher_stages else
                [{"stage":"observation-policy","first_action":0,"stop_action":ep.steps}])
    expected = observation_hash(ep.observation(0))
    adapter = make_environment(config)
    try:
        for _ in range(8):
            if observation_hash(adapter.reset(ep.manifest["seed"]))==expected:
                break
        else:
            raise ValueError("Package replay could not reproduce the exact public start")
        env = adapter.env
        for camera in config.cameras:
            observation = env._observables[camera+"_image"]
            observation.set_enabled(False)
            observation.set_active(False)
        sim = env.sim
        robot = env.robots[0]
        arm,base = (robot.part_controllers[part] for part in ("right","base"))
        obj = env.objects["obj"]
        body = env.obj_body_id["obj"]
        fingers = robot.gripper["right"].important_geoms
        pad_based = [fingers[side] for side in ("left_finger","right_finger")]
        pads = [[sim.model.geom_name2id(name) for name in fingers[side]]
                for side in ("left_fingerpad","right_fingerpad")]
        touch_geoms = {sim.model.geom_name2id(name) for name in robot.gripper["right"].contact_geoms}
        contact_counter = Counter()
        frames = []
        first_supported,last_bilateral,lifted = None,None,None
        segment_index = 0
        initial_z = float(sim.data.body_xpos[body,2])
        aperture_max = 0.

        def clearance():
            left,right = (sim.data.geom_xpos[ids].mean(0) for ids in pads)
            axis = right-left
            axis /= max(np.linalg.norm(axis),1.e-9)
            edges = []
            for geometries,sign in zip(pads,(1.,-1.),strict=True):
                positions = []
                for geom in geometries:
                    frame = sim.data.geom_xmat[geom].reshape(3,3)
                    depth = float(np.abs(axis@frame)@sim.model._model.geom_aabb[geom,3:])
                    positions.append(float(sim.data.geom_xpos[geom]@axis+sign*depth))
                edges.append(max(positions) if sign>0 else min(positions))
            return max(0.,edges[1]-edges[0])

        for tick, action in enumerate(ep.data["action"],1):
            env.step(action)
            while tick>segments[segment_index]["stop_action"]:
                segment_index += 1
            segment = segments[segment_index]
            cent = sim.data.body_xpos[body].copy()
            bilateral = bool(env._check_grasp(pad_based,obj))
            supported = bool(check_obj_fixture_contact(env,"obj",env.prep_counter))
            if bilateral:
                last_bilateral = tick
            if lifted is None and cent[2]>initial_z+.095 and bilateral:
                lifted = tick
            if first_supported is None and supported:
                first_supported = tick
            for item in sim.data.contact[:sim.data.ncon]:
                if (item.geom1 in touch_geoms)==(item.geom2 in touch_geoms):
                    continue
                other = item.geom2 if item.geom1 in touch_geoms else item.geom1
                name = sim.model.geom_id2name(other)
                contact_counter[segment["stage"],name or str(other)] += 1
            if tick%10==0 or tick in (1,ep.steps,segment["stop_action"]):
                origin,orientation = base.get_base_pose()
                aperture = clearance()
                aperture_max = max(aperture_max,aperture)
                frames.append({"tick":tick,"stage":segment["stage"],"body_m":cent.tolist(),
                               "tool_m":arm.ref_pos.tolist(),"base_m":origin.tolist(),
                               "base_yaw_rad":float(np.arctan2(orientation[1,0],orientation[0,0])),
                               "tool_to_item_m":float(np.linalg.norm(cent-arm.ref_pos)),
                               "sampled_pad_gap_m":aperture,
                               "bilateral_contact":bilateral,"target_support":supported,
                               "native_success":bool(env._check_success())})
        replay_success = bool(env._check_success())
        if bool(ep.summary()["success"]) != replay_success:
            raise ValueError("Physical replay did not reproduce the archived native outcome")
        return {"archive":path.name,"archive_sha256":source_sha,"public_start_sha256":expected,
                "lift_tick":lifted,"last_bilateral_tick":last_bilateral,"first_target_support_tick":first_supported,
                "maximum_sampled_pad_gap_m":aperture_max,"package_dimensions_m":list(env.package.size),
                "contacts":[{"stage":stage,"geom":geom,"count":count}
                            for (stage,geom),count in contact_counter.most_common()],
                "frames":frames,"final_native_success":replay_success}
    finally:
        adapter.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archives",type=Path,nargs="+")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--observation-only",action="store_true",help="Replay action-model archives without teacher stages")
    args = p.parse_args()
    register_tasks()
    write_json(args.output,{"scope":"Privileged replay of matched archived sensor starts and actions",
                            "episodes":[trace(root,teacher_stages=not args.observation_only) for root in args.archives]})


if __name__=="__main__":
    main()
