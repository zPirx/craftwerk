"""Headless panel driver: builds CraftwerkWindow offscreen on a scripted model, with no network and no real store.

Each case runs in a child process whose HOME and AGENTKERN_PROJECT_ROOT are temporary, since craftwerk reads its global
folder at import; run_case starts that child, and the child runs a case of CASES and prints its result as JSON.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NETWORK_CALLS = []


def _guard_network():
    """Fail every urlopen fast and count it, so a case proves it stayed offline."""
    import urllib.request

    def refuse(url, *a, **k):
        NETWORK_CALLS.append(str(getattr(url, "full_url", url)))
        raise OSError("the panel driver refuses the network")
    urllib.request.urlopen = refuse


def open_window(project):
    """Build CraftwerkWindow on project offscreen -> (app, window)."""
    _guard_network()
    sys.path.insert(0, str(ROOT / "src"))
    from craftwerk.engine_host import wire_agentkern
    wire_agentkern()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from craftwerk.ui_qt.main_window import CraftwerkWindow
    return app, CraftwerkWindow(Path(project))


def spin(app, until, timeout=20.0):
    """Process events until until() is true or timeout seconds pass -> whether it became true."""
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.02)
    return False


def close(app, window, timeout_ms=10000):
    """Close window and wait until no QThread has run for 0.3 s, since Qt aborts a process exiting under a live one."""
    import gc
    from PySide6.QtCore import QThread
    window.close()
    end, quiet_since = time.time() + timeout_ms / 1000, None
    while time.time() < end:
        app.processEvents()
        running = [o for o in gc.get_objects() if isinstance(o, QThread) and o.isRunning()]
        for thread in running:
            thread.wait(1000)
        if running:
            quiet_since = None
        elif quiet_since is None:
            quiet_since = time.time()
        elif time.time() - quiet_since >= 0.3:
            return
        time.sleep(0.02)
    raise AssertionError("QThreads still running " + str(timeout_ms) + " ms after the window closed")


def chat_turn(app, window, text, turns):
    """Send text through the chat panel with the model scripted by turns -> whether the agent thread finished."""
    from agentkern import ai_client
    from agentkern.harness.driver import ScriptedLLM
    ai_client.stream_llama = ScriptedLLM([[tuple(ev) for ev in turn] for turn in turns])
    window.chat_panel.input_box.setPlainText(text)
    window.send_message()
    ctrl = window.agent_controller
    return spin(app, lambda: getattr(ctrl, "agent_thread", None) is not None and ctrl.agent_thread.isFinished())


def _stored_turns(project):
    import sqlite3
    db = Path(project) / ".agentkern" / "session_store.db"
    if not db.exists():
        return []
    with sqlite3.connect("file:" + str(db) + "?mode=ro", uri=True) as c:
        return [r[0] for r in c.execute("select c.role from chat_turns c join events e on e.id = c.event_id order by e.seq")]


def case_build(project):
    app, window = open_window(project)
    built = window.chat_panel is not None and window.agent_controller is not None
    close(app, window)
    return {"built": built}


def case_chat_turn(project):
    app, window = open_window(project)
    t0 = time.time()
    finished = chat_turn(app, window, "say hello", [[["text", "hello from the script"]]])
    waited = round(time.time() - t0, 2)
    close(app, window)
    roles = _stored_turns(project)
    return {"finished": finished, "waited": waited, "roles": roles}


def case_quit_after_turn(project):
    """Quit right after a turn through closeEvent alone, as a user would; the child must exit cleanly."""
    app, window = open_window(project)
    finished = chat_turn(app, window, "say hello", [[["text", "hello from the script"]]])
    window.close()
    app.processEvents()
    return {"finished": finished}


CASES = {"build": case_build, "chat_turn": case_chat_turn, "quit_after_turn": case_quit_after_turn}


def run_case(name, tmp):
    """Run case name in a child process on tmp/home and tmp/project -> its result dict, with network_calls."""
    home, project = Path(tmp) / "home", Path(tmp) / "project"
    home.mkdir(parents=True, exist_ok=True)
    project.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HOME=str(home), AGENTKERN_PROJECT_ROOT=str(project), QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([sys.executable, str(Path(__file__).resolve()), name, str(project)], env=env,
                       capture_output=True, text=True, timeout=120)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    if r.returncode != 0 or not lines:
        raise AssertionError("case " + name + " exited " + str(r.returncode) + ": " + r.stderr[-800:])
    return json.loads(lines[-1])


if __name__ == "__main__":
    result = CASES[sys.argv[1]](sys.argv[2])
    result["network_calls"] = NETWORK_CALLS
    print(json.dumps(result))
