import argparse
import json
import math
import runpy
import threading
from pathlib import Path
from types import SimpleNamespace

import mujoco
import numpy as np

from roboscenario.household_live import HouseholdRobotView
from roboscenario.household_mobile_navigation import (
    PoseChecker,
    base_action,
    plan_base_route,
    wrap_angle,
)
from roboscenario.mesh_live_grasp import MeshLiveGrasp
from roboscenario.native_mesh_grasp import NativeMeshGrasp

parser = argparse.ArgumentParser(
    description="Native collision-checked rover drive, scanned toy hold/release and matched open-jaw control; no recording."
)
parser.add_argument("--asset", choices=("robot-toy", "teddy"), default="robot-toy")
parser.add_argument("--source-pillows", action="store_true")
args = parser.parse_args()
mod = runpy.run_path(str(Path(__file__).with_name("check-scanned-rover-grasp.py")))


class View(SimpleNamespace):
    step_controls = HouseholdRobotView.step_controls


def make():
    e = mod["make_scene"]("toy-car", 4101, source_pillows=args.source_pillows)
    r = e.robots[0]
    r.composite_controller.part_controllers["right"].input_type = "delta"
    m, d = e.sim.model._model, e.sim.data._data
    joints = [m.joint(n).id for n in r.robot_model.joints]
    return View(
        env=e,
        robot=r,
        model=m,
        data=d,
        qids=m.jnt_qposadr[joints],
        lock=threading.RLock(),
        stop_event=threading.Event(),
        invalid=False,
        grip=-1.0,
    )


v = make()
refs = []
initial = {k: getattr(v.data, k).copy() for k in ("qpos", "qvel", "ctrl")}
body = v.model.body(args.asset).id
original = v.step_controls


def step(goal, grip, base, **kw):
    refs.append((np.asarray(goal).copy(), grip, np.asarray(base).copy(), dict(kw)))
    return original(goal, grip, base, **kw)


v.step_controls = step
try:
    for _ in range(40):
        v.step_controls(v.data.qpos[v.qids].copy(), -1, (0, 0, 0))
    baseline = float(v.data.xipos[body, 2])
    checker = PoseChecker(v.env, attached=False)
    failures = []
    route = None
    for distance in (0.46, 0.52, 0.58, 0.64, 0.70):
        for yaw in (
            math.pi / 4,
            math.pi / 2,
            0.0,
            math.pi,
            -math.pi / 2,
            -math.pi / 4,
            3 * math.pi / 4,
        ):
            target = v.data.xpos[body, :2] - distance * np.array([math.cos(yaw), math.sin(yaw)])
            goal = np.r_[target, yaw]
            if not checker.valid(goal):
                failures.append(checker.last_blocked)
                continue
            mujoco.mj_forward(checker.model, checker.data)
            scratch = SimpleNamespace(
                sim=SimpleNamespace(
                    model=SimpleNamespace(_model=checker.model),
                    data=SimpleNamespace(_data=checker.data),
                ),
                robots=v.env.robots,
            )
            try:
                NativeMeshGrasp(scratch, target=args.asset).plan()
                route = plan_base_route(v.env, goal, attached=False, max_expansions=1500)["route"][
                    1:
                ]
            except Exception as ex:
                failures.append({"pose": goal.tolist(), "error": str(ex)})
                continue
            break
        if route is not None:
            break
    print(json.dumps({"stance_failures": failures, "recording": False}), flush=True)
    assert route is not None, "No checked reachable source stance"
    hold = v.data.qpos[v.qids].copy()
    base_site = v.env.household.base_site
    print(json.dumps({"stage": "route", "route": route, "recording": False}), flush=True)
    for waypoint in route:
        for tick in range(1600):
            v.step_controls(hold, -1, base_action(v.env, waypoint), absolute=True)
            rot = v.data.site_xmat[base_site].reshape(3, 3)
            heading = math.atan2(rot[1, 0], rot[0, 0])
            if (
                np.linalg.norm(np.asarray(waypoint[:2]) - v.data.site_xpos[base_site, :2]) < 0.006
                and abs(wrap_angle(waypoint[2] - heading)) < 0.008
            ):
                break
        else:
            raise RuntimeError("Native route tracking timed out")
    for _ in range(20):
        v.step_controls(hold, -1, (0, 0, 0), absolute=True)
    print(
        json.dumps(
            {"stage": "arrived", "base": v.data.site_xpos[base_site].tolist(), "recording": False}
        ),
        flush=True,
    )
    v.grasp_action = g = MeshLiveGrasp(v, args.asset)
    g.thread.start()
    g.thread.join(180)
    assert not g.thread.is_alive() and g.status == "running", g.message
    for tick in range(1500):
        g.tick(v)
        if not g.busy:
            break
    assert g.status == "complete", g.describe(v)
    print(json.dumps({**g.describe(v), "stage": "held", "recording": False}), flush=True)
    held = g.describe(v)["lift_m"]
    for _ in range(80):
        v.step_controls(v.data.qpos[v.qids].copy(), -1, (0, 0, 0))
    evidence = g.describe(v)
    assert (
        not evidence["grasped"]
        and evidence["externally_supported"]
        and evidence["lift_m"] < held - 0.15
    ), evidence
    print(json.dumps({**evidence, "stage": "released", "recording": False}), flush=True)
finally:
    v.env.close()
v = make()
try:
    for k, a in initial.items():
        np.testing.assert_array_equal(a, getattr(v.data, k))
    peak = -np.inf
    for q, grip, base, kw in refs:
        v.step_controls(q, -1, base, **kw)
        peak = max(peak, float(v.data.xipos[v.model.body(args.asset).id, 2]) - baseline)
    assert peak < 0.06, peak
    print(
        json.dumps(
            {
                "passed": True,
                "open_control_peak_lift_m": peak,
                "exact_initial_state_match": True,
                "recording": False,
            }
        ),
        flush=True,
    )
finally:
    v.env.close()
