#!/usr/bin/env bash
set -euo pipefail
detail_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
detail_python="${ROBOSCENARIO_DETAIL_INSTALL_PYTHON:-$detail_root/../robogogogo/.venv-workbench/bin/python}"
detail_lib="${ROBOSCENARIO_DETAIL_LIB:-$detail_root/runs/detail-renderer/lib}"
if [[ ! -x "$detail_python" ]]; then
    printf '%s\n' 'Set ROBOSCENARIO_DETAIL_INSTALL_PYTHON to a Python 3.12 interpreter with pip.' >&2
    exit 2
fi
detail_runtime_python="${ROBOSCENARIO_DETAIL_RUNTIME_PYTHON:-$detail_root/../robogogogo/runs/workbench/.venv-robocasa/bin/python}"
if [[ -x "$detail_runtime_python" ]]; then
    detail_install_version="$("$detail_python" -c 'import sys; print(sys.version_info[:2])')"
    detail_runtime_version="$("$detail_runtime_python" -c 'import sys; print(sys.version_info[:2])')"
    if [[ "$detail_install_version" != "$detail_runtime_version" ]]; then
        printf '%s\n' 'Use an installer Python with the same major/minor version as the native renderer runtime.' >&2
        exit 2
    fi
fi
# Keep the working MuJoCo environment untouched. Its Python reads this optional
# library directory only when a detailed snapshot is requested.
"$detail_python" -m pip install --upgrade --target "$detail_lib" --no-deps \
    mitsuba==3.9.1 drjit==1.5.0 pyoidn==2.5.1.0 cffi==2.1.1 pycparser==3.12
printf 'Detailed renderer installed in %s\n' "$detail_lib"
