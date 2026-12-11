#!/usr/bin/env bash
set -euo pipefail
motion_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
motion_python="${ROBOSCENARIO_MOTION_INSTALL_PYTHON:-$motion_root/../robogogogo/.venv-workbench/bin/python}"
motion_runtime="${ROBOSCENARIO_MATERIAL_PYTHON:-$motion_root/../robogogogo/runs/workbench/.venv-genesis/bin/python}"
if [[ -x "$motion_runtime" ]]; then
    motion_install_version="$("$motion_python" -c 'import sys; print(sys.version_info[:2])')"
    motion_runtime_version="$("$motion_runtime" -c 'import sys; print(sys.version_info[:2])')"
    if [[ "$motion_install_version" != "$motion_runtime_version" ]]; then
        printf '%s\n' 'Use an installer Python with the same major/minor version as the native material runtime.' >&2
        exit 2
    fi
fi
"$motion_python" -m pip install --upgrade --target "${ROBOSCENARIO_MOTION_LIB:-$motion_root/runs/motion-planner/lib}" --no-deps ompl==2.0.1
