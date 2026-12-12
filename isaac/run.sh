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
runtime="${ISAAC_RUNTIME:-docker}"
case "$runtime" in
    standalone)
        home="${ISAAC_HOME:-$HOME/.local/share/roboscenario/isaac-sim-6.0.1}"
        launcher="$home/isaac-sim.streaming.sh"
        unit="roboscenario-$(printf '%s' "$PWD" | sha256sum | cut -c1-16)"
        case "$action" in
            setup) exec python3 isaac/install.py "$home" ;;
            stop) exec systemctl --user stop "$unit.service" ;;
        esac ;;
    docker) ;;
    *) echo 'Use ISAAC_RUNTIME=standalone or docker.' >&2; exit 2 ;;
esac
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
        bash isaac/web.sh stop
        echo 'No running RoboScenario Isaac container.'
        exit 0
    fi
    if [[ "${match#* }" != "$PWD" ]]; then
        echo 'The Isaac container belongs to another checkout. No container was stopped.' >&2
        exit 1
    fi
    bash isaac/web.sh stop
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
    if [[ "$runtime" == standalone ]]; then
        [[ -x "$launcher" ]] || { echo "Missing $launcher" >&2; exit 1; }
        exec nvidia-smi --query-gpu=name,driver_version --format=csv
    fi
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
python3 - "$ip" <<'PYTHON'
import ipaddress
import sys

ip = ipaddress.IPv4Address(sys.argv[1])
if ip.is_unspecified or ip.is_multicast:
    raise SystemExit("Choose a specific IPv4 address reachable from the browser.")
PYTHON
stream=/exts/omni.kit.livestream.app/primaryStream
flags=("--$stream/publicIp=$ip" "--$stream/signalPort=49100" "--$stream/streamPort=47998")
if [[ "$runtime" == standalone ]]; then
    if [[ ! -x "$launcher" ]]; then
        python3 isaac/install.py "$home"
    fi
    export ROOM_NAME="$room" ROOMS_ROOT="$PWD/runs/isaac"
    export TMPDIR="$home/tmp"
    mkdir -p "$TMPDIR"
    command=("$launcher" "${flags[@]}" --exec "$PWD/isaac/start.py")
    cd "$home"
    if [[ "$action" == foreground ]]; then
        exec "${command[@]}"
    fi
    exec systemd-run --user --collect --unit="$unit" --working-directory="$PWD" \
        --setenv=ACCEPT_EULA --setenv=ROOM_NAME --setenv=ROOMS_ROOT --setenv=TMPDIR "${command[@]}"
fi
echo 'Isaac uses host networking. Restrict TCP 49100 and UDP 47998 to trusted clients.' >&2
exec docker run --rm "${args[@]}" --name "$name" --label "roboscenario.root=$PWD" \
    --device nvidia.com/gpu=all --entrypoint /isaac-sim/runheadless.sh \
    --network=host --label "roboscenario.stream-ip=$ip" \
    -e ACCEPT_EULA -e ROOM_NAME="$room" -e ROOMS_ROOT=/rooms \
    -v "$PWD/runs/isaac:/rooms:ro" -v "$PWD/isaac/start.py:/startup.py:ro" \
    -v roboscenario-isaac-cache:/isaac-sim/.cache \
    "$image" "${flags[@]}" --exec /startup.py
