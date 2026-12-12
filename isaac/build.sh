#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
uv="${UV:-../robogogogo/.venv-workbench/bin/uv}"
if [[ ! -x "$uv" ]]; then uv=uv; fi
python=runs/usd-build/bin/python
if [[ ! -x "$python" ]]; then "$uv" venv --python 3.10 runs/usd-build; fi
"$uv" pip install --python "$python" usd-core==26.8 numpy==1.26.4 pillow==12.3.0
for mode in manual robot; do
    bash isaac/extract.sh "$mode"
done
for room in {living-room,bedroom,laundry}{,-robot}; do
    "$python" isaac/build.py "$room"
done
"$python" isaac/check.py
