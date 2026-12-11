#!/usr/bin/env bash
set -euo pipefail
room_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$room_scripts/open-bedroom-current.sh" "$@"
