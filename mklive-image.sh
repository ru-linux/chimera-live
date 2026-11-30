#!/bin/sh
# Compatibility entry point; -b selects one of the two ru-linux profiles.
set -eu
SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
PROFILE=minimal
while getopts 'b:' opt; do
    case "$opt" in b) PROFILE=$OPTARG ;; *) exit 1 ;; esac
done
shift $((OPTIND - 1))
exec "$SCRIPT_DIR/mklive.sh" -P "$PROFILE" "$@"
