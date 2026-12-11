#!/usr/bin/env bash
set -euo pipefail
cleanup_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=household-cleanup-recording
export NUMBA_DISABLE_JIT="${NUMBA_DISABLE_JIT:-1}"
exec bash "$cleanup_scripts/open-stocked-kitchen.sh" "$@"
