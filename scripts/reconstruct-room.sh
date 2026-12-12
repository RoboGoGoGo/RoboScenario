#!/usr/bin/env bash
# Keep current room engines isolated; reconstruction and localization run on CPU.
set -euo pipefail
reconstruction_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
reconstruction_core="$reconstruction_root/../robogogogo"
reconstruction_workbench="${ROBOSCENARIO_NATIVE_WORKBENCH:-$reconstruction_core/runs/workbench}"
reconstruction_mode="${1:-}"
reconstruction_python="$reconstruction_core/.venv-workbench/bin/python"
reconstruction_usage() {
    cat <<'USAGE'
Usage: bash scripts/reconstruct-room.sh COMMAND [OPTIONS]
  all --output NEW [--captures JSON]     Reconstruct and execute all three rooms
  scan ROOM --output NEW                Capture calibrated simulated RGB-D
  scan ROOM --validation-from CAPTURE --output NEW  Collect six fresh query poses
  build --capture CAPTURE --output NEW [--evaluate-heldout]
  native ROOM --surface SURFACE --output NEW
  exercise ROOM --candidate NATIVE --output NEW
  import-rgbd MANIFEST --output NEW      Import calibrated metric external RGB-D
ROOM is living-room, bedroom or laundry. Each command also accepts --help.
USAGE
}
case "$reconstruction_mode" in
    -h|--help) reconstruction_usage; exit 0 ;;
    scan|native|exercise)
        case "${2:-}" in
            living-room) reconstruction_python="$reconstruction_workbench/.venv-robocasa/bin/python" ;;
            bedroom|laundry) reconstruction_python="$reconstruction_workbench/.venv-genesis/bin/python" ;;
            *) printf '%s\n' 'Choose living-room, bedroom or laundry.' >&2; exit 2 ;;
        esac ;;
    build|import-rgbd|all) ;;
    *) reconstruction_usage >&2; exit 2 ;;
esac
reconstruction_python="${ROBOSCENARIO_RECONSTRUCTION_PYTHON:-$reconstruction_python}"
export PYTHONPATH="$reconstruction_root/src:$reconstruction_core/src:$reconstruction_core/packages/robogogogo-sdk/src:$reconstruction_workbench/vendor/robosuite:$reconstruction_workbench/vendor/robocasa${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_DISABLE_JIT=1
export ROBOSCENARIO_RECONSTRUCTION_DEPS="$reconstruction_workbench/.venv/lib/python3.12/site-packages"
exec "$reconstruction_python" -c 'import os,runpy,sys;sys.path.append(os.environ["ROBOSCENARIO_RECONSTRUCTION_DEPS"]);runpy.run_module("roboscenario.room_reconstruction_cli",run_name="__main__")' "$@"
