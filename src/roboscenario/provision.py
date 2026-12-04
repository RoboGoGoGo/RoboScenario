"""Provision the checkout CLI simulator using the same profile as the browser."""

import os
import subprocess
import sys
from pathlib import Path

from .runtime import ensure_simulator


def main():
    checkout = Path(sys.argv[1]).resolve()
    print("Preparing the RoboScenario simulator; existing installs are reused.", flush=True)
    try:
        python = ensure_simulator(
            checkout / "runs/workspace",
            checkout=checkout,
            run=lambda command: subprocess.run(command, check=True),
        )
        env = {**os.environ, "MUJOCO_GL": os.environ.get("MUJOCO_GL", "egl")}
        os.execve(str(python), [str(python), "-m", "roboscenario", *sys.argv[2:]], env)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Simulator setup failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
