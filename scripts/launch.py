"""Set up only the native packages requested by this checkout command."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def interpreter(root, command):
    extra = {
        "workspace": "asset-camera",
        "check-workspace": "asset-camera",
        "room": "assets",
        "mobile": "assets",
        "sensors": "asset-camera",
        "sensor-inventory": "assets",
        "scara": "assets",
        "kitchen": "assets",
        "kitchen-camera": "asset-camera",
        "mobile-camera": "asset-camera",
        "task": "assets",
        "tasks": "assets",
        "python": "asset-camera",
        "curriculum": "usd",
        "test": "dev,assets,images,usd",
        "lint": "dev",
    }.get(command, "")
    cache = root / "runs/launcher"
    name = extra.replace(",", "-") or "physics"
    signature = hashlib.sha256(b"launcher-v2")
    signature.update((root / "pyproject.toml").read_bytes())
    signature.update(str(root).encode())
    signature.update(extra.encode())
    # Older simulator/asset combinations can be required for exact replay.
    # Keep the original environment usable and isolate subsequent pin changes.
    legacy = cache / name / ".roboscenario-installed"
    if legacy.is_file() and legacy.read_text() != signature.hexdigest():
        name += "-" + signature.hexdigest()[:12]
    env = cache / name
    python = env / "bin/python"
    marker = env / ".roboscenario-installed"
    if not python.is_file():
        print("Creating a local RoboScenario environment…", file=sys.stderr)
        subprocess.run([sys.executable, "-m", "venv", str(env)], check=True)
    if not marker.is_file() or marker.read_text() != signature.hexdigest():
        profile = f"[{extra}]" if extra else ""
        log = cache / f"install-{name}.log"
        print(f"Installing RoboScenario{profile}. See {log}", file=sys.stderr)
        with log.open("w") as stream:
            # Different pinned Git commits can report the same package version.
            # Refresh an incomplete installation even if package versions match.
            result = subprocess.run(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--force-reinstall",
                    "--editable",
                    str(root) + profile,
                ],
                stdout=stream,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PIP_CACHE_DIR": str(cache / "pip-cache")},
            )
        if result.returncode:
            sys.exit(f"{log.read_text()[-4000:]}\nRoboScenario setup failed. See {log}")
        marker.write_text(signature.hexdigest())
    return str(python)


def sensor_profile(args):
    """Keep CPU-only scanning independent of the optional graphics build."""
    if args[:1] == ["list"]:
        return "sensor-inventory"
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--select", nargs="+")
    parser.add_argument("--profile", default="policy")
    parser.add_argument("--room-camera", action="store_true")
    options, _ = parser.parse_known_args(args)
    if options.profile == "policy" and options.select == ["lidar"] and not options.room_camera:
        return "sensor-inventory"
    if args[:1] == ["verify"] and len(args) >= 3:
        try:
            doc = json.loads((Path(args[2]) / "manifest.json").read_bytes())
            if all(not t["offsets_m"] and "trajectory_sha256" not in t for t in doc["trials"]):
                return "sensor-inventory"
        except (OSError, ValueError, KeyError, TypeError):
            pass  # The command reports invalid inputs.
    return "sensors"


def main():
    root = Path(__file__).resolve().parents[1]
    args = sys.argv[1:]
    command = args[0] if args else ""
    if args[:2] in (["kitchen", "capture"], ["kitchen", "batch"], ["kitchen", "hd"]):
        command = "kitchen-camera"
    if args[:2] == ["mobile", "camera"]:
        command = "mobile-camera"
    if command == "sensors":
        command = sensor_profile(args[1:])
    launching = not command or command.startswith("-")
    python = os.environ.get("PYTHON") or interpreter(root, "workspace" if launching else command)
    if command == "check-workspace":
        script = root / "scripts/check_workspace.py"
        os.execvp(python, [python, str(script), *args[1:]])
    if command == "python":
        os.execvp(python, [python, *args[1:]])
    if command in ("test", "lint"):
        os.chdir(root)
        if command == "test":
            os.execvp(python, [python, "-m", "pytest", "-q", *args[1:]])
        paths = ["src", "tests", "scripts"]
        subprocess.run([python, "-m", "ruff", "check", *paths], check=True)
        os.execvp(python, [python, "-m", "ruff", "format", "--check", *paths])
    if launching:
        args = ["--checkout", str(root), *args]
    os.execvp(python, [python, "-m", "roboscenario", *args])


if __name__ == "__main__":
    main()
