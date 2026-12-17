"""Render a seeded room and save visible label metadata and world-space action sites."""

import argparse
import json
from pathlib import Path

import roboassets as ra
import robographics as rg
from PIL import Image

from roboscenario.asset_room import generate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New output directory")
    args = parser.parse_args()
    room = generate(
        71,
        count=4,
        fixtures={"store": ra.reference("drawer")},
        item_kinds=tuple(
            ra.reference(x) for x in ("mug", "milk_carton", "water_bottle", "smartphone")
        ),
    )
    world = room.world()
    world.step({world.key("store.drawer_0", "effort"): 25}, steps=100)
    view = room.visuals(label_resolution=512, wear=0.08, seed=71)
    view.update(world)
    camera = rg.Camera((0.68, -1.85, 1.42), (0.10, -0.45, 0.87))
    frame = rg.Renderer(1440, 720, shadow_size=2048).render(view.scene, camera)
    data = {
        "points_m": {k: v.tolist() for k, v in room.interaction_points(world).items()},
        "print": view.annotations(frame),
    }
    args.output.mkdir(parents=True, exist_ok=False)
    Image.fromarray(frame.rgb).save(args.output / "color.png")
    Image.fromarray(frame.instance.astype("uint16")).save(args.output / "instance.png")
    (args.output / "metadata.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
