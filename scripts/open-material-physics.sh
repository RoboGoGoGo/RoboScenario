#!/usr/bin/env bash
set -euo pipefail
material_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
material_python="${ROBOSCENARIO_MATERIAL_PYTHON:-$material_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
if [[ "${1:-}" == interact ]]; then shift; fi
if [[ ! -x "$material_python" ]]; then
    printf '%s\n' 'The isolated Genesis material runtime is not installed.' >&2
    exit 2
fi
export PYTHONPATH="$material_root/src${PYTHONPATH:+:$PYTHONPATH}"
export PYOPENGL_PLATFORM="${PYOPENGL_PLATFORM:-osmesa}" PYGLET_HEADLESS=true
export MUJOCO_GL="${MUJOCO_GL:-osmesa}"
if [[ "$MUJOCO_GL" == osmesa ]]; then
    export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE:--GL_ARB_clip_control}"
    export NUMBA_DISABLE_JIT="${NUMBA_DISABLE_JIT:-1}"
fi
export LD_LIBRARY_PATH="$material_root/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}" OPENBLAS_NUM_THREADS=1
export QD_NUM_THREADS="${QD_NUM_THREADS:-4}"
exec "$material_python" -m roboscenario.material_scene "$@"
