#!/usr/bin/env bash
set -euo pipefail
laundry_robot_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
laundry_robot_python="${ROBOSCENARIO_NATIVE_PYTHON:-$laundry_robot_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
if [[ "${1:-}" == interact ]]; then shift; fi
export PYTHONPATH="$laundry_robot_root/src${PYTHONPATH:+:$PYTHONPATH}"
export MUJOCO_GL="${MUJOCO_GL:-osmesa}"
if [[ "$MUJOCO_GL" == egl || "$MUJOCO_GL" == osmesa ]]; then
    export PYOPENGL_PLATFORM="$MUJOCO_GL"
fi
export LD_LIBRARY_PATH="$laundry_robot_root/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE:--GL_ARB_clip_control}"
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}" OPENBLAS_NUM_THREADS=1 NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_LAUNDRY_ROBOT_DEPS="$laundry_robot_root/../robogogogo/.venv-workbench/lib/python3.12/site-packages"
exec "$laundry_robot_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_LAUNDRY_ROBOT_DEPS"]);runpy.run_module("roboscenario.laundry_rover_view",run_name="__main__")' "$@"
