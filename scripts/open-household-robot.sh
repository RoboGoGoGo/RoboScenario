#!/usr/bin/env bash
set -euo pipefail
viewer_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=household-robot-view
export NUMBA_DISABLE_JIT="${NUMBA_DISABLE_JIT:-1}"
exec bash "$viewer_scripts/open-stocked-kitchen.sh" "$@"
