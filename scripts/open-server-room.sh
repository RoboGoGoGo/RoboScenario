#!/usr/bin/env bash
# Headless rendering stays on the server; existing qualified workers stay intact.
set -euo pipefail
server_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
server_core="$server_root/../robogogogo"
server_workbench="${ROBOSCENARIO_NATIVE_WORKBENCH:-$server_core/runs/workbench}"
server_room=""
server_args=("$@")
for ((server_i=0; server_i<${#server_args[@]}-1; server_i++)); do
    if [[ "${server_args[server_i]}" == --room ]]; then server_room="${server_args[server_i+1]}"; fi
done
case "$server_room" in
    living-room) server_python="$server_workbench/.venv-robocasa/bin/python" ;;
    bedroom|laundry) server_python="$server_workbench/.venv-genesis/bin/python" ;;
    *) printf '%s\n' 'Choose a household room with --room.' >&2; exit 2 ;;
esac
if [[ "${1:-}" == interact ]]; then shift; fi
server_python="${ROBOSCENARIO_NATIVE_PYTHON:-$server_python}"
export PYTHONPATH="$server_root/src:$server_core/src:$server_core/packages/robogogogo-sdk/src:$server_workbench/vendor/robosuite:$server_workbench/vendor/robocasa${PYTHONPATH:+:$PYTHONPATH}"
export LD_LIBRARY_PATH="$server_root/runs/native-renderer/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}" OPENBLAS_NUM_THREADS=1 NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_SERVER_DEPS="$server_workbench/.venv/lib/python3.12/site-packages"
server_gl="${ROBOSCENARIO_SERVER_GL:-auto}"
unset ROBOSCENARIO_VERIFIED_GPU
case "$server_gl" in
    auto|egl)
        if server_gpu=$(MUJOCO_GL=egl PYOPENGL_PLATFORM=egl timeout -k 2s 12s "$server_python" -m roboscenario.room_gpu_probe) && [[ -n "$server_gpu" ]]; then
            export ROBOSCENARIO_VERIFIED_GPU="$server_gpu"
            server_gl=egl
        elif [[ "$server_gl" == egl ]]; then
            printf '%s\n' '{"unavailable":"NVIDIA EGL render probe failed. See the room worker log."}'
            exit 1
        else
            server_gl=osmesa
        fi ;;
    osmesa) ;;
    *) printf '%s\n' 'Use ROBOSCENARIO_SERVER_GL=auto, osmesa or egl.' >&2; exit 2 ;;
esac
export MUJOCO_GL="$server_gl" PYOPENGL_PLATFORM="$server_gl"
if [[ "$server_gl" == osmesa ]]; then
    export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE:--GL_ARB_clip_control}"
fi
printf 'Room renderer %s %s %s\n' "$server_room" "$server_gl" "${ROBOSCENARIO_VERIFIED_GPU:-CPU}" >&2
exec "$server_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_SERVER_DEPS"]);runpy.run_module("roboscenario.room_server_runtime",run_name="__main__")' "$@"
