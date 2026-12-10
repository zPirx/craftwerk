#!/bin/bash
# fetch_monaco: download the pinned Monaco editor into ~/.config/craftwerk/cache, as Settings -> Update Monaco does.
# Run it once on a fresh clone; it uses the venv python when one exists.
cd "$(dirname "$0")/.." || exit 1
PY=python3
[ -x venv/bin/python ] && PY=venv/bin/python
PYTHONPATH=src exec "$PY" -m craftwerk.monaco_assets "$@"
