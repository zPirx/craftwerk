#!/bin/bash
# --here: run in the current terminal (no konsole spawn); also the internal
# flag the konsole child uses. --debug: CDP on :9222 (tools/jseval.py).
if [[ "$1" != "--here" ]]; then
    konsole --workdir "$(pwd)" -e "$(realpath "$0")" --here "$@" &
    exit 0
fi
shift  # drop --here
if [[ -z "$VIRTUAL_ENV" ]]; then
    if [ -f "venv/bin/activate" ]; then
        source venv/bin/activate
    else
        echo "⚠️  Error: venv not found! Please create it first."
        exit 1
    fi
fi
if [[ "$1" == "--debug" ]]; then
    shift
    export QTWEBENGINE_REMOTE_DEBUGGING=9222
    echo ">> remote debugging on http://127.0.0.1:9222 (tools/jseval.py)"
fi
export QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-gpu-compositing"
python run.py "$@"
