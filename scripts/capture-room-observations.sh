#!/usr/bin/env bash
# Reuse the exact native runtime per room. No GPU or OpenGL context is required.
set -euo pipefail
sensor_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
sensor_core="$sensor_root/../robogogogo"
sensor_workbench="${ROBOSCENARIO_NATIVE_WORKBENCH:-$sensor_core/runs/workbench}"
sensor_room="${1:-}"
case "$sensor_room" in
    all) sensor_default="${ROBOSCENARIO_CAMPAIGN_PYTHON:-python3}" ;;
    living-room) sensor_default="$sensor_workbench/.venv-robocasa/bin/python" ;;
    bedroom|laundry) sensor_default="$sensor_workbench/.venv-genesis/bin/python" ;;
    *) printf '%s\n' 'Usage: bash scripts/capture-room-observations.sh all|living-room|bedroom|laundry --output NEW_DIRECTORY [--samples 16] [--width 256] [--height 192] [--denoise] [--illumination daylight|overcast|evening]' >&2; exit 2 ;;
esac
shift
sensor_qualify=false
if [[ "${1:-}" == --qualify && "$sensor_room" != all ]]; then
    sensor_qualify=true
    shift
fi
export PYTHONPATH="$sensor_root/src:$sensor_core/src:$sensor_core/packages/robogogogo-sdk/src:$sensor_workbench/vendor/robosuite:$sensor_workbench/vendor/robocasa${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-1}" OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
export NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_SENSOR_DEPS="$sensor_workbench/.venv/lib/python3.12/site-packages"
if [[ "$sensor_room" == all ]]; then
    exec "$sensor_default" -m roboscenario.room_observation_campaign "$@"
fi
sensor_python="${ROBOSCENARIO_NATIVE_PYTHON:-$sensor_default}"
if [[ ! -x "$sensor_python" ]]; then
    printf '%s\n' 'Use ROBOSCENARIO_NATIVE_PYTHON to select the prepared native room runtime.' >&2
    exit 2
fi
if [[ "$sensor_qualify" == true ]]; then
    export ROBOSCENARIO_SENSOR_CHECK="$sensor_root/scripts/check-room-observations.py"
    exec "$sensor_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_SENSOR_DEPS"]);runpy.run_path(os.environ["ROBOSCENARIO_SENSOR_CHECK"],run_name="__main__")' "$sensor_room" "$@"
fi
exec "$sensor_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_SENSOR_DEPS"]);runpy.run_module("roboscenario",run_name="__main__")' observe "$sensor_room" "$@"
