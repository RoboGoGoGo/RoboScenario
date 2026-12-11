"""Render archived native cleanup states; these are not recorded camera observations."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(__file__, args.output / "render.py")
    trace = json.loads((args.input / "trace.json").read_text())
    summary = json.loads((args.input / "summary.json").read_text())
    model = mujoco.MjModel.from_xml_path(str(args.input / "model.xml"))
    data = mujoco.MjData(model)
    options = mujoco.MjvOption()
    options.geomgroup[0] = options.geomgroup[3] = 0
    options.sitegroup[:] = 0
    renderer = mujoco.Renderer(model, height=384, width=576)
    rendered = []

    def render(index, camera="play", label=None):
        state = trace[index]
        data.qpos[:] = state["qpos"]
        data.qvel[:] = state["qvel"]
        data.time = state["time_s"]
        mujoco.mj_forward(model, data)
        renderer.update_scene(data, camera=camera, scene_option=options)
        image = Image.fromarray(renderer.render().copy())
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 576, 25), fill="#15242f")
        draw.text(
            (8, 7),
            "Native state replay | " + (label or state["stage"]) + f" | {state['time_s']:.2f}s",
            fill="white",
        )
        rendered.append({"index": index, "time_s": state["time_s"], "label": label})
        return image

    try:
        canvas = Image.new("RGB", (1152, 384 * len(summary["assets"])), "white")
        for row, asset in enumerate(summary["assets"]):
            for column, stage in enumerate(("settle-grasp", "settle-placement")):
                indices = [
                    i
                    for i, state in enumerate(trace)
                    if state["asset"] == asset and state["stage"] == stage
                ]
                if not indices:
                    continue
                index = indices[-1]
                # Follow the archived toy for grasp detail; placement uses a
                # fixed chest view so earlier deposited objects remain visible.
                camera = mujoco.MjvCamera()
                camera.lookat[:] = (
                    trace[index]["position_m"] if column == 0 else [-1.86, 0.50, 0.35]
                )
                camera.distance = 1.1 if column == 0 else 1.7
                camera.azimuth = 135 if column == 0 else 110
                camera.elevation = -25 if column == 0 else -45
                image = render(index, camera, asset + " / " + stage)
                image.save(args.output / f"{asset}-{stage}.png")
                canvas.paste(image, (column * 576, row * 384))
        canvas.save(args.output / "contact-sheet.png")
        frames = [render(int(i)) for i in np.linspace(0, len(trace) - 1, 96, dtype=int)]
        frames[0].save(
            args.output / "cleanup.gif",
            save_all=True,
            append_images=frames[1:],
            duration=180,
            loop=0,
        )
        render(len(trace) - 1, label="final overview").save(args.output / "final.png")
        receipt = dict(
            scope=__doc__,
            task_passed=summary["passed"],
            views=rendered,
            control_feedback=False,
            debug_sites_visible=False,
            mujoco_version=mujoco.__version__,
            input_sha256={
                name: hashlib.sha256((args.input / name).read_bytes()).hexdigest()
                for name in ("model.xml", "summary.json", "trace.json")
            },
        )
        (args.output / "summary.json").write_text(json.dumps(receipt, indent=2) + "\n")
    finally:
        renderer.close()


if __name__ == "__main__":
    main()
