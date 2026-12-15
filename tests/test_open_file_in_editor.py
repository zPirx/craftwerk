"""open_file_in_editor resolves a path once: relative to the project root, a missing file skipped and logged."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _controller(root):
    from craftwerk.ui_qt.agent_controller import AgentSessionController

    opened = []
    ws = SimpleNamespace(load_script=opened.append)
    tabs = SimpleNamespace(setCurrentWidget=lambda w: None)
    ctrl = SimpleNamespace(window=SimpleNamespace(workspace=ws, central_tabs=tabs), _project_root=lambda: str(root))
    ctrl._editor_preamble = lambda p: AgentSessionController._editor_preamble(ctrl, p)
    return ctrl, opened, AgentSessionController.open_file_in_editor


def test_relative_absolute_and_missing_paths(tmp_path):
    (tmp_path / "src").mkdir()
    f = tmp_path / "src" / "a.py"
    f.write_text("x")
    ctrl, opened, open_file = _controller(tmp_path)
    open_file(ctrl, "src/a.py")
    open_file(ctrl, str(f))
    open_file(ctrl, "src/missing.py")
    assert opened == [f, f]
