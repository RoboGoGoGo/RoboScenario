#!/usr/bin/env bash
set -euo pipefail
camera_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
camera_core="$camera_root/../robogogogo"
camera_workbench="$camera_core/runs/workbench"
camera_room=""
camera_args=("$@")
for ((camera_i=0; camera_i<${#camera_args[@]}-1; camera_i++)); do
    if [[ "${camera_args[camera_i]}" == --room ]]; then
        camera_room="${camera_args[camera_i+1]}"
    fi
done
case "$camera_room" in
    living-room) camera_default="$camera_workbench/.venv-robocasa/bin/python" ;;
    bedroom|laundry) camera_default="$camera_workbench/.venv-genesis/bin/python" ;;
    *) printf '%s\n' 'Choose a household room.' >&2; exit 2 ;;
esac
if [[ "${1:-}" == interact ]]; then shift; fi
camera_python="${ROBOSCENARIO_NATIVE_PYTHON:-$camera_default}"
export PYTHONPATH="$camera_root/src:$camera_core/src:$camera_core/packages/robogogogo-sdk/src:$camera_workbench/vendor/robosuite:$camera_workbench/vendor/robocasa${PYTHONPATH:+:$PYTHONPATH}"
export MUJOCO_GL="${MUJOCO_GL:-osmesa}"
if [[ "$MUJOCO_GL" == egl || "$MUJOCO_GL" == osmesa ]]; then export PYOPENGL_PLATFORM="$MUJOCO_GL"; fi
export LD_LIBRARY_PATH="$camera_root/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE:--GL_ARB_clip_control}"
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}" OPENBLAS_NUM_THREADS=1 NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_CAMERA_DEPS="$camera_workbench/.venv/lib/python3.12/site-packages"
exec "$camera_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_CAMERA_DEPS"]);runpy.run_module("roboscenario.room_camera",run_name="__main__")' "$@"
