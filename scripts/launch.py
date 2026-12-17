"""Standard-library first-run setup, following RoboGoGoGo's checkout launcher."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path


def main():
    if not (3, 11) <= sys.version_info[:2] < (3, 13):
        sys.exit("Use Python 3.12 or 3.11; the pinned simulator needs NumPy 1.26.")
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "src"))
    from roboscenario.runtime import local_sources, refresh_sources, source_signature

    # Keep the physics command separate from an existing web application install.
    command_name = sys.argv[1] if len(sys.argv) > 1 else ""
    standalone = command_name.startswith("-") or command_name in (
        "", "physics", "panda", "room", "curriculum"
    )
    extra = {"panda": "panda", "room": "assets"}.get(command_name)
    profile = f"[{extra}]" if extra else ""
    environment = root / (f"runs/launcher/{extra or 'physics'}" if standalone else ".venv-launcher")
    python = environment / "bin/python"
    cache = root / "runs/launcher"
    cache.mkdir(parents=True, exist_ok=True)
    signature = hashlib.sha256((root / "pyproject.toml").read_bytes())
    signature.update(Path(__file__).read_bytes())
    overrides, sources = ([], []) if standalone else local_sources(root, cache)
    profile = profile if standalone else "[app]"
    signature.update(profile.encode())
    signature.update(source_signature(sources).encode())
    marker = environment / ".roboscenario-installed"
    env = {
        **os.environ,
        "PIP_CACHE_DIR": str(cache / "pip-cache"),
        "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(cache / "uv-cache")),
    }
    try:
        if not python.is_file():
            print("Creating a local RoboScenario environment…", flush=True)
            subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True, env=env)
        if not marker.is_file() or marker.read_text() != signature.hexdigest():
            print(
                "Installing RoboScenario with RoboPhysics."
                if standalone
                else "Installing RoboScenario and browser dependencies.",
                flush=True,
            )
            log_path = cache / "install.log"
            with log_path.open("w") as log:
                if standalone:
                    command = [str(python), "-m", "pip", "install", "--editable", str(root) + profile]
                else:
                    subprocess.run(
                        [str(python), "-m", "pip", "install", "uv>=0.13,<0.14"],
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        check=True,
                        env=env,
                    )
                    command = [
                        str(environment / "bin/uv"),
                        "pip",
                        "install",
                        "--python",
                        str(python),
                        "--editable",
                        str(root) + profile,
                        *overrides,
                    ]
                    command += refresh_sources(sources)
                subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True, env=env)
            marker.write_text(signature.hexdigest())
    except (OSError, subprocess.CalledProcessError) as error:
        log_path = cache / "install.log"
        if log_path.is_file():
            print(log_path.read_text()[-4000:], file=sys.stderr)
        sys.exit(f"RoboScenario setup failed: {error}. Full log: {log_path}")
    # Leave --help/version and existing CLI commands unchanged.
    args = sys.argv[1:]
    if not args or args[0].startswith("--") and args[0] not in ("--help", "--version"):
        args = ["--checkout", str(root), *args]
    if args[:1] == ["generate"] and "--dry-run" not in args and "--help" not in args:
        # Ask the managed app to provision the simulation profile before the direct CLI run.
        validation = subprocess.run(
            [str(python), "-m", "roboscenario", *args, "--dry-run"],
            stdout=subprocess.DEVNULL,
            env=env,
        )
        if validation.returncode:
            raise SystemExit(validation.returncode)
        setup = [str(python), "-m", "roboscenario.provision", str(root), *args]
        os.execve(str(python), setup, env)
    os.execve(str(python), [str(python), "-m", "roboscenario", *args], env)


if __name__ == "__main__":
    main()
