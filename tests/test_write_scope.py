"""The write scope round-trips through agent.json, keeps its other keys, and the engine honours each choice."""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("AGENTKERN_DB_PATH", str(tmp_path / "store.db"))
    (tmp_path / ".agentkern").mkdir()
    (tmp_path / ".agentkern" / "agent.json").write_text(json.dumps({"agent_name": "Ada"}))
    return tmp_path


def _engine_writes(root, path):
    from agentkern.tool_registry import registry

    roots = json.loads((root / ".agentkern" / "agent.json").read_text()).get("jail_roots")
    ctx = {
        "options": {"sandbox_jail": True, "jail_roots": roots, "project_root": str(root)},
        "project_root": str(root),
        "session_id": "s",
    }
    return not registry.execute("write_file", {"path": path, "content": "x = 1\n"}, ctx).is_error


def test_round_trip_and_the_engine(root):
    from craftwerk.ui_qt.shared import write_scope as ws

    assert ws.read_scope(root) == (ws.SANDBOX, ["test_agent", ".agentkern"], False)
    assert not _engine_writes(root, "src/a.py")
    assert ws.write_scope(root, ws.WHOLE) == []
    assert ws.read_scope(root) == (ws.WHOLE, [], True) and _engine_writes(root, "src/a.py")
    assert json.loads((root / ".agentkern" / "agent.json").read_text())["agent_name"] == "Ada"
    ws.write_scope(root, ws.FOLDERS, ws.parse_folders("lib, /etc, ../up, tests/"))
    assert ws.read_scope(root) == (ws.FOLDERS, ["lib", "tests"], True)
    assert _engine_writes(root, "lib/b.py") and not _engine_writes(root, "src/c.py")
    with pytest.raises(ValueError):
        ws.write_scope(root, ws.FOLDERS, [])


def test_the_editor():
    from PySide6.QtWidgets import QApplication
    from craftwerk.ui_qt.shared import write_scope as ws

    QApplication.instance() or QApplication([])
    ed = ws.WriteScopeEditor()
    ed.set_scope(ws.FOLDERS, ["src"])
    assert ed.value() == (ws.FOLDERS, ["src"]) and ed.folders.isVisibleTo(ed)
    fired = []
    ed.changed.connect(lambda: fired.append(1))
    ed.combo.setCurrentIndex(ed.combo.findData(ws.WHOLE))
    assert ed.value() == (ws.WHOLE, []) and fired == [1] and not ed.folders.isVisibleTo(ed)
