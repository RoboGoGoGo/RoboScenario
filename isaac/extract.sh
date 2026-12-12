#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
core="$PWD/../robogogogo"
wb="$core/runs/workbench"
export PYTHONPATH="$PWD/src:$core/src:$core/packages/robogogogo-sdk/src:$wb/vendor/robosuite:$wb/vendor/robocasa"
export LD_LIBRARY_PATH="$PWD/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa NUMBA_DISABLE_JIT=1 OPENBLAS_NUM_THREADS=1
for room in ${ROOMS:-living-room bedroom laundry}; do
  env=genesis
  if [[ "$room" == living-room ]]; then env=robocasa; fi
  "$wb/.venv-$env/bin/python" -c 'import sys,runpy; sys.path.append(sys.argv.pop(1)); runpy.run_path("isaac/extract.py",run_name="__main__")' "$wb/.venv/lib/python3.12/site-packages" "$room" "${1:-manual}"
done
