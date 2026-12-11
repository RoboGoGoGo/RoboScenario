"""Verify that packaging artwork changes native pixels without changing contacts or motion."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_tasks import STATION_PANTRY_TASK, register_tasks


def measure(before,after,seed,output):
    world = []
    try:
        for definition in (before,after):
            world.append(make_environment(TaskConfig.from_dict(definition)))
        reset = [env.reset(seed) for env in world]
        models = [item.env.sim.model for item in world]
        physical = ("body_mass","body_inertia","body_ipos","geom_size","geom_pos","geom_quat",
                    "geom_friction","geom_contype","geom_conaffinity","geom_solref","geom_solimp")
        for field in physical:
            if not np.array_equal(getattr(models[0],field),getattr(models[1],field)):
                raise ValueError(f"Packaging appearance changed physical field {field}")
        moves = (.018,-.012,.026)
        for i in range(1+len(moves)):
            state = [item.env.sim.data for item in world]
            if (not np.array_equal(state[0].qpos,state[1].qpos)
                    or not np.array_equal(state[0].qvel,state[1].qvel)):
                raise ValueError("Packaging appearance changed reset or subsequent native physics")
            if i<len(moves):
                a = np.zeros(len(world[0].spec.action_names))
                a[0],a[2] = moves[i],.07
                values = [env.step(a) for env in world]
                if not np.array_equal(values[0].observation.state,values[1].observation.state):
                    raise ValueError("Public proprioception changed on identical physical controls")
        if not np.array_equal(reset[0].state,reset[1].state):
            raise ValueError("Printed assets changed initial robot observations")
        cameras = {}
        preset = before["kwargs"]["pantry_preset"]
        for i,(name,first) in enumerate(reset[0].images.items()):
            second = reset[1].images[name]
            changed = float(np.any(first!=second,axis=-1).mean())
            record = {"changed_pixel_fraction":changed}
            if changed>0:
                for key,frame in (("plain",first),("printed",second)):
                    image_name = f"{preset}-camera-{i}-{key}.png"
                    with (output/image_name).open("xb") as f:
                        Image.fromarray(frame).save(f,format="PNG")
                    record[key] = {"file":image_name,"sha256":file_hash(output/image_name)}
            cameras[name] = record
        if not any(row["changed_pixel_fraction"]>0 for row in cameras.values()):
            raise ValueError("No native camera could see the new print finish")
        return {"package":preset,"seed":seed,"steps":len(moves),"physical_arrays":list(physical),"cameras":cameras}
    finally:
        for env in world:
            env.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plain",type=Path)
    p.add_argument("printed",type=Path)
    p.add_argument("--package",action="append",required=True)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    left,right = [json.loads(path.read_text()) for path in (args.plain,args.printed)]
    if left["suite"]["seeds"]!=right["suite"]["seeds"]:
        raise ValueError("Printed material comparison requires identical native seeds")
    args.output.mkdir(parents=True,exist_ok=False)
    register_tasks()
    rows = []
    for name in args.package:
        before,after = [next(g["config"] for g in plan["groups"] if g["config"]["task"]==STATION_PANTRY_TASK
                             and g["config"]["kwargs"]["pantry_preset"]==name) for plan in (left,right)]
        original = {**after,"kwargs":{k:v for k,v in after["kwargs"].items() if k!="pantry_printed"}}
        if original!=before or not after["kwargs"].get("pantry_printed"):
            raise ValueError("Printed material comparison changed more than packaging labels")
        rows.append(measure(before,after,left["suite"]["seeds"][0],args.output))
    write_json(args.output/"summary.json",{"scope":"Native packaging texture changes only","pairs":rows})


if __name__=="__main__":
    main()
