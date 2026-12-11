#!/usr/bin/env python3
"""Plan a checked approach in the exact current room; no execution claim."""

import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path
from types import SimpleNamespace

import mujoco
import numpy as np

from roboscenario.household_mobile_navigation import PoseChecker, plan_base_route
from roboscenario.living_native_pbr import LivingExportView
from roboscenario.native_mesh_grasp import NativeMeshGrasp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--asset",choices=("toy-train","robot-toy"),default="toy-train")
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    view = LivingExportView()
    try:
        assert view.identity == "11e29b695fc334c34e79d1cacb02245dbc169bf33e081bc9686e5939b039c91e"
        robot = view.env.robots[0]
        for _ in range(40):
            action = robot.composite_controller.create_action_vector(dict(right=np.zeros(6),
                right_gripper=[-1],base=np.zeros(3),torso=[0],base_mode=0.0))
            view.env.step(action)
        model,data = view.model,view.data
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        before = np.empty(mujoco.mj_stateSize(model,signature))
        mujoco.mj_getState(model,data,before,signature)
        caches = {name:getattr(data,name).copy() for name in ("qacc","qacc_warmstart","efc_force","qfrc_constraint")}
        margins = model.geom_margin.copy()
        target = model.body(args.asset).id
        checker = PoseChecker(view.env,attached=False)
        failures,chosen,route = [],None,None
        for distance in (.46,.52,.58,.64,.70):
            for yaw in (math.pi/4,math.pi/2,0,math.pi,-math.pi/2,-math.pi/4,3*math.pi/4):
                goal = np.r_[data.xipos[target,:2]-distance*np.array([math.cos(yaw),math.sin(yaw)]),yaw]
                if not checker.valid(goal):
                    failures.append(dict(goal=goal.tolist(),reason="stance collision"))
                    continue
                mujoco.mj_forward(checker.model,checker.data)
                scratch = SimpleNamespace(sim=SimpleNamespace(model=SimpleNamespace(_model=checker.model),
                    data=SimpleNamespace(_data=checker.data)),robots=view.env.robots)
                try:
                    NativeMeshGrasp(scratch,target=args.asset).plan()
                    planned = plan_base_route(view.env,goal,attached=False,max_expansions=1500)
                except Exception as error:
                    failures.append(dict(goal=goal.tolist(),reason=str(error)[:200]))
                    continue
                chosen,route = goal,planned
                break
            if chosen is not None:
                break
        assert chosen is not None,"No current-room reachable, collision-checked approach in the declared budget"
        after = np.empty_like(before)
        mujoco.mj_getState(model,data,after,signature)
        np.testing.assert_array_equal(after,before)
        np.testing.assert_array_equal(model.geom_margin,margins)
        for name,value in caches.items():
            np.testing.assert_array_equal(getattr(data,name),value)
        site = view.env.household.base_site
        result = dict(passed=True,asset=args.asset,scene_sha256=view.scene.lock()["scene_sha256"],
            native_model_sha256=view.identity,route=route,goal=chosen.tolist(),
            base_site_body_id=int(model.site_bodyid[site]),base_site_local_quaternion_wxyz=model.site_quat[site].tolist(),
            failed_candidates=failures,planning_preserves_executing_full_state_caches_and_margins=True,
            privileged_native_geometry_planning=True,native_execution_qualified=False,
            original_live_controls_sha256=hashlib.sha256((Path.cwd()/"src/roboscenario/household_live.py").read_bytes()).hexdigest(),
            current_room_promoted=False,recording=False,generated_episodes=0)
        (args.output/"qualification.json").write_text(json.dumps(result,indent=2)+"\n")
        shutil.copy2(__file__,args.output/Path(__file__).name)
        print(json.dumps(dict(passed=True,asset=args.asset,goal=chosen.tolist(),waypoints=len(route["route"]),failed_candidates=len(failures))))
    except Exception as error:
        (args.output/"failure.json").write_text(json.dumps(dict(passed=False,error=repr(error)),indent=2)+"\n")
        raise
    finally:
        view.close()


if __name__ == "__main__":
    main()
