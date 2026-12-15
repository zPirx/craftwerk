"""A deferred diff answers the agent, survives a new panel, applies only onto its original text, and discards."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("AGENTKERN_DB_PATH", str(tmp_path / "store.db"))
    return tmp_path


def _panel():
    from PySide6.QtWidgets import QApplication
    from craftwerk.ui_qt.components.diff import DiffPanel
    from types import SimpleNamespace

    QApplication.instance() or QApplication([])
    return DiffPanel(SimpleNamespace(settings={}, save=lambda: None))


def test_defer_restart_apply(project):
    from agentkern.session_store import deferred_diffs
    from craftwerk.ui_qt.shared.deferred_diffs import DEFER_REASON

    (project / "a.py").write_text("old\n")
    answers = []
    p = _panel()
    p.enqueue_diff("a.py", "old\n", "new\n", "write_file", lambda *a: answers.append(a))
    p._defer_diff()
    assert answers == [(False, DEFER_REASON)]
    assert p.list_widget.item(0).text().startswith("⏸") and len(deferred_diffs()) == 1
    again = _panel()
    assert [i["path"] for i in again.queue] == ["a.py"]
    again.list_widget.setCurrentRow(0)
    again._apply_current()
    assert (project / "a.py").read_text() == "new\n" and deferred_diffs() == [] and again.queue == []


def test_a_changed_file_refuses_and_discard_closes(project):
    from agentkern.session_store import deferred_diffs

    (project / "b.py").write_text("old\n")
    p = _panel()
    p.enqueue_diff("b.py", "old\n", "new\n", "write_file", lambda *a: None)
    p._defer_diff()
    (project / "b.py").write_text("edited by hand\n")
    p._apply_current()
    assert (project / "b.py").read_text() == "edited by hand\n" and "changed since" in p.status_lbl.text()
    assert len(p.queue) == 1 and len(deferred_diffs()) == 1
    p._discard_current()
    assert p.queue == [] and deferred_diffs() == []


def test_a_path_outside_the_project_is_refused(project):
    from craftwerk.ui_qt.shared.deferred_diffs import target

    assert target("../x.py", project) is None and target("/etc/passwd", project) is None
    assert target("sub/x.py", project) == project / "sub" / "x.py"
