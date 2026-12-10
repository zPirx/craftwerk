#!/bin/bash
# --here: run in the current terminal (no konsole spawn); also the internal
# flag the konsole child uses. --debug: CDP on :9223 (tools/jseval.py).
# All output tees to .craftwerk/logs/last_run.log; konsole HOLDS on non-zero exit.
# --detach (anywhere in the arguments): no terminal; the app runs in the background,
# its output goes to .craftwerk/logs/last_run.log, and run.sh returns at once.
DETACH=0
_args=()
for _a in "$@"; do
  if [[ "$_a" == "--detach" ]]; then DETACH=1; else _args+=("$_a"); fi
done
set -- "${_args[@]}"
if [[ "$DETACH" == 1 ]]; then
    [[ "$1" == "--here" ]] && shift
elif [[ "$1" != "--here" ]]; then
    konsole --workdir "$(pwd)" -e "$(realpath "$0")" --here "$@" &
    exit 0
else
    shift  # drop --here
fi
if [[ -z "$VIRTUAL_ENV" ]]; then
    if [ -f "venv/bin/activate" ]; then
        source venv/bin/activate
    else
        echo "⚠️  Error: venv not found! Please create it first."
        exit 1
    fi
fi
for _a in "$@"; do
  if [[ "$_a" == "--debug" ]]; then
    export CW_DEBUG_PORT=9223  # 1077: exported so the app process can show the dbg badge
    echo ">> remote debugging on http://127.0.0.1:9223 (tools/jseval.py)"
  fi
done
set -- "${@/--debug/}"
export QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-gpu-compositing${CW_DEBUG_PORT:+ --remote-debugging-port=$CW_DEBUG_PORT --remote-allow-origins=*}"
mkdir -p .craftwerk/logs
if [[ "$DETACH" == 1 ]]; then
    setsid python -X faulthandler run.py "$@" > .craftwerk/logs/last_run.log 2>&1 < /dev/null &
    echo ">> detached: pid $! - log .craftwerk/logs/last_run.log"
    exit 0
fi
python -X faulthandler run.py "$@" 2>&1 | tee .craftwerk/logs/last_run.log
rc=${PIPESTATUS[0]}
if [[ $rc -ne 0 ]]; then
    echo ""
    echo "❌ app exited rc=$rc — full log: .craftwerk/logs/last_run.log"
    read -rp "press Enter to close..."
fi
