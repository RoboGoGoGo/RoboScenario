"""Set up only the native packages requested by this checkout command."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


def local_requirements(root, extra, work, log, *, assets_revision=None):
    """Use only committed package files from siblings containing the requested pin."""
    sources = {
        "roboassets": ["src"],
        "robophysics": ["robophysics", "LICENSE-robosuite.txt"],
        "robographics": ["Cargo.toml", "Cargo.lock", "python", "src"],
    }
    if not any((root.parent / name / ".git").exists() for name in sources):
        return None
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    requirements = list(project["dependencies"])
    for group in filter(None, extra.split(",")):
        requirements.extend(project["optional-dependencies"][group])
    local = False
    for i, req in enumerate(requirements):
        match = re.fullmatch(
            r"(roboassets|robophysics|robographics)(\[.*?\])? @ "
            r"git\+https://github\.com/RoboGoGoGo/(?i:\1)\.git@([0-9a-f]{40})",
            req,
        )
        if not match:
            continue
        package, extras, revision = match.groups()
        if package == "roboassets" and assets_revision:
            revision = assets_revision
            requirements[i] = req.rsplit("@", 1)[0] + "@" + revision
        sibling = root.parent / package
        if not (sibling / ".git").exists():
            continue
        archive = work / f"{package}-{revision}.tar.gz"
        result = subprocess.run(
            [
                "git",
                "-C",
                str(sibling),
                "archive",
                "--format=tar.gz",
                f"--prefix={package}/",
                f"--output={archive}",
                revision,
                "pyproject.toml",
                "README.md",
                "LICENSE",
                "LICENSE-CONTENT",
                "LICENSING.md",
                *sources[package],
            ],
            stderr=log,
            env={**os.environ, "TMPDIR": str(work), "GIT_NO_LAZY_FETCH": "1"},
        )
        if result.returncode:
            # A shallow sibling may not contain the pin. Let pip fetch it as usual.
            continue
        print(f"Using local {package} package at {revision}", file=log, flush=True)
        requirements[i] = f"{package}{extras or ''} @ {archive.as_uri()}"
        local = True
    return requirements if local or assets_revision else None


def interpreter(root, command):
    if command == "lerobot" and sys.version_info < (3, 12):
        sys.exit("LeRobot export requires Python 3.12. Install it and rerun the command.")
    extra = {
        "workspace": "asset-camera",
        "collect": "asset-camera",
        "routine": "asset-camera",
        "recordings": "asset-camera",
        "lerobot": "assets,lerobot",
        "versions": "asset-camera",
        "room": "assets",
        "mobile": "assets",
        "sensors": "asset-camera",
        "sensor-inventory": "assets",
        "scara": "assets",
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
    # The viewer and a collection can need the same new environment at
    # once. Check the install marker under the lock, then release it before
    # launching either process. Unrelated profiles can install concurrently.
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / f".{name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _environment(root, cache, extra, name)


def _environment(root, cache, extra, name):
    signature = hashlib.sha256(b"launcher-v2")
    project = (root / "pyproject.toml").read_bytes()
    signature.update(project)
    assets_revision = None
    groups = set(extra.split(","))
    if groups & {"assets", "asset-camera"} and "lerobot" not in groups:
        from roboscenario.runtime import kitchen_revision

        # A managed recording environment belongs to an exact RoboAssets commit.
        # Older environments remain intact for saved episodes.
        match = re.search(rb"/RoboAssets\.git@([0-9a-f]{40})", project)
        if match:
            pinned = match[1].decode()
            latest = kitchen_revision(root, pinned)
            if latest != pinned:
                assets_revision = latest
                signature.update(latest.encode())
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
    if python.is_file() and marker.is_file() and marker.read_text() == signature.hexdigest():
        return str(python)
    tmp = cache / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    build_env = {**os.environ, "TMPDIR": str(tmp), "PIP_CACHE_DIR": str(cache / "pip-cache")}
    if not python.is_file():
        print("Creating a local RoboScenario environment…", file=sys.stderr)
        subprocess.run([sys.executable, "-m", "venv", str(env)], check=True, env=build_env)
    profile = f"[{extra}]" if extra else ""
    log = cache / f"install-{name}.log"
    print(f"Installing RoboScenario{profile}. See {log}", file=sys.stderr)
    with log.open("w") as stream, TemporaryDirectory(dir=tmp) as work:
        # Install the same declared dependencies, keeping the source checkout editable.
        # Only the local archive path needs a separate step to avoid a second Git fetch.
        requirements = local_requirements(
            root, extra, Path(work), stream, assets_revision=assets_revision
        )
        editable = ["--editable", str(root) + profile]
        steps = [requirements, ["--no-deps", *editable]] if requirements else [editable]
        for args in steps:
            result = subprocess.run(
                [str(python), "-m", "pip", "install", "--force-reinstall", *args],
                stdout=stream,
                stderr=subprocess.STDOUT,
                env=build_env,
            )
            if result.returncode:
                break
    if result.returncode:
        sys.exit(f"{log.read_text()[-4000:]}\nRoboScenario setup failed. See {log}")
    marker.write_text(signature.hexdigest())
    return str(python)


def replay_interpreter(root, pairs):
    """Reuse a managed environment with the two recorded simulation packages."""
    from roboscenario.runtime import package_commit, recorded_physics, replay_path

    try:
        source = replay_path(pairs, root)
        if source.is_dir():
            summary = source / "summary.json"
            if (
                source.parent.name != "episodes"
                or not re.fullmatch("[0-9a-f]{32}", source.name)
                or any(path.is_symlink() for path in (source.parent, source, summary))
            ):
                return None
            expected = recorded_physics(json.loads(summary.read_bytes()))
        else:
            with ZipFile(source) as archive:
                expected = recorded_physics(json.loads(archive.read("manifest.json")))
    except (BadZipFile, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None  # The CLI reports malformed or unversioned recordings.

    # Only inspect environments already installed by this checkout. No path,
    # program or package source from the recording is executed or installed.
    cache = root / "runs/launcher"
    for env in sorted(cache.glob("asset*")):
        if env.is_symlink() or not re.fullmatch("asset(?:s|-camera)(?:-[0-9a-f]{12})?", env.name):
            continue
        python = env / "bin/python"
        if not python.is_file() or not (env / ".roboscenario-installed").is_file():
            continue
        try:
            for name, revision in expected.items():
                files = env.glob(f"lib/python*/site-packages/{name}-*.dist-info/direct_url.json")
                (origin,) = files
                if package_commit(name, json.loads(origin.read_bytes())) != revision:
                    break
            else:
                return str(python)
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return None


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


def local_asset_paths(root, env):
    """Share installed mesh packs with managed environments without copying them."""
    assets = root.parent / "roboassets"
    if not (assets / ".git").exists():
        return
    packs = assets / "docs"
    if packs.is_dir():
        env.setdefault("ROBOASSETS_PACKS", str(packs))
    imports = assets / "build/casa"
    if (imports / "index.json").is_file() and (imports / "models").is_dir():
        env.setdefault("ROBOASSETS_ROBOCASA", str(imports))


def main():
    root = Path(__file__).resolve().parents[1]
    args = sys.argv[1:]
    command = args[0] if args else ""
    if args[:2] == ["mobile", "camera"]:
        command = "mobile-camera"
    if command == "sensors":
        command = sensor_profile(args[1:])
    launching = not command or command.startswith("-")
    python = os.environ.get("PYTHON")
    if not python and args[:2] == ["task", "replay"] and len(args) == 3:
        python = replay_interpreter(root, args[2])
    if not python:
        python = interpreter(root, "workspace" if launching else command)
    if launching or command in (
        "python",
        "room",
        "sensors",
        "mobile-camera",
        "task",
        "tasks",
        "test",
        "collect",
        "routine",
        "recordings",
    ):
        local_asset_paths(root, os.environ)
    if command == "python":
        os.execvp(python, [python, *args[1:]])
    if command in ("test", "lint"):
        os.chdir(root)
        if command == "test":
            os.execvp(python, [python, "-m", "pytest", "-q", *args[1:]])
        paths = ["src", "tests", "scripts"]
        subprocess.run([python, "-m", "ruff", "check", *paths], check=True)
        os.execvp(python, [python, "-m", "ruff", "format", "--check", *paths])
    if command in ("collect", "lerobot", "routine", "recordings"):
        args.extend(["--checkout", str(root)])
    if launching:
        args = ["--checkout", str(root), *args]
    os.execvp(python, [python, "-m", "roboscenario", *args])


if __name__ == "__main__":
    main()
