#!/usr/bin/env bash
set -euo pipefail
pbr_manual_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
pbr_manual_python="${ROBOSCENARIO_NATIVE_PYTHON:-$pbr_manual_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
if [[ "${1:-}" == interact ]]; then shift; fi
export PYTHONPATH="$pbr_manual_root/src${PYTHONPATH:+:$PYTHONPATH}"
export MUJOCO_GL="${MUJOCO_GL:-osmesa}"
if [[ "$MUJOCO_GL" == egl || "$MUJOCO_GL" == osmesa ]]; then export PYOPENGL_PLATFORM="$MUJOCO_GL"; fi
export LD_LIBRARY_PATH="$pbr_manual_root/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE:--GL_ARB_clip_control}"
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}" OPENBLAS_NUM_THREADS=1 NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_PBR_MANUAL_DEPS="$pbr_manual_root/../robogogogo/.venv-workbench/lib/python3.12/site-packages"
exec "$pbr_manual_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_PBR_MANUAL_DEPS"]);runpy.run_module("roboscenario.laundry_pbr_manual",run_name="__main__")' "$@"
