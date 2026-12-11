#!/usr/bin/env bash
# Use each room's existing native runtime; render without opening a GL context.
set -euo pipefail
lighting_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
lighting_core="$lighting_root/../robogogogo"
lighting_workbench="${ROBOSCENARIO_NATIVE_WORKBENCH:-$lighting_core/runs/workbench}"
lighting_room="${1:-}"
case "$lighting_room" in
    living-room) lighting_default="$lighting_workbench/.venv-robocasa/bin/python" ;;
    bedroom|laundry) lighting_default="$lighting_workbench/.venv-genesis/bin/python" ;;
    *) printf '%s\n' 'Usage: bash scripts/render-room-lighting.sh living-room|bedroom|laundry --render NEW_DIRECTORY [--camera NAME] [--samples 64]' >&2; exit 2 ;;
esac
shift
lighting_python="${ROBOSCENARIO_NATIVE_PYTHON:-$lighting_default}"
if [[ ! -x "$lighting_python" ]]; then
    printf '%s\n' 'Use ROBOSCENARIO_NATIVE_PYTHON to select the prepared native room runtime.' >&2
    exit 2
fi
export PYTHONPATH="$lighting_root/src:$lighting_core/src:$lighting_core/packages/robogogogo-sdk/src${PYTHONPATH:+:$PYTHONPATH}"
export ROBOSCENARIO_LIGHTING_CORE_DEPS="$lighting_workbench/.venv/lib/python3.12/site-packages"
export OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-1}" OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
exec "$lighting_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_LIGHTING_CORE_DEPS"]); runpy.run_module("roboscenario", run_name="__main__")' scene "$lighting_room" "$@"
