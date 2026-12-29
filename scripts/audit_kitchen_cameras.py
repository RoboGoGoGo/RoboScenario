"""Render reset poses and check for holes, occlusion and missing targets in each kitchen."""

import argparse
import json

import numpy as np
import roboassets as ra
from roboassets.kitchen_design import ORDER, plan_seed
from robographics import WorldBatch
from robographics.profiles import resized
from robographics.sensors import SensorRenderer
from robophysics.camera import Pinhole
from robophysics.mounted_sensors import MountedFrames

from roboscenario import tasks
from roboscenario.kitchen.cameras import POLICY_CAMERAS, POLICY_OVERSCAN_PX, room_view
from roboscenario.kitchen.review import front_lens
from roboscenario.kitchen.station import build_station
from roboscenario.sensor_capture import render_views


def audit(renderer, seed, plan=None, action=None):
    action = action or ("put" if seed >= 312 else "lift")
    args = tasks.resolve(action, tasks.shuffle(seed, action)["object"], seed)
    if plan is not None:
        recipe = ra.kitchen_recipe(plan_seed(plan), robot="mobile_panda")
        args.update(room=recipe["template"], design=dict(**recipe["finishes"], recipe=recipe))
    station = build_station(seed, **args)
    base, rig = station.arm.base, station.arm.rig
    q = dict(zip(station.model.joint_names, station.start, strict=True))
    view = ra.Visuals(station.places, label_resolution=0)
    view.set_robot(base.name, rig, q)
    if station.component:
        view.set_joint(station.support, station.component[1].name, station.opening)
    mounts = [m for m in base.asset.sensors if m.name in POLICY_CAMERAS]
    parents = MountedFrames(base.asset, mounts, robot=rig).poses(base.root, q)
    lenses = {}
    for m in mounts:
        camera = Pinhole(m.width, m.height, m.eye_m, m.target_m, up=m.up, fovy=m.fovy_deg)
        cal = camera.calibration(parents[m.name])
        cal["far_clip_m"] = 100.0
        lenses[m.name] = resized(cal, (224, 160))
        lenses[m.name + "_demo"] = resized(cal, (320, 180))
    lenses["room"] = room_view(station.places, (320, 180), items=station.items)
    world = WorldBatch([view.scene])
    front = front_lens(
        base.root, world, world.transforms(), view.labels, station.items, station.places
    )
    lenses["front"] = resized(front, (320, 180))
    policy = {name: lenses.pop(name) for name in POLICY_CAMERAS}
    frames = render_views(renderer, view.scene, policy, POLICY_OVERSCAN_PX)
    frames.update(renderer.render(view.scene, lenses))
    counts = {}
    failures = []
    for name, f in frames.items():
        missing = int(np.count_nonzero(f.instance == 0))
        invalid = int(np.count_nonzero(~np.isfinite(f.depth) | (f.depth <= 0)))
        ids = [
            v
            for k, v in view.labels.items()
            if k == station.item or k.startswith(station.item + ".")
        ]
        visible = int(np.isin(f.instance, ids).sum())
        near = float((f.depth < 0.05).mean())
        counts[name] = dict(
            missing=missing, invalid_depth=invalid, target=visible, near=round(near, 4)
        )
        if (
            missing
            or invalid > f.depth.size * 0.001
            or near > 0.1
            or (name in ("room", "front") and visible == 0)
        ):
            failures.append(name)
    if max(counts[n]["target"] for n in POLICY_CAMERAS) < 8:
        failures.append("policy")
    return dict(
        seed=seed,
        plan=plan,
        kitchen=station.room,
        item=station.item,
        views=counts,
        failures=failures,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seeds", type=int, nargs="+", help="Check actual pickups instead of the plan matrix"
    )
    parser.add_argument(
        "--plans", type=int, nargs="+", help="Limit the matrix to these plan indices"
    )
    parser.add_argument("--task", choices=[t.action for t in tasks.TASKS])
    options = parser.parse_args()
    renderer = SensorRenderer(quality="studio", shadow_size=1024)
    cases = (
        [(s, None) for s in options.seeds]
        if options.seeds
        else [(300 + i, i) for i in options.plans or range(len(ORDER))]
    )
    failed = False
    for seed, plan in cases:
        try:
            row = audit(renderer, seed, plan, options.task)
        except ValueError as e:
            row = dict(seed=seed, plan=plan, failures=[str(e)])
        print(json.dumps(row), flush=True)
        failed |= bool(row["failures"])
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
