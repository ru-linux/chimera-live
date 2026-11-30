#!/bin/sh
# Stage 3 release: default to the minimal console ISO. No stale stamp shortcuts.
set -eu
SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
[ "${1:-}" != -- ] || shift
exec "$SCRIPT_DIR/mklive.sh" -P minimal "$@"
