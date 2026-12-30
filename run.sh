#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
venv="$root/.venv"
if [ ! -f "$venv/pyvenv.cfg" ] || [ ! -x "$venv/bin/python" ]; then
    echo "AnchorLab is not installed. Run sh setup/setup.sh first." >&2
    exit 1
fi
exec "$venv/bin/python" -I -m anchorlab "$@"
