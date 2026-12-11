#!/usr/bin/env bash
set -euo pipefail
export ROBOSCENARIO_NATIVE_ROOM=bedroom-current
bedroom_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$bedroom_root/src/roboscenario/assets/room_detail/bedroom-material-current.json" ]]; then
    export ROBOSCENARIO_NATIVE_ROOM=bedroom-materials
    export ROBOSCENARIO_NATIVE_PYTHON="${ROBOSCENARIO_NATIVE_PYTHON:-$bedroom_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
fi
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/open-stocked-kitchen.sh" "$@"
