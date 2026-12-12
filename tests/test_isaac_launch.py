"""Exercise the checkout launcher without downloading an image or contacting Docker."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def launch(tmp_path):
    root = Path(__file__).resolve().parents[1]
    for file in (
        "isaac/container.sh",
        "isaac/run.sh",
        "isaac/web.sh",
        "isaac/start.py",
        "Makefile",
        "roboscenario",
    ):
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
        """#!/bin/sh
if [ "$1" = inspect ]; then
    case "$3" in
        *NetworkMode*) echo "${MODE:-host}";;
        *stream-ip*) echo "${BIND:-127.0.0.1}";;
        *Running*) echo false;;
        *) echo "$PWD";;
    esac
elif [ "$1" = exec ]; then
    echo "0: 00000000:BFCC 00000000:0000 ${TCP_STATE:-0A}"
elif [ "$1" = logs ]; then
    echo "${LOG:-Isaac Sim Full Streaming App is loaded.}"
elif [ "$1" = ps ]; then
    case "$*" in *roboscenario-web*) exit 0;; esac
    if [ "$DENIED" = yes ]; then echo "permission denied" >&2; exit 1; fi
    if [ -f removed ]; then exit 0; fi
    if [ -f stopped ]; then
        if [ -f removing ]; then touch removed; exit 0; fi
        touch removing
        echo "abc123 removing $OWNER"
    elif [ -n "$OWNER" ]; then
        echo "abc123 ${STATE:-running} $OWNER"
    fi
elif [ "$1" = stop ]; then
    touch stopped
    echo "$@"
elif [ "$1" = rm ]; then
    touch removed
    echo "$@" > removed
else
    printf "%s\\n" "$@"
fi
"""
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
    assert "--detach" in args and "--gpus" not in args
    assert args[args.index("--device") + 1] == "nvidia.com/gpu=all"
    assert "--network=host" in args and "roboscenario.stream-ip=127.0.0.1" in args
    assert "--/exts/omni.kit.livestream.app/primaryStream/signalPort=49100" in args
    assert "--/exts/omni.kit.livestream.app/primaryStream/streamPort=47998" in args
    assert "127.0.0.1:49100:49100/tcp" not in args
    assert "PRIVACY_CONSENT" not in result.stdout
    assert launch("./roboscenario").returncode != 0
    assert launch("make", "run", "ROOM=../other", ACCEPT_EULA="Y").returncode != 0


def test_stop_only_owned_container(launch, tmp_path):
    assert launch("make", "stop", OWNER="elsewhere").returncode != 0
    result = launch("make", "stop", OWNER=str(tmp_path))
    assert (
        result.returncode == 0
        and "stop abc123" in result.stderr
        and (tmp_path / "removed").exists()
    )


def test_stop_distinguishes_denied_from_absent(launch):
    result = launch("make", "stop", DENIED="yes")
    assert result.returncode != 0
    assert "permission denied" in result.stderr
    assert "No running" not in result.stdout
    assert launch("make", "stop").returncode == 0


def test_previous_server_stops_without_docker_and_stale_records_fall_through(launch, tmp_path):
    workspace = tmp_path / "runs/workspace"
    workspace.mkdir()
    (workspace / "server-8766.json").write_text("{}")
    python = tmp_path / ".venv-launcher/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\necho "$@"\nexit "${STALE:-0}"\n')
    python.chmod(0o755)
    result = launch("make", "stop", DENIED="yes")
    assert result.returncode == 0 and "--port 8766 --stop" in result.stdout
    result = launch("make", "stop", STALE="2", OWNER=str(tmp_path))
    assert (
        result.returncode == 0
        and "stop abc123" in result.stderr
        and (tmp_path / "removed").exists()
    )


def test_standalone_installs_and_launches_from_home(launch, tmp_path):
    import hashlib
    import importlib.util
    import zipfile

    spec = importlib.util.spec_from_file_location(
        "installer", Path(__file__).resolve().parents[1] / "isaac/install.py"
    )
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    destination = tmp_path / ".local/share/roboscenario/isaac-sim-6.0.1"
    destination.parent.mkdir(parents=True)
    archive = destination.parent / installer.ARCHIVE
    with zipfile.ZipFile(archive, "w") as z:
        executable = zipfile.ZipInfo(installer.START)
        executable.external_attr = 0o100755 << 16
        z.writestr(executable, '#!/bin/sh\necho "$PWD $ROOM_NAME $ROOMS_ROOT $TMPDIR $*"\n')
        link = zipfile.ZipInfo("kit/launcher")
        link.external_attr = 0o120777 << 16
        z.writestr(link, "../" + installer.START)
    assert not installer.verified(archive)
    installer.CHECKSUM = hashlib.md5(archive.read_bytes(), usedforsecurity=False).hexdigest()
    installer.install(destination)
    installer.install(destination)
    assert not archive.exists()
    assert (destination / "kit/launcher").resolve() == destination / installer.START
    result = launch(
        "make",
        "foreground",
        "ROOM=bedroom-robot",
        HOME=str(tmp_path),
        ISAAC_RUNTIME="standalone",
        ACCEPT_EULA="Y",
    )
    assert result.returncode == 0, result.stderr
    assert f"{destination} bedroom-robot {tmp_path}/runs/isaac {destination}/tmp" in result.stdout
    assert f"--exec {tmp_path}/isaac/start.py" in result.stdout


def test_browser_attach(launch):
    result = launch("make", "web", BIND="192.168.1.14")
    assert result.returncode == 0, result.stderr
    assert "192.168.1.14:8766:8210/tcp" in result.stdout
    assert "http://192.168.1.14:8766/" in result.stdout
    assert "runheadless" not in result.stdout
    assert launch("make", "web", "PORT=65536").returncode != 0
    result = launch("make", "run", "WEB=0", ACCEPT_EULA="Y")
    assert result.returncode == 0 and "roboscenario-web" not in result.stdout


def test_stream_requires_host_and_ready_server(launch):
    closed = launch("make", "web", TCP_STATE="06")
    assert closed.returncode and "Open http" not in closed.stdout
    legacy = launch("make", "web", MODE="bridge")
    assert legacy.returncode and "host networking" in legacy.stderr
    failed = launch("make", "web", LOG="Started primary stream server on signal port 49100")
    assert failed.returncode and "Open http" not in failed.stdout
    assert launch("make", "run", ACCEPT_EULA="Y", ISAAC_STREAM_IP="0.0.0.0").returncode
    result = launch(
        "make",
        "run",
        ACCEPT_EULA="Y",
        ISAAC_STREAM_IP="192.168.0.7",
        BIND="192.168.0.7",
        LOG="RoboScenario opened bedroom",
    )
    assert result.returncode == 0
    assert "primaryStream/publicIp=192.168.0.7" in result.stdout
    assert "http://192.168.0.7:8766/" in result.stdout


def test_restart_after_delayed_cleanup(launch, tmp_path):
    result = launch("make", "run", ACCEPT_EULA="Y", OWNER=str(tmp_path), STATE="exited")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "removed").read_text().strip() == "rm abc123"
    assert "--detach" in result.stdout


def test_start_preserves_active_and_foreign_containers(launch, tmp_path):
    for owner, state in ((str(tmp_path), "running"), ("elsewhere", "exited")):
        result = launch("make", "run", ACCEPT_EULA="Y", OWNER=owner, STATE=state)
        assert result.returncode != 0 and "--detach" not in result.stdout
        assert not (tmp_path / "removed").exists()
        assert not (tmp_path / "stopped").exists()
