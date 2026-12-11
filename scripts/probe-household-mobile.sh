#!/usr/bin/env bash
set -euo pipefail
probe_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=household-mobile-probe
export NUMBA_DISABLE_JIT="${NUMBA_DISABLE_JIT:-1}"
exec bash "$probe_scripts/open-stocked-kitchen.sh" audit "$@"
