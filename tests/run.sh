#!/bin/sh
# All generated fixtures live in temporary directories, never on host disks.
set -eu
SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
cd "$SCRIPT_DIR/.."
python3 tools/check_shell.py
python3 -m unittest discover -s tests -p 'test_*.py' -v
