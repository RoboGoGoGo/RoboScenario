"""Build matching native camera previews for bedroom and living room."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from roboscenario.domestic_model import ROOMS, build  # noqa: E402
from roboscenario.room_detail import detailed_room_xml  # noqa: E402
from roboscenario.source_pillow_detail import source_pillow_profile_available  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rooms", nargs="*", choices=tuple(ROOMS))
    args = parser.parse_args()
    for kind in args.rooms or ROOMS:
        xml, _ = build(kind)
        xml = detailed_room_xml(
            xml, kind, source_pillows=kind == "living-room" and source_pillow_profile_available()
        )
        identity = hashlib.sha256(xml.encode()).hexdigest()
        output = root / "runs" / f"{kind}-preview-{identity[:16]}"
        if not output.exists():
            subprocess.run(
                [
                    "bash",
                    str(root / "scripts" / f"open-{kind}.sh"),
                    "render",
                    "--output",
                    str(output),
                ],
                cwd=root,
                check=True,
            )
        receipt = json.loads((output / "summary.json").read_text())
        if receipt.get("model_sha256") != identity or not all(
            (output / f"{v}.png").is_file() for v in ROOMS[kind]["views"]
        ):
            raise ValueError(f"Incomplete or stale preview at {output}")
        print(output, flush=True)


if __name__ == "__main__":
    main()
