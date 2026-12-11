"""Verify visually dressed kitchens retain all native colliders and control dynamics."""

import argparse
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks


def trial(before,after,seed):
    adapters = []
    try:
        for config in (before,after):
            adapters.append(make_environment(TaskConfig.from_dict(config)))
        initial = [adapter.reset(seed) for adapter in adapters]
        sims = [adapter.env.sim for adapter in adapters]
        a,b = [sim.model._model for sim in sims]
        added = [i for i in range(b.ngeom) if b.geom(i).name.startswith("rs_dressing_")]
        remap = np.arange(a.ngeom)
        if any(a.geom(int(i)).name!=b.geom(int(i)).name for i in remap):
            raise ValueError("Dressing must append geometry without changing native geom order")
        if not added or b.ngeom!=a.ngeom+len(added) or (b.geom_contype[added].any() or b.geom_conaffinity[added].any()):
            raise ValueError("The added kitchen dressing must remain entirely visual")
        fields = ("geom_pos","geom_quat","geom_size","geom_type","geom_friction","geom_contype","geom_conaffinity")
        if any(not np.array_equal(getattr(a,key),getattr(b,key)[remap]) for key in fields):
            raise ValueError("Dressing altered a pre-existing native geom")
        if (a.njnt!=b.njnt or a.nu!=b.nu or any(not np.array_equal(getattr(a,key),getattr(b,key)[:a.nbody])
                                               for key in ("body_mass","body_inertia"))):
            raise ValueError("Dressing altered native inertia or articulation")
        views = {name:float(np.any(rgb!=initial[1].images[name],axis=-1).mean()) for name,rgb in initial[0].images.items()}
        for tick in range(6):
            if any(not np.array_equal(getattr(sims[0].data,k),getattr(sims[1].data,k)) for k in ("qpos","qvel")):
                raise ValueError("Visual dressing did not retain exact native motion")
            if tick<5:
                action = np.zeros(len(adapters[0].spec.action_names))
                action[:3] = [.04*(tick%2),.009,-.017]
                stepped = [adapter.step(action) for adapter in adapters]
                if not np.array_equal(stepped[0].observation.state,stepped[1].observation.state):
                    raise ValueError("Visual dressing changed the resulting public proprioception")
        return {"added_visual_geoms":len(added),"unchanged_native_geoms":len(remap),"matched_physics_steps":5,
                "changed_initial_camera_pixel_fraction":views,"seed":seed}
    finally:
        for adapter in adapters:
            adapter.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plain",type=Path)
    p.add_argument("dressed",type=Path)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    a,b = (json.loads(path.read_text()) for path in (args.plain,args.dressed))
    paired = {g["id"]:g for g in b["groups"]}
    if a["suite"]["seeds"]!=b["suite"]["seeds"]:
        raise ValueError("Room dressing comparison must use the same controlled seeds")
    register_tasks()
    rows = []
    for g in a["groups"]:
        if g["config"]["task"]!=STATION_CLOSE_TASK:
            continue
        before,after = g["config"],paired[g["id"]]["config"]
        blueprint = {k:v for k,v in after["kwargs"]["room_blueprint"].items() if k not in ("dressing","dressing_sha256")}
        if before!={**after,"kwargs":{**after["kwargs"],"room_blueprint":blueprint}}:
            raise ValueError("The matched dressing plans differ beyond counter trim")
        row = {"room":g["room"],**trial(before,after,a["suite"]["seeds"][0])}
        print(json.dumps(row),flush=True)
        rows.append(row)
    write_json(args.output,{"scope":"Native before/after dressing, fixed control actions","pairs":rows})


if __name__=="__main__":
    main()
