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
binding=$(docker port roboscenario-isaac 49100/tcp)
ip=${binding%:49100}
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
    docker run --rm --detach --name "$name" --label "$label" \
        --publish "$ip:$port:8210/tcp" "$image"
fi
echo "Open http://$ip:$port/ in Chrome or Edge when Isaac Sim finishes loading."
