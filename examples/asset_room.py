"""Render a seeded room or list its physical tasks."""

import argparse
from pathlib import Path

from roboscenario.asset_room import generate


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=12)
    p.add_argument("--output", type=Path)
    p.add_argument("--open", action="store_true")
    args = p.parse_args()
    room = generate(args.seed)
    world = room.world(iterations=16)
    if args.open:
        world.step(
            {world.key("bank.drawer_1", "effort"): 20, world.key("store.door", "effort"): 6},
            steps=140,
        )
    for task in room.tasks:
        print(task.name, task.success(world), task.description)
    if args.output:
        import robographics as rg
        from PIL import Image

        v = room.visuals()
        v.update(world)
        cam = rg.Camera((0.08, -1.94, 1.69), (0, 0.97, 0.81), fovy=57)
        r = rg.Renderer(2400, 1440, shadow_size=2048)
        rgb = r.rgb(v.scene, cam)
        with args.output.open("xb") as stream:
            Image.fromarray(rgb).resize((1200, 720), Image.Resampling.LANCZOS).save(
                stream, format="PNG"
            )


if __name__ == "__main__":
    main()
