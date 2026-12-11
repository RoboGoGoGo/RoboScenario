"""Private native bedroom material worker. Not registered as a current room."""

import argparse
import json
import sys
from pathlib import Path

from .bedroom_textiles import BedroomTextiles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("interact", "render"), required=True)
    parser.add_argument("--seed", type=int, default=5101)
    parser.add_argument("--layout", choices=("rover-cad-dresser",), default="rover-cad-dresser")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        room = BedroomTextiles(args.seed)
    except (ValueError, OSError) as error:
        if args.mode == "interact":
            print(json.dumps(dict(unavailable=str(error))), flush=True)
            raise SystemExit(2)
        raise
    try:
        if args.mode == "interact":
            for line in sys.stdin:
                try:
                    value = room.command(json.loads(line))
                except (ValueError, KeyError, TypeError) as error:
                    value = dict(error=str(error))
                print(json.dumps(value, allow_nan=False), flush=True)
        else:
            from PIL import Image

            if args.output is None:
                parser.error("--output is required")
            args.output.mkdir(parents=True, exist_ok=False)
            for view in room.spec["views"]:
                room.view, room.orbit = view, None
                Image.fromarray(room.image()).save(args.output / (view + ".png"))
            (args.output / "summary.json").write_text(
                json.dumps(
                    dict(
                        candidate=True,
                        scene_identity=room.scene_identity,
                        model_sha256=room.identity,
                        recording=False,
                    ),
                    indent=2,
                )
                + "\n"
            )
    finally:
        room.close()


if __name__ == "__main__":
    main()
