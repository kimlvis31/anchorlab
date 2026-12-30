#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -x "$here/../.venv/bin/python" ]; then
    exec "$here/../.venv/bin/python" -I "$here/install.py"
fi
exec python3 -I "$here/install.py"
