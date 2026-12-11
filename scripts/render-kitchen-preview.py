"""Render an observer view of one compiled room without changing policy observations."""

import argparse
import json
from dataclasses import replace
from pathlib import Path


def main():
    import mujoco
    import numpy as np
    import yaml
    from PIL import Image
    from robocasa.models.scenes.scene_registry import get_layout_path
    from robogogogo.workbench.backends import make_environment
    from robogogogo.workbench.contracts import TaskConfig

    from roboscenario.kitchen_tasks import register_tasks

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--group", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--width", type=int, default=1000)
    p.add_argument("--height", type=int, default=680)
    p.add_argument("--azimuth", type=float, default=90)
    p.add_argument("--elevation",type=float,default=-48)
    p.add_argument("--distance",type=float)
    p.add_argument("--target",type=float,nargs=3,metavar=("X","Y","Z"))
    p.add_argument("--cutaway-side", choices=("back", "front", "left", "right"),
                   action="append", default=[])
    args = p.parse_args()
    plan = json.loads(args.plan.read_text())
    group = next(g for g in plan["groups"] if g["id"] == args.group)
    register_tasks()
    config = TaskConfig.from_dict(group["config"])
    config = replace(config, cameras=(),
                     kwargs={k: v for k, v in config.kwargs.items() if k != "camera_vertical_fov_deg"})
    env = make_environment(config)
    try:
        env.reset(plan["suite"]["seeds"][0])
        native = env.env
        model, data = native.sim.model._model, native.sim.data._data
        blueprint = config.kwargs.get("room_blueprint")
        layout = (blueprint["layout"] if blueprint else
                  yaml.safe_load(Path(get_layout_path(int(native.layout_id))).read_text()))
        removed = {
            w["name"] for w in layout["room"]["walls"]
            if w.get("enclosing_wall") or w.get("wall_side", "back") in args.cutaway_side
        }
        attached = {window["name"] for window in layout["room"].get("windows",[])
                    if window.get("attach_to") in removed}
        walls = tuple(name+"_room" for name in removed|attached)
        # Observer-only cutaway, matching the asset viewer's enclosing-wall option.
        for index in range(model.ngeom):
            if model.body(model.geom_bodyid[index]).name.startswith(walls) or (
                model.geom(index).name.startswith(walls)
            ):
                model.geom_rgba[index, 3] = 0.0
        model.vis.global_.offwidth, model.vis.global_.offheight = args.width, args.height
        camera = mujoco.MjvCamera()
        floors = [i for i in range(model.ngeom) if model.geom(i).name.startswith("floor_")
                  and "backing" not in model.geom(i).name]
        if not floors:
            raise ValueError("Cannot frame a room with no named native floor")
        spans = []
        for i in floors:
            matrix = data.geom_xmat[i].reshape(3, 3)
            center = data.geom_xpos[i] + matrix @ model.geom_aabb[i, :3]
            halfsize = np.abs(matrix) @ model.geom_aabb[i, 3:]
            spans.append(np.array([center - halfsize, center + halfsize]))
        spans = np.array(spans)
        low, high = spans[:, 0].min(axis=0), spans[:, 1].max(axis=0)
        camera.lookat[:] = [*((low + high) / 2)[:2], 0.85]
        camera.distance = float(np.max((high - low)[:2])) * 1.42
        if args.target is not None:
            camera.lookat[:] = args.target
        if args.distance is not None:
            if not .3<=args.distance<=40:
                raise ValueError("Use a positive room-scale observer distance")
            camera.distance = args.distance
        camera.azimuth,camera.elevation = args.azimuth,args.elevation
        options = mujoco.MjvOption()
        options.geomgroup[0], options.geomgroup[1] = 0, 1  # hide collision debugging geometry
        with mujoco.Renderer(model, height=args.height, width=args.width) as renderer:
            renderer.update_scene(data, camera=camera, scene_option=options)
            with args.output.open("xb") as stream:
                Image.fromarray(renderer.render()).save(stream, format="PNG")
    finally:
        env.close()


if __name__ == "__main__":
    main()
