"""The thinking state line names what a send uses, shows only while its debug channel is on, and one default rules."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _ctrl(settings):
    from PySide6.QtWidgets import QApplication, QLabel
    from craftwerk.ui_qt.agent_controller import AgentSessionController

    QApplication.instance() or QApplication([])
    win = SimpleNamespace(app_config=SimpleNamespace(settings=settings), thinking_lbl=QLabel())
    c = SimpleNamespace(window=win, _dropped_thinking_ids={"a", "b"}, _kept_thinking_ids={"c"})
    c.thinking_debug_label = lambda: AgentSessionController.thinking_debug_label(c)
    return c, AgentSessionController


def test_the_label_names_the_state():
    c, _ = _ctrl({"enable_thinking": True})
    assert c.thinking_debug_label() == "think on · history sent · 2 dropped · 1 kept"
    c.window.app_config.settings.update(enable_thinking=False, strip_thinking_from_history=True)
    assert c.thinking_debug_label() == "think off · history stripped · 2 dropped · 1 kept"


def test_the_label_follows_the_debug_channel(monkeypatch):
    from agentkern import debug

    c, cls = _ctrl({})
    monkeypatch.setattr(debug, "is_enabled", lambda ch: False)
    cls.refresh_thinking_label(c)
    assert not c.window.thinking_lbl.isVisibleTo(None) and c.window.thinking_lbl.text() == ""
    monkeypatch.setattr(debug, "is_enabled", lambda ch: ch == "thinking")
    cls.refresh_thinking_label(c)
    assert c.window.thinking_lbl.text().startswith("think on")


def test_one_declared_default():
    agent = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "src/craftwerk/ui_qt/agent").glob("*.py"))
    settings = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "src/craftwerk/ui_qt/components/settings").glob("*.py"))
    for rel in ("src/craftwerk/ui_qt/agent_controller.py", *agent, "src/craftwerk/ui_qt/components/chat.py", *settings):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "'strip_thinking_from_history', False" not in text and '"strip_thinking_from_history", False' not in text
