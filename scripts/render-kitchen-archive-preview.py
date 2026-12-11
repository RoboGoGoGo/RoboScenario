"""Create a local observer video from an exact native archive and its recorded actions."""

import argparse
import subprocess
from pathlib import Path
from shutil import which

import mujoco
import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_tasks import register_tasks


def viewpoint(env,width,height):
    model,data = env.sim.model._model,env.sim.data._data
    floor = [i for i in range(model.ngeom) if model.geom(i).name.startswith("floor_") and "backing" not in model.geom(i).name]
    if not floor:
        raise ValueError("Observer framing requires a named native floor")
    points = []
    for i in floor:
        frame = data.geom_xmat[i].reshape(3,3)
        center = data.geom_xpos[i]+frame@model.geom_aabb[i,:3]
        extent = np.abs(frame)@model.geom_aabb[i,3:]
        points.extend((center-extent,center+extent))
    low,high = np.min(points,axis=0),np.max(points,axis=0)
    camera = mujoco.MjvCamera()
    camera.lookat[:] = [*((low+high)/2)[:2],.80]
    camera.distance = float(np.max((high-low)[:2]))*1.13
    camera.azimuth,camera.elevation = 103.,-43.
    model.vis.global_.offwidth,model.vis.global_.offheight = width,height
    view = mujoco.MjvOption()
    view.geomgroup[0],view.geomgroup[1] = 0,1
    return model,data,camera,view


def render(archive,output,receipt,*,nth=4,width=900,height=560):
    ep = Episode(archive)
    config = ep.spec.config
    blueprint = config.kwargs.get("room_blueprint")
    if not blueprint or ep.steps<1:
        raise ValueError("Use a nonempty native authored room archive")
    baseline = observation_hash(ep.observation(0))
    adapter = make_environment(config)
    try:
        for _ in range(8):
            if observation_hash(adapter.reset(ep.manifest["seed"]))==baseline:
                break
        else:
            raise ValueError("Native observer replay could not reproduce the recorded public reset")
        env = adapter.env
        for view in config.cameras:
            native_camera = env._observables[view+"_image"]
            native_camera.set_enabled(False)
            native_camera.set_active(False)
        room = blueprint["layout"]["room"]
        invisible = {w["name"] for w in room["walls"] if w.get("enclosing_wall") or w.get("wall_side") in ("front","right")}
        windows = {w["name"] for w in room.get("windows",[]) if w.get("attach_to") in invisible}
        names = tuple(name+"_room" for name in invisible|windows)
        model,data,camera,view = viewpoint(env,width,height)
        for i in range(model.ngeom):
            if model.geom(i).name.startswith(names) or model.body(model.geom_bodyid[i]).name.startswith(names):
                model.geom_rgba[i,3] = 0
        temporary = output.with_suffix(".partial.mp4")
        if output.exists() or temporary.exists():
            raise FileExistsError("Choose a fresh native observer video path")
        binary = which("ffmpeg")
        if binary is None:
            from imageio_ffmpeg import get_ffmpeg_exe

            binary = get_ffmpeg_exe()
        args = [binary,"-hide_banner","-loglevel","error","-nostdin","-n","-f","rawvideo","-pix_fmt","rgb24",
                "-s",f"{width}x{height}","-r",str(config.control_hz),"-i","pipe:0","-an","-c:v","libx264",
                "-threads","2","-pix_fmt","yuv420p","-movflags","+faststart",str(temporary)]
        frames = 0
        with subprocess.Popen(args,stdin=subprocess.PIPE) as encoder, mujoco.Renderer(model,width=width,height=height) as draw:
            for tick in range(ep.steps+1):
                if tick:
                    env.step(ep.data["action"][tick-1])
                if tick%nth==0 or tick==ep.steps:
                    draw.update_scene(data,camera=camera,scene_option=view)
                    encoder.stdin.write(draw.render().tobytes())
                    frames += 1
            encoder.stdin.close()
            if encoder.wait()!=0:
                raise RuntimeError("Native observer video encoder failed")
        observed = bool(env._check_success())
        if observed is not ep.summary()["success"]:
            raise ValueError("Observer replay did not reproduce the archived native score")
        temporary.rename(output)
        write_json(receipt,{"archive_sha256":file_hash(archive),"observer_mp4_sha256":file_hash(output),
                           "original_public_start_sha256":baseline,"native_success":observed,"steps":ep.steps,
                           "video_frames":frames,"native_ticks_per_video_frame":nth,"fps":config.control_hz,
                           "source_resolution":list(config.camera_size),"observer_resolution":[width,height],
                           "scope":"Native physics replay of recorded actions; observer camera and cutaway only"})
    finally:
        adapter.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--every",type=int,default=4)
    args = p.parse_args()
    if not 1<=args.every<=10:
        p.error("Use one through ten native ticks per video frame")
    register_tasks()
    render(args.archive,args.output,args.receipt,nth=args.every)


if __name__=="__main__":
    main()
