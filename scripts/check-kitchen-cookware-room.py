"""Put an original procedural vessel on a real authored kitchen work surface."""

import argparse
import json
from pathlib import Path
from xml.etree.ElementTree import fromstring, tostring

import mujoco
import numpy as np
from robocasa.models.scenes import KitchenArena
from robosuite.models.tasks import ManipulationTask

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_cookware import PRESETS, append_vessel, vessel_scene


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--room", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    plan = json.loads(args.plan.read_text())
    configured = next(row for row in plan["suite"]["training_rooms"] + plan["suite"]["evaluation_rooms"]
                      if row["name"] == args.room)
    station = configured["prep_stations"][0]["name"]
    worktop = f"worktop_{station}_top"
    blueprint = plan["rooms"][args.room]["room_blueprint"]
    if digest(blueprint["layout"]) != blueprint["sha256"]:
        raise ValueError("Room blueprint changed")
    arena = KitchenArena(layout_id=blueprint["layout"], style_id=configured["style"],
                         rng=np.random.default_rng(71))
    task = ManipulationTask(mujoco_arena=arena, mujoco_robots=[],
                            mujoco_objects=[row["model"] for row in arena.get_fixture_cfgs()])
    kitchen = task.get_xml()
    model = mujoco.MjModel.from_xml_string(kitchen)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    counter = [i for i in range(model.ngeom) if model.geom(i).name.startswith(worktop)
               and model.geom_contype[i] and model.geom_type[i] == mujoco.mjtGeom.mjGEOM_BOX]
    if not counter:
        raise ValueError("Could not find the physical work surface in the compiled room")
    anchor = max(counter, key=lambda i: model.geom_size[i, 0] * model.geom_size[i, 1])
    surface = data.geom_xpos[anchor].copy()
    surface[2] += np.abs(data.geom_xmat[anchor].reshape(3, 3)[2]) @ model.geom_size[anchor]
    spec = PRESETS[0]
    source, files = vessel_scene(spec, with_payload=False)
    root = fromstring(kitchen)
    for asset in fromstring(source).find("asset"):
        root.find("asset").append(asset)
    append_vessel(root.find("worldbody"), spec, position=surface + [0.0, 0.0, 0.055], collision_group=0)
    model = mujoco.MjModel.from_xml_string(tostring(root, encoding="unicode"), files)
    data = mujoco.MjData(model)
    for _ in range(1500):
        mujoco.mj_step(model, data)
    vessel = model.body(spec.name).id
    final = data.xpos[vessel].copy()
    supports = sorted({model.geom(g).name for contact in data.contact[:data.ncon]
                       for g, other in ((contact.geom1, contact.geom2), (contact.geom2, contact.geom1))
                       if model.geom_bodyid[other] == vessel and model.geom(g).name.startswith(worktop)})
    passed = bool(supports and np.linalg.norm(final - surface) < 0.021 and data.xmat[vessel, -1] > 0.994)
    args.output.mkdir(parents=True, exist_ok=False)
    row = {"room": args.room, "authored_object": spec.name, "surface_xyz_m": surface.tolist(),
           "settled_object_xyz_m": final.tolist(), "supporting_contact_geoms": supports, "passed": passed}
    write_json(args.output / "summary.json", {"scope": "Actual native scene and cookware contact, not robot manipulation", **row})
    from PIL import Image

    camera = mujoco.MjvCamera()
    camera.lookat[:] = surface + [0.0, 0.0, 0.035]
    camera.distance, camera.azimuth, camera.elevation = 0.96, 96, -29
    options = mujoco.MjvOption()
    options.geomgroup[0], options.geomgroup[3] = 0, 0
    model.vis.global_.offwidth, model.vis.global_.offheight = 760, 540
    with mujoco.Renderer(model, height=540, width=760) as renderer:
        renderer.update_scene(data, camera=camera, scene_option=options)
        with (args.output / "native-worktop.png").open("xb") as stream:
            Image.fromarray(renderer.render()).save(stream, format="PNG")
    print(json.dumps(row, indent=2))
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
