#!/usr/bin/env bash
set -euo pipefail
asset_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=household-qualification
exec bash "$asset_scripts/open-stocked-kitchen.sh" "$@"
