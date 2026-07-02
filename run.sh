#!/bin/bash
# --here: run in the current terminal (no konsole spawn); also the internal
# flag the konsole child uses. --debug: CDP on :9222 (tools/jseval.py).
# All output tees to .dev_center/logs/last_run.log; konsole HOLDS on non-zero exit.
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
mkdir -p .dev_center/logs
python -X faulthandler run.py "$@" 2>&1 | tee .dev_center/logs/last_run.log
rc=${PIPESTATUS[0]}
if [[ $rc -ne 0 ]]; then
    echo ""
    echo "❌ app exited rc=$rc — full log: .dev_center/logs/last_run.log"
    read -rp "press Enter to close..."
fi
