#!/usr/bin/env bash
set -euo pipefail
pbr_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
pbr_core="$pbr_root/../robogogogo"
pbr_workbench="$pbr_core/runs/workbench"
pbr_python="${ROBOSCENARIO_NATIVE_PYTHON:-$pbr_workbench/.venv-robocasa/bin/python}"
if [[ "${1:-}" == interact ]]; then shift; fi
export PYTHONPATH="$pbr_root/src:$pbr_core/src:$pbr_core/packages/robogogogo-sdk/src:$pbr_workbench/vendor/robosuite:$pbr_workbench/vendor/robocasa${PYTHONPATH:+:$PYTHONPATH}"
export MUJOCO_GL="${MUJOCO_GL:-osmesa}"
if [[ "$MUJOCO_GL" == egl || "$MUJOCO_GL" == osmesa ]]; then export PYOPENGL_PLATFORM="$MUJOCO_GL"; fi
export LD_LIBRARY_PATH="$pbr_root/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE:--GL_ARB_clip_control}"
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}" OPENBLAS_NUM_THREADS=1 NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_PBR_DEPS="$pbr_workbench/.venv/lib/python3.12/site-packages"
exec "$pbr_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_PBR_DEPS"]);runpy.run_module("roboscenario.living_pbr_runtime",run_name="__main__")' "$@"
