#!/usr/bin/env bash
set -euo pipefail
scenario_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=laundry
laundry_root="$(cd -- "$scenario_scripts/.." && pwd)"
if [[ -f "$laundry_root/src/roboscenario/assets/room_detail/laundry-current.json" ]]; then
    export ROBOSCENARIO_NATIVE_ROOM=laundry-current
    export ROBOSCENARIO_NATIVE_PYTHON="${ROBOSCENARIO_NATIVE_PYTHON:-$laundry_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
fi
exec bash "$scenario_scripts/open-stocked-kitchen.sh" "$@"
