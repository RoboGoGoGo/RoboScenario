#!/usr/bin/env bash
set -euo pipefail
export ROBOSCENARIO_NATIVE_ROOM=current-bedroom
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/open-stocked-kitchen.sh" "$@"
