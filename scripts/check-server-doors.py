"""Time real manual laundry door requests including image delivery over worker pipes."""

import argparse
import importlib.util
import json
import subprocess
import time
from pathlib import Path


def check(output):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("rooms", root / "scripts/check-server-rooms.py")
    rooms = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rooms)
    output.mkdir(parents=True, exist_ok=False)
    with (
        (output / "worker.log").open("wb") as log,
        subprocess.Popen(
            [
                "bash",
                "scripts/open-server-room.sh",
                "--room",
                "laundry",
                "--mode",
                "manual",
                "--seed",
                "3101",
            ],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
        ) as child,
    ):
        try:
            packet, _ = rooms.exchange(child, dict(view="transfer"))
            report = dict(renderer=packet["server_rendering"], trials=[])
            for name in ("washer", "dryer"):
                for opened in (True, False):
                    start = time.monotonic()
                    frames = []
                    for i in range(80):
                        command = dict(action="frame") if i else dict(fixture=name, open=opened)
                        packet, timing = rooms.exchange(child, command)
                        angle = packet["door_deg"] if name == "washer" else packet["fixtures"][name]
                        assert -0.1 <= angle <= 105.1
                        assert not packet["door_latches"][name]["engaged"]
                        frames.append(dict(angle=angle, seconds=time.monotonic() - start, **timing))
                        if name not in packet["fixture_motions"]:
                            break
                    assert "reached its target" in packet["message"], packet["message"]
                    assert angle > 100 if opened else abs(angle) < 1
                    trial = dict(
                        name=name, opened=opened, seconds=frames[-1]["seconds"], frames=frames
                    )
                    report["trials"].append(trial)
                    print(name, opened, len(frames), trial["seconds"], angle, flush=True)
                    (output / "doors.json").write_text(json.dumps(report, indent=2) + "\n")
        finally:
            child.stdin.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    check(parser.parse_args().output)
