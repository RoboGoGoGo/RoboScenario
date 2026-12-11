#!/usr/bin/env bash
set -euo pipefail
room_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_NATIVE_ROOM=household-robot
exec bash "$room_scripts/open-stocked-kitchen.sh" "$@"
