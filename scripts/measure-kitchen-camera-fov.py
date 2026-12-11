"""Compare handle visibility under stock and wide optics on the same native state."""

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path

import mujoco
import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_affordances import AffordanceLabels, project_target
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks


def measure(group, seed, sizes):
    config = TaskConfig.from_dict(group["config"])
    headless = {k: v for k, v in config.kwargs.items() if k != "camera_vertical_fov_deg"}
    adapter = make_environment(replace(config, cameras=(), kwargs=headless))
    try:
        adapter.reset(seed)
        native = adapter.env
        labels = AffordanceLabels(adapter)
        model, state = native.sim.model._model, native.sim.data._data
        point = state.geom_xpos[labels.target_id].copy()
        named = labels.fixture.name + "_door_handle"
        before = hashlib.sha256(state.qpos.tobytes() + state.qvel.tobytes()).hexdigest()
        views = {}
        for camera in config.cameras:
            if "agentview" not in camera:
                continue
            camera_id = model.camera(camera).id
            eye = state.cam_xpos[camera_id]
            delta = point - eye
            distance = np.linalg.norm(delta)
            geom_id = np.full(1, -1, dtype=np.int32)
            hit = mujoco.mj_ray(model, state, eye, delta / distance, None, True, -1, geom_id)
            occluder = model.geom(geom_id[0]).name if geom_id[0] >= 0 else None
            unoccluded = bool(hit < 0 or hit >= distance - 0.013
                              or (occluder and occluder.startswith(named)))
            view = []
            for field in sizes:
                fov = float(config.kwargs.get("camera_vertical_fov_deg", {}).get(
                    camera, model.cam_fovy[camera_id]
                )) if field is None else field
                projection = project_target(
                    point, eye, state.cam_xmat[camera_id].reshape(3, 3), fov, (160, 160)
                )
                view.append({"fov_deg": fov, "profile": "stock" if field is None else f"wide-{field:g}",
                             **projection, "visible": unoccluded and projection["in_frame"]})
            views[camera] = {"occluding_geom": occluder, "unoccluded": unoccluded, "optics": view}
        after = hashlib.sha256(state.qpos.tobytes() + state.qvel.tobytes()).hexdigest()
        if before != after:
            raise ValueError("Optics calculation changed the native state")
        return {"room": group["room"], "seed": seed, "physics_sha256": before, "views": views}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--room", action="append", required=True)
    parser.add_argument("--fov", nargs="+", type=float, default=[65, 75])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not all(30 <= v <= 110 for v in args.fov):
        raise ValueError("Use a supported lens between 30 and 110 degrees")
    plan = json.loads(args.plan.read_text())
    groups = [g for g in plan["groups"] if g["config"]["task"] == STATION_CLOSE_TASK
              and g["room"] in args.room]
    if {g["room"] for g in groups} != set(args.room):
        raise ValueError("Every requested station must be included in the locked plan")
    register_tasks()
    rows = []
    for group in groups:
        for seed in plan["suite"]["seeds"]:
            row = measure(group, seed, [None, *args.fov])
            rows.append(row)
            print(json.dumps(row), flush=True)
    write_json(args.output, {
        "scope": "Same-state calibrated projection and native occlusion, not rendered or solved episodes",
        "plan_sha256": digest(plan), "episodes": rows,
    })


if __name__ == "__main__":
    main()
