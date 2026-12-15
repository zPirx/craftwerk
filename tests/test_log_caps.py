"""Log buffers and views are capped, a pane can clear its log, and the server-log source label takes real colours."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_a_buffer_keeps_its_newest_lines_under_the_cap(monkeypatch):
    from craftwerk.ui_qt.shared import logs

    monkeypatch.setattr(logs, "MAX_BUFFER_CHARS", 1000)
    m = logs.LogManager()
    for i in range(500):
        m.append("LLM Server Log", "line %04d" % i)
    buf = m.buffers["LLM Server Log"]
    assert len(buf) <= 1000
    assert buf.startswith("line ") and buf.endswith("line 0499\n")
    m.clear("LLM Server Log")
    assert m.buffers["LLM Server Log"] == ""


def test_a_pane_caps_its_view_and_clears_its_log():
    from PySide6.QtWidgets import QApplication
    from craftwerk.ui_qt.components import logs as panel
    from craftwerk.ui_qt.shared import global_logs, theme

    QApplication.instance() or QApplication([])
    pane = panel.DynamicLogPane("LLM Server Log")
    assert pane.text.maximumBlockCount() == panel.MAX_VIEW_LINES
    global_logs.append("LLM Server Log", "server says hi")
    assert "server says hi" in pane.text.toPlainText()
    pane.clear_btn.click()
    assert pane.text.toPlainText() == "" and global_logs.buffers["LLM Server Log"] == ""
    pane._update_src_lbl()
    style = pane.src_lbl.styleSheet()
    assert "{theme" not in style and any(c in style for c in (theme.GOOD, theme.LINK_ALT, theme.FG_FAINT))
