"""Render large native appearance sets while reusing the same physical room state."""

import argparse
import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import mujoco
import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.robocasa_appearance import surface_pixels

from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_tasks import register_tasks

VIEWS = ("robot0_agentview_left","robot0_agentview_right")


def normalized(group):
    config = deepcopy(group["config"])
    blueprint = config["kwargs"]["room_blueprint"]
    appearance = blueprint.pop("appearance")
    identity = blueprint.pop("appearance_sha256")
    if identity!=digest(appearance):
        raise ValueError("An original palette changed after suite compilation")
    return config,appearance,identity


def make(group,seed):
    config = TaskConfig.from_dict(group["config"])
    env = make_environment(replace(config,cameras=()))
    try:
        env.reset(seed)
    except BaseException:
        env.close()
        raise
    return env


def images(renderer,data,option):
    output = []
    for camera in VIEWS:
        renderer.update_scene(data,camera=camera,scene_option=option)
        output.append(renderer.render().copy())
    return np.stack(output)


def render_rooms(groups,seed,size,output,*,verify=False):
    source, first, _ = normalized(groups[0])
    rows = [normalized(group) for group in groups]
    if any(style[0]!=source for style in rows) or len({style[2] for style in rows})!=len(rows):
        raise ValueError("Palette variants must have distinct palettes and identical room geometry")
    env = make(groups[0],seed)
    try:
        model,data = env.env.sim.model._model,env.env.sim.data._data
        start = data.qpos.copy(),data.qvel.copy()
        layout, _ = source["kwargs"]["layout_and_style_ids"][0]
        model.vis.global_.offwidth = model.vis.global_.offheight = size
        option = mujoco.MjvOption()
        option.geomgroup[0],option.geomgroup[1] = 0,1
        check = {}
        for role,material in first.items():
            mesh = model.texture(f"rs_surface_{role}_png").id
            mat = model.material(f"rs_surface_{role}").id
            width,height,channels = model.tex_width[mesh],model.tex_height[mesh],model.tex_nchannel[mesh]
            pixels = surface_pixels(material)
            if (height,width,channels)!=pixels.shape:
                raise ValueError("Native palette texture shape no longer matches the original definition")
            beginning = model.tex_adr[mesh]
            window = slice(beginning,beginning+pixels.size)
            flip = not np.array_equal(model.tex_data[window],pixels.ravel())
            if flip and not np.array_equal(model.tex_data[window],pixels[::-1].ravel()):
                raise ValueError("Could not reproduce native PNG texture packing on the render path")
            check[role] = mesh,mat,window,flip
        rendered, fingerprints = [],[]
        with mujoco.Renderer(model,height=size,width=size) as renderer:
            renderer.update_scene(data,camera=VIEWS[0],scene_option=option)
            for _,appearance,_ in rows:
                for role,material in appearance.items():
                    mesh,mat,window,flip = check[role]
                    pixels = surface_pixels(material)
                    model.tex_data[window] = (pixels[::-1] if flip else pixels).ravel()
                    model.mat_specular[mat] = .25 if material["pattern"]=="stone" else .12
                    mujoco.mjr_uploadTexture(model,renderer._mjr_context,mesh)
                frame = images(renderer,data,option)
                fingerprints.append(hashlib.sha256(frame.tobytes()).hexdigest())
                rendered.append(frame)
                if not np.array_equal(data.qpos,start[0]) or not np.array_equal(data.qvel,start[1]):
                    raise ValueError("A rendering change affected the physical scene")
        if len(set(fingerprints))!=len(rows):
            raise ValueError("Two declared palettes did not produce distinguishable native images")
        if verify and len(rows)>1:
            alternate = make(groups[-1],seed)
            try:
                m,d = alternate.env.sim.model._model,alternate.env.sim.data._data
                if not np.array_equal(d.qpos,start[0]) or not np.array_equal(d.qvel,start[1]):
                    raise ValueError("Separate native compilation did not reach the identical pose")
                m.vis.global_.offwidth = m.vis.global_.offheight = size
                with mujoco.Renderer(m,height=size,width=size) as renderer:
                    independently_loaded = images(renderer,d,option)
                if not np.array_equal(independently_loaded,rendered[-1]):
                    raise ValueError("Shared renderer differs from independently loaded native palette pixels")
            finally:
                alternate.close()
        archive = output/f"layout-{layout:02d}.npz"
        with archive.open("xb") as stream:
            np.savez_compressed(stream,rgb=np.stack(rendered),view_names=VIEWS,
                                ids=[g["id"] for g in groups],appearance_sha256=[r[2] for r in rows])
        return {"layout":layout,"seed":seed,"rendered":len(rendered),"archive":archive.name,
                "archive_sha256":file_hash(archive),"image_sha256s":fingerprints,"independent_render_confirmed":verify}
    finally:
        env.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--size",type=int,default=96)
    p.add_argument("--layout",type=int,action="append",default=[])
    args = p.parse_args()
    if not 48 <= args.size <= 256:
        raise ValueError("Choose a bounded supervised render size")
    plan = json.loads(args.plan.read_text())
    groups = {}
    for group in plan["groups"]:
        layout = group["config"]["kwargs"]["layout_and_style_ids"][0][0]
        if not args.layout or layout in args.layout:
            groups.setdefault(layout,[]).append(group)
    if not groups or len(plan["suite"]["seeds"])!=1:
        raise ValueError("Choose a locked appearance matrix with one rendered reset seed")
    register_tasks()
    args.output.mkdir(parents=True,exist_ok=False)
    receipts = []
    for i,layout in enumerate(sorted(groups)):
        try:
            row = render_rooms(groups[layout],plan["suite"]["seeds"][0],args.size,args.output,verify=i==0)
        except (RuntimeError,ValueError,KeyError) as error:
            row = {"layout":layout,"rendered":0,"error":f"{type(error).__name__}: {error}"}
        receipts.append(row)
        print(json.dumps({k:v for k,v in row.items() if k!="image_sha256s"}),flush=True)
    write_json(args.output/"summary.json",{"scope":"Native fixed-state appearance renders, not task execution",
        "plan_sha256":digest(plan),"planned":sum(map(len,groups.values())),"rendered":sum(r["rendered"] for r in receipts),
        "errors":sum("error" in r for r in receipts),"scene_rows":receipts})
    return int(any("error" in row for row in receipts))


if __name__ == "__main__":
    raise SystemExit(main())
