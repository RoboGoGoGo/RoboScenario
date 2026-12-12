#!/usr/bin/env bash
# Only manage the browser client belonging to this checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
name=roboscenario-web
label="roboscenario.root=$PWD"
existing=$(docker ps --filter "name=^/${name}$" --filter "label=$label" --format '{{.ID}}')
if [[ ${1:-} == stop ]]; then
    if [[ -n "$existing" ]]; then docker stop "$existing"; fi
    exit 0
fi
owner=$(docker inspect -f '{{index .Config.Labels "roboscenario.root"}}' roboscenario-isaac)
if [[ "$owner" != "$PWD" ]]; then
    echo "Start this checkout's RoboScenario Isaac container first." >&2
    exit 1
fi
mode=$(docker inspect -f '{{.HostConfig.NetworkMode}}' roboscenario-isaac)
if [[ "$mode" != host ]]; then
    echo 'Isaac needs host networking. Recreate the container with make stop and ACCEPT_EULA=Y make run.' >&2
    exit 1
fi
ip=$(docker inspect -f '{{index .Config.Labels "roboscenario.stream-ip"}}' roboscenario-isaac)
port=${PORT:-8766}
python3 - "$ip" "$port" <<'PY'
import ipaddress
import sys

address = ipaddress.IPv4Address(sys.argv[1])
if address.is_unspecified or not sys.argv[2].isdecimal() or not 1 <= int(sys.argv[2]) <= 65535:
    raise SystemExit("Choose a specific IPv4 address and a valid HTTP port.")
PY
if [[ -n "$existing" ]]; then
    actual=$(docker port "$existing" 8210/tcp)
    if [[ "$actual" != "$ip:$port" ]]; then
        echo "Viewer already bound to $actual. Run make web-stop before changing addresses." >&2
        exit 1
    fi
else
    image="roboscenario-web:6.0.1-$ip"
    if ! docker image inspect "$image" >/dev/null 2>&1; then
        echo 'Building the NVIDIA browser viewer once for this server address.'
        curl --fail --silent --show-error --location --proto '=https' --retry 2 \
            https://raw.githubusercontent.com/isaac-sim/IsaacSim/v6.0.1/tools/docker/web-viewer/Dockerfile |
            docker build --build-arg "ISAACSIM_HOST=$ip" --tag "$image" -
    fi
    echo 'Waiting for Isaac Sim to finish loading. Follow startup with docker logs -f roboscenario-isaac.'
    deadline=$((SECONDS + 300))
    stream_ready() {
        docker logs roboscenario-isaac 2>&1 |
            grep -E 'Isaac Sim .*Streaming.*App is loaded|RoboScenario opened ' >/dev/null || return 1
        # Check Linux TCP LISTEN state without starting a second client session.
        docker exec roboscenario-isaac sh -c 'cat /proc/net/tcp; if [ -r /proc/net/tcp6 ]; then cat /proc/net/tcp6; fi' |
            awk -v port="$(printf ':%04X$' 49100)" '$2 ~ port && $4 == "0A" { ready=1 } END { exit !ready }'
    }
    until stream_ready; do
        if ((SECONDS >= deadline)) || [[ $(docker inspect -f '{{.State.Running}}' roboscenario-isaac) != true ]]; then
            echo 'Isaac failed to become ready. Check docker logs --tail 80 roboscenario-isaac, then retry make web.' >&2
            exit 1
        fi
        sleep 3
    done
    docker run --rm --detach --name "$name" --label "$label" \
        --publish "$ip:$port:8210/tcp" "$image"
fi
echo "Open http://$ip:$port/ in one Chrome or Edge tab."
if [[ "$ip" == 127.* ]]; then
    echo 'Loopback is for a browser on this host. For remote access use ISAAC_STREAM_IP with a trusted LAN or VPN address. Forwarding HTTP alone cannot carry WebRTC.'
fi
