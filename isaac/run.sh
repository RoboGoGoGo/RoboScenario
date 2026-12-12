#!/usr/bin/env bash
# One Isaac Sim process serves one interactive room at a time.
set -euo pipefail
cd "$(dirname "$0")/.."
room="${ROOM:-living-room}"
if [[ "$room" == all ]]; then room=living-room; fi
if [[ ! "$room" =~ ^(living-room|bedroom|laundry)(-robot)?$ ]]; then
    echo 'Choose living-room, bedroom or laundry, optionally followed by -robot.' >&2
    exit 2
fi
name=roboscenario-isaac
image=nvcr.io/nvidia/isaac-sim:6.0.1
action="${1:-run}"
if [[ "$action" == setup ]]; then
    exec docker pull "$image"
fi
if [[ "$action" == stop ]]; then
    # A pre-migration server authenticates its PID and instance via /api/app.
    # The record alone is insufficient and can outlive the server.
    port="${PORT:-8766}"
    if [[ "$port" =~ ^[0-9]+$ && -f "runs/workspace/server-$port.json" ]]; then
        if [[ -x .venv-launcher/bin/python ]]; then
            legacy=(.venv-launcher/bin/python -m roboscenario --checkout "$PWD")
        else
            legacy=(./roboscenario)
        fi
        if legacy_result=$("${legacy[@]}" --port "$port" --stop 2>&1); then
            printf '%s\n' "$legacy_result"
            exit 0
        fi
    fi
    if ! match=$(docker ps --no-trunc --filter "name=^/${name}$" --format '{{.ID}} {{.Label "roboscenario.root"}}'); then
        if [[ -n "${legacy_result:-}" ]]; then printf '%s\n' "$legacy_result" >&2; fi
        echo 'Cannot check Isaac Sim. Verify Docker access with docker info.' >&2
        exit 1
    fi
    if [[ -z "$match" ]]; then
        echo 'No running RoboScenario Isaac container.'
        exit 0
    fi
    if [[ "${match#* }" != "$PWD" ]]; then
        echo 'The Isaac container belongs to another checkout. No container was stopped.' >&2
        exit 1
    fi
    exec docker stop "${match%% *}"
fi
for stage in {living-room,bedroom,laundry}{,-robot}; do
    [[ -s "runs/isaac/$stage/room.usdc" && -s "runs/isaac/$stage/checked.json" ]] || {
        echo "Missing checked stage $stage. Restore runs/isaac or run make isaac-build." >&2
        exit 1
    }
done
if [[ "$action" == check ]]; then
    echo 'Six checked USD stages found.'
    docker info >/dev/null
    nvidia-smi --query-gpu=name,driver_version --format=csv
    exec docker image inspect --format '{{.Id}}' "$image"
fi
if [[ "${ACCEPT_EULA:-}" != Y ]]; then
    echo 'Review the NVIDIA Isaac Sim license at https://docs.isaacsim.omniverse.nvidia.com/6.0.1/common/NVIDIA_Omniverse_License_Agreement.html and the container terms. If accepted, set ACCEPT_EULA=Y.' >&2
    exit 2
fi
args=()
case "$action" in
  run) args+=(--detach) ;;
  foreground) ;;
  *) echo 'Unknown launcher action.' >&2; exit 2 ;;
esac
ip="${ISAAC_STREAM_IP:-127.0.0.1}"
exec docker run --rm "${args[@]}" --name "$name" --label "roboscenario.root=$PWD" \
    --gpus all --entrypoint /isaac-sim/runheadless.sh \
    --publish "$ip:49100:49100/tcp" --publish "$ip:47998:47998/udp" \
    -e ACCEPT_EULA -e ROOM_NAME="$room" -e ROOMS_ROOT=/rooms \
    -v "$PWD/runs/isaac:/rooms:ro" -v "$PWD/isaac/start.py:/startup.py:ro" \
    -v roboscenario-isaac-cache:/isaac-sim/.cache \
    "$image" --/exts/omni.kit.livestream.app/primaryStream/publicIp="$ip" --exec /startup.py
