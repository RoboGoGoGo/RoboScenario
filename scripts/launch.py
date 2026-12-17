"""Set up only the native packages requested by this checkout command."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path


def interpreter(root, command):
    extra = {
        "workspace": "assets",
        "room": "assets",
        "mobile": "assets",
        "scara": "assets",
        "mobile-camera": "asset-camera",
        "panda": "panda",
        "panda-mug": "panda",
        "panda-drawer": "panda",
        "vla": "panda",
        "python": "panda",
        "curriculum": "usd",
        "test": "dev,assets,panda,images,usd",
        "lint": "dev",
    }.get(command, "")
    cache = root / "runs/launcher"
    name = extra.replace(",", "-") or "physics"
    env = cache / name
    python = env / "bin/python"
    marker = env / ".roboscenario-installed"
    signature = hashlib.sha256(b"launcher-v2")
    signature.update((root / "pyproject.toml").read_bytes())
    signature.update(str(root).encode())
    signature.update(extra.encode())
    if not python.is_file():
        print("Creating a local RoboScenario environment…", file=sys.stderr)
        subprocess.run([sys.executable, "-m", "venv", str(env)], check=True)
    if not marker.is_file() or marker.read_text() != signature.hexdigest():
        profile = f"[{extra}]" if extra else ""
        log = cache / f"install-{name}.log"
        print(f"Installing RoboScenario{profile}. See {log}", file=sys.stderr)
        with log.open("w") as stream:
            # Different pinned Git commits can report the same package version.
            # Refresh the isolated environment when the dependency signature changes.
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


def main():
    root = Path(__file__).resolve().parents[1]
    args = sys.argv[1:]
    command = args[0] if args else ""
    if args[:2] == ["mobile", "camera"]:
        command = "mobile-camera"
    launching = not command or command.startswith("-")
    python = os.environ.get("PYTHON") or interpreter(root, "workspace" if launching else command)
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
