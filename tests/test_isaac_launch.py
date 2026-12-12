"""Exercise the checkout launcher without downloading an image or contacting Docker."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def launch(tmp_path):
    root = Path(__file__).resolve().parents[1]
    for file in ("isaac/run.sh", "isaac/start.py", "Makefile", "roboscenario"):
        dest = tmp_path / file
        dest.parent.mkdir(exist_ok=True)
        shutil.copy(root / file, dest)
    for room in ("living-room", "bedroom", "laundry"):
        for suffix in ("", "-robot"):
            folder = tmp_path / "runs/isaac" / (room + suffix)
            folder.mkdir(parents=True)
            for filename in ("room.usdc", "checked.json"):
                (folder / filename).write_text("fixture")
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\nif [ "$1" = inspect ]; then echo "$OWNER"; else printf "%s\\n" "$@"; fi\n'
    )
    docker.chmod(0o755)

    def call(*args, **env):
        return subprocess.run(
            args,
            cwd=tmp_path,
            env={"PATH": f"{tmp_path}:{os.environ['PATH']}", **env},
            capture_output=True,
            text=True,
        )

    return call


def test_direct_room_launch(launch):
    result = launch("make", "run", "ROOM=laundry-robot", ACCEPT_EULA="Y")
    assert result.returncode == 0, result.stderr
    args = result.stdout.splitlines()
    assert "ROOM_NAME=laundry-robot" in args
    assert "nvcr.io/nvidia/isaac-sim:6.0.1" in args
    assert "--detach" in args and "--gpus" in args
    assert "127.0.0.1:49100:49100/tcp" in args and "127.0.0.1:47998:47998/udp" in args
    assert "PRIVACY_CONSENT" not in result.stdout
    assert launch("./roboscenario").returncode != 0
    assert launch("make", "run", "ROOM=../other", ACCEPT_EULA="Y").returncode != 0


def test_stop_only_owned_container(launch, tmp_path):
    assert launch("make", "stop", OWNER="elsewhere").returncode != 0
    result = launch("make", "stop", OWNER=str(tmp_path))
    assert result.returncode == 0 and result.stdout.splitlines() == ["stop", "roboscenario-isaac"]
