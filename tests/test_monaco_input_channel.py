"""WheelDelayFilter traces wheel and focus through one named debug channel, registered once, built only when on."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_the_channel_is_named_and_registered_at_import():
    from agentkern import debug
    from craftwerk.ui_qt.components import monaco

    assert monaco.CH_MONACO_INPUT in debug.registered_channels()
    text = (ROOT / "src/craftwerk/ui_qt/components/monaco.py").read_text(encoding="utf-8")
    assert "WHEEL2" not in text and "FOCUSIN" not in text and "PROBE" not in text


def test_a_focus_event_logs_only_when_the_channel_is_on(monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QApplication, QWidget
    from agentkern import debug
    from craftwerk.ui_qt.components import monaco

    QApplication.instance() or QApplication([])
    seen = []
    monkeypatch.setattr(debug, "log", lambda ch, msg: seen.append((ch, msg)))
    f = monaco.WheelDelayFilter({})
    w = QWidget()
    ev = QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason)
    monkeypatch.setattr(debug, "is_enabled", lambda ch: False)
    f.eventFilter(w, ev)
    monkeypatch.setattr(debug, "is_enabled", lambda ch: True)
    f.eventFilter(w, ev)
    assert seen == [("input", "focus in QWidget")]
