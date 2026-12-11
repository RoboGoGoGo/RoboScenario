#!/usr/bin/env python3
"""Profile an isolated copy of the accepted impact state, without episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=ROOT/"runs/sewn-garment-reference-thickness-v2")
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    source = args.source.resolve()
    receipt = json.loads((source/"diagnostic.json").read_text())
    assert receipt["impact_within_unchanged_limits"] is True
    model = mujoco.MjModel.from_xml_path(str(source/"model.xml"))
    data = mujoco.MjData(model)
    with np.load(source/"last-native-state.npz",allow_pickle=False) as saved:
        mujoco.mj_setState(model,data,saved["state"],int(saved["signature"]))
    mujoco.mj_forward(model,data)
    previous = mujoco.get_mjcb_time()
    mujoco.set_mjcb_time(time.perf_counter)
    try:
        data.timer.duration[:] = 0
        data.timer.number[:] = 0
        started = time.perf_counter()
        mujoco.mj_step(model,data,nstep=10)
        wall = time.perf_counter()-started
        timers = {}
        for name in dir(mujoco.mjtTimer):
            if name.startswith("mjTIMER_"):
                timer = data.timer[int(getattr(mujoco.mjtTimer,name))]
                timers[name] = dict(total_wall_s=float(timer.duration),calls=int(timer.number),
                    wall_s_per_call=float(timer.duration/max(1,timer.number)))
        result = dict(profiling_completed=True,source_model_sha256=receipt["native_model_sha256"],
            source_checkpoint_sha256=hashlib.sha256((source/"last-native-state.npz").read_bytes()).hexdigest(),
            native_steps=10,elapsed_native_s=10*float(model.opt.timestep),wall_s=wall,
            mean_wall_s_per_step=wall/10,timers=timers,timers_are_nested_not_additive=True,
            degrees_of_freedom=model.nv,native_contacts=int(data.ncon),native_constraints=int(data.nefc),
            arena_high_water_bytes=int(data.maxuse_arena),native_warning_counts=data.warning.number.tolist(),
            finite=bool(np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()),
            physical_parameters_unchanged=True,source_checkpoint_unchanged=True,
            physical_handling_qualified=False,current_room_promoted=False,recording=False,generated_episodes=0)
        (args.output/"profile.json").write_text(json.dumps(result,indent=2)+"\n")
        shutil.copy2(__file__,args.output/Path(__file__).name)
        print(json.dumps({key:result[key] for key in ("profiling_completed","wall_s","native_contacts","native_constraints")}))
    finally:
        mujoco.set_mjcb_time(previous)


if __name__ == "__main__":
    main()
