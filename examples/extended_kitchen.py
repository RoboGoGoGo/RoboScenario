"""Add one Extended RoboCasa model to a separate copy of the home kitchen."""

import argparse
import json
from math import pi
from pathlib import Path
from zipfile import ZipFile

import roboassets as ra

from roboscenario.asset_inputs import load_layout
from roboscenario.asset_room import from_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path, help="New ZIP file")
    parser.add_argument("--preview", type=Path, help="Optional camera view as a new PNG file")
    args = parser.parse_args()

    places = load_layout("home_kitchen")
    counter = next(p for p in places if p.name == "cabinet_2")
    model = ra.load("robocasa_lightwheel_wooden_spoon_woodenspoon001")
    spoon = counter.on("cap", "serving_spoon", model, offset=(-0.065, -0.125), yaw=pi / 2)
    ra.save_layout(args.layout, "home_kitchen", (*places, spoon))

    room = from_environment("home_kitchen", archive=args.layout, payload_kg=0.2)
    task = next(t for t in room.tasks if t.name == "lift_serving_spoon")
    print(f"{len(room.places)} placements. The candidate goal is to raise the serving spoon.")
    print(task.name, task.description)
    with ZipFile(args.layout) as archive:
        print(json.dumps(json.loads(archive.read("object-sources.json")), indent=2))

    if args.preview:
        import robographics as rg
        from PIL import Image

        view = room.visuals(light=rg.Light((-0.24, -0.52, 1), spoon.center, 1.8, 3.4))
        camera = rg.Camera((0.515, 1.446, 1.36), (1.151, 2.215, 1.0), fovy=35)
        renderer = rg.Renderer(1920, 1080, shadow_size=2048)
        frame = renderer.render_batch(view.scene, [camera])
        if not (frame.instance[0] == view.labels["serving_spoon.body"]).any():
            raise ValueError("The serving spoon is outside the camera view")
        with args.preview.open("xb") as stream:
            Image.fromarray(frame.rgb[0]).save(stream, format="PNG")


if __name__ == "__main__":
    main()
