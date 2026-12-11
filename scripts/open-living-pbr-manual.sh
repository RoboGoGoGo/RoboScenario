#!/usr/bin/env bash
set -euo pipefail
pbr_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export ROBOSCENARIO_PBR_ROOM_MODE=manual
exec bash "$pbr_scripts/open-living-pbr.sh" "$@"
