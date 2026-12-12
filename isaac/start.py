"""Kit startup script for the three RoboScenario USD rooms."""

import asyncio
import os
from pathlib import Path

import omni.kit.app
import omni.timeline
import omni.ui as ui
import omni.usd
from omni.kit.viewport.utility import get_active_viewport
from pxr import PhysxSchema, Usd, UsdGeom, UsdPhysics

ROOMS = ("living-room", "bedroom", "laundry")
FOLDER = Path(os.environ["ROOMS_ROOT"])
app = omni.kit.app.get_app()
timeline = omni.timeline.get_timeline_interface()
context = omni.usd.get_context()


def choose_camera(path):
    viewport = get_active_viewport()
    if viewport:
        viewport.camera_path = str(path)


def drive_slider(label, drive, low, high):
    with ui.HStack(height=24):
        ui.Label(label, width=180)
        slider = ui.FloatSlider(min=float(low), max=float(high))
        target = drive.GetTargetPositionAttr()
        slider.model.set_value(float(target.Get()))
        slider.model.add_value_changed_fn(lambda model: target.Set(model.as_float))


def panel(stage, name):
    window = ui.Window("RoboScenario", width=420, height=520)
    with window.frame:
        with ui.ScrollingFrame():
            with ui.VStack(spacing=4, height=0):
                ui.Label(name.replace("-", " ").title(), height=28)
                for suffix in ("", "-robot"):
                    with ui.HStack(height=26):
                        for room in ROOMS:
                            label = room.replace("-room", "").title() + (
                                " + rover" if suffix else ""
                            )
                            ui.Button(label, clicked_fn=lambda key=room + suffix: switch(key))
                with ui.HStack(height=26):
                    ui.Button("Play", clicked_fn=timeline.play)
                    ui.Button("Pause", clicked_fn=timeline.pause)
                    ui.Button("Reload", clicked_fn=lambda: switch(name))
                ui.Label("Cameras", height=24)
                for prim in stage.Traverse():
                    if prim.IsA(UsdGeom.Camera):
                        ui.Button(
                            prim.GetName(),
                            height=22,
                            clicked_fn=lambda path=prim.GetPath(): choose_camera(path),
                        )
                ui.Label("Joint targets  ·  degrees or metres", height=26)
                for prim in stage.GetPrimAtPath("/World/Joints").GetChildren():
                    if prim.GetName() == "MobileBase":
                        for axis, maximum in (("transX", 2), ("transY", 2), ("rotZ", 175)):
                            drive_slider(
                                "Base " + axis,
                                UsdPhysics.DriveAPI.Get(prim, axis),
                                -maximum,
                                maximum,
                            )
                        continue
                    axis = "angular" if prim.IsA(UsdPhysics.RevoluteJoint) else "linear"
                    drive = UsdPhysics.DriveAPI.Get(prim, axis)
                    if not drive:
                        continue
                    lo = prim.GetAttribute("physics:lowerLimit").Get()
                    hi = prim.GetAttribute("physics:upperLimit").Get()
                    drive_slider(prim.GetDisplayName().replace("_", " "), drive, lo, hi)
    return window


async def load(name):
    timeline.stop()
    await app.next_update_async()
    ok, why = await context.open_stage_async(str(FOLDER / name / "room.usdc"))
    if not ok:
        raise RuntimeError(why)
    stage = context.get_stage()
    stage.SetEditTarget(Usd.EditTarget(stage.GetSessionLayer()))
    physics = PhysxSchema.PhysxSceneAPI.Apply(stage.GetPrimAtPath("/World/Physics"))
    physics.CreateEnableGPUDynamicsAttr().Set(True)
    physics.CreateBroadphaseTypeAttr().Set("GPU")
    physics.CreateTimeStepsPerSecondAttr().Set(120)
    await app.next_update_async()
    choose_camera("/World/Cameras/overview")
    old = getattr(omni.usd, "_roboscenario_panel", None)
    if old:
        old.destroy()
    omni.usd._roboscenario_panel = panel(stage, name)
    timeline.play()
    print(f"RoboScenario opened {name}", flush=True)


def switch(name):
    task = getattr(omni.usd, "_roboscenario_task", None)
    if task is None or task.done():
        omni.usd._roboscenario_task = asyncio.ensure_future(load(name))
        omni.usd._roboscenario_task.add_done_callback(lambda future: future.result())


switch(os.environ["ROOM_NAME"])
