#!/usr/bin/env bash
set -euo pipefail
rover_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=bedroom-rover
export ROBOSCENARIO_NATIVE_PYTHON="${ROBOSCENARIO_NATIVE_PYTHON:-$rover_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
exec bash "$rover_root/scripts/open-stocked-kitchen.sh" "$@"
