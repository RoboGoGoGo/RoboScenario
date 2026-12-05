"""Provision the checkout CLI simulator using the same profile as the browser."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .__main__ import generation_scenario
from .runtime import ensure_simulator


def main():
    checkout = Path(sys.argv[1]).resolve()
    print("Preparing the RoboScenario simulator; existing installs are reused.", flush=True)
    try:
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--config", type=Path)
        parser.add_argument("--program", type=Path)
        options, _ = parser.parse_known_args(sys.argv[2:])
        scenario = generation_scenario(options.config, options.program)
        provider = scenario.runtime
        if provider == "application":
            os.execv(sys.executable, [sys.executable, "-m", "roboscenario", *sys.argv[2:]])
        if provider not in ("maniskill", "robosuite"):
            raise ValueError("Install the provider runtime explicitly")
        python = ensure_simulator(
            checkout / "runs/workspace",
            checkout=checkout,
            provider=provider,
            run=lambda command: subprocess.run(command, check=True),
        )
        from .runtime import prepare_provider_runtime

        prepare_provider_runtime(
            scenario, python, lambda command: subprocess.run(command, check=True)
        )
        env = {**os.environ, "MUJOCO_GL": os.environ.get("MUJOCO_GL", "egl")}
        os.execve(str(python), [str(python), "-m", "roboscenario", *sys.argv[2:]], env)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Simulator setup failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
