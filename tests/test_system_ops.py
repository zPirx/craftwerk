"""System commands run off the GUI thread with a timeout, and their results arrive on the GUI thread."""

import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, results, seconds=10.0):
    end = time.time() + seconds
    while not results and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    for _ in range(20):
        app.processEvents()
    return results


def test_a_result_arrives_on_the_gui_thread():
    from craftwerk.ui_qt.shared import system_ops

    app = _app()
    got = []
    system_ops.run_system_op(["cat"], 5, lambda r: got.append((r, threading.current_thread())), stdin="hello")
    res, thread = _wait(app, got)[0]
    assert res.ok and res.out == "hello"
    assert thread is threading.main_thread()


def test_a_hung_command_reports_a_timeout_without_blocking():
    from craftwerk.ui_qt.shared import system_ops

    app = _app()
    got = []
    t0 = time.time()
    system_ops.run_system_op(["sleep", "30"], 0.3, got.append)
    assert time.time() - t0 < 0.2
    res = _wait(app, got)[0]
    assert res.timed_out and not res.ok and "timed out" in res.message()


def test_a_missing_program_reports_its_error():
    from craftwerk.ui_qt.shared import system_ops

    res = system_ops.run_blocking(["no-such-program-zz"], 1)
    assert not res.ok and res.error


def test_the_threads_are_released_once_finished():
    from craftwerk.ui_qt.shared import system_ops

    app = _app()
    got = []
    for _ in range(5):
        system_ops.run_system_op(["true"], 5, got.append)
    end = time.time() + 10
    while (len(got) < 5 or system_ops._LIVE) and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert len(got) == 5 and not system_ops._LIVE


def test_no_panel_runs_docker_or_pkexec_itself():
    settings = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "src/craftwerk/ui_qt/components/settings").glob("*.py"))
    for rel in (*settings, "src/craftwerk/ui_qt/project_picker.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for needle in ('"pkexec"', '"docker", "info"', '"docker", "build"', '"docker", "rmi"', "craftwerk_Dockerfile"):
            assert needle not in text, (rel, needle)
