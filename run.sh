#!/bin/bash
if [[ -z "$VIRTUAL_ENV" ]]; then
    if [ -f "venv/bin/activate" ]; then
        source venv/bin/activate
    else
        echo "⚠️  Error: venv not found! Please create it first."
        exit 1
    fi
fi

# Pass all arguments to run.py using "$@"
# --debug: CDP remote-control on :9222 (tools/jseval.py drives the live UI)
if [[ "$1" == "--debug" ]]; then
    shift
    export QTWEBENGINE_REMOTE_DEBUGGING=9222
    echo ">> remote debugging on http://127.0.0.1:9222 (tools/jseval.py)"
fi
export QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-gpu-compositing"
python run.py "$@"
