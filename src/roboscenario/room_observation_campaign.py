"""Run all three room inspections with their separate, existing native runtimes."""

import argparse
import html
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOMS = ("living-room", "bedroom", "laundry")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--height", type=int, default=192)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--denoise", action="store_true")
    parser.add_argument(
        "--illumination", choices=("daylight", "overcast", "evening"), default="daylight"
    )
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    output = args.output.expanduser().resolve()
    if output.exists():
        parser.error("Choose a new campaign directory to preserve earlier evidence")
    output.mkdir(parents=True)
    results = []
    for room in ROOMS:
        command = [
            "bash",
            str(root / "scripts/capture-room-observations.sh"),
            room,
            "--output",
            str(output / room),
            "--width",
            str(args.width),
            "--height",
            str(args.height),
            "--samples",
            str(args.samples),
            "--illumination",
            args.illumination,
        ]
        if args.denoise:
            command.append("--denoise")
        print(f"Sampling {room} with its native runtime…", flush=True)
        started = time.monotonic()
        # A per-room override must not leak into a different room's engine.
        environment = {
            key: value for key, value in os.environ.items() if key != "ROBOSCENARIO_NATIVE_PYTHON"
        }
        with (output / f"{room}.log").open("w") as log:
            try:
                process = subprocess.run(
                    command, stdout=log, stderr=subprocess.STDOUT, env=environment, timeout=7200
                )
                passed = process.returncode == 0
                error = None if passed else f"Native room process exited {process.returncode}"
            except subprocess.TimeoutExpired:
                passed, error = False, "Native room exceeded the two-hour limit"
        results.append(
            dict(room=room, passed=passed, error=error, wall_seconds=time.monotonic() - started)
        )
        (output / "campaign.json").write_text(
            json.dumps(
                dict(
                    schema="roboscenario-room-observation-campaign-v1",
                    rooms=results,
                    completed=len(results) == len(ROOMS),
                    passed=all(row["passed"] for row in results),
                    real_world_transfer_qualified=False,
                ),
                indent=2,
            )
            + "\n"
        )
        print(f"{room}: {'complete' if passed else error}", flush=True)
    cards = []
    for row in results:
        room = row["room"]
        title = html.escape(room.replace("-", " ").title())
        if row["passed"]:
            cards.append(
                f'<article><a href="{room}/index.html"><h2>{title}</h2>'
                f'<img src="{room}/overview/rgb.png" alt="{title}"></a>'
                "<p>RGB · depth · normals · object IDs · calibration · point clouds</p></article>"
            )
        else:
            cards.append(
                f"<article><h2>{title}</h2><p>Inspection failed. "
                f'<a href="{room}.log">Read the retained log</a>.</p></article>'
            )
    (output / "index.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>RoboScenario room observations</title>
      <style>body{font:16px system-ui;background:#f5f3ee;color:#26382e;margin:30px auto;padding:20px;max-width:1400px}
      main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:20px}
      article{padding:20px;background:white;border-radius:12px}img{width:100%}a{color:#31664a}p{line-height:1.6}</style>
      <h1>Three rooms, one observation pipeline</h1><p>Inspect synchronized native RGB and metric geometry.
      Each room retains its existing physics engine, objects and mechanisms.</p><main>"""
        + "".join(cards)
        + '</main><p><a href="campaign.json">Campaign record</a></p>'
        "<p>Authored simulated rooms. Real-room reconstruction and physical transfer remain unqualified.</p></html>"
    )
    print(json.dumps(dict(output=str(output), passed=all(row["passed"] for row in results))))
    return 0 if all(row["passed"] for row in results) else 1


if __name__ == "__main__":
    sys.exit(main())
