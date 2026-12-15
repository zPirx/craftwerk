"""An eviction that takes content out of the context shows a chat line naming its tokens; a pin is never greyed."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _fire(data):
    from craftwerk.ui_qt import agent_controller as ac

    calls = []
    page = NS(runJavaScript=calls.append)

    class C(ac.AgentSessionController):
        def __init__(self):
            self.window = NS(chat_panel=NS(web_view=NS(page=lambda: page)))

    C().handle_agent_event(NS(type="hygiene_report", data=data))
    return calls


def test_a_size_cap_shows_a_line_and_greys_its_containers():
    calls = _fire({"action": "size_cap_store", "count": 2, "tokens": 23100, "evicted_tcids": ["a", "b"]})
    assert calls[0].startswith("appendSystem(") and "2 oversized tool result(s) auto-evicted (23.1k tokens)" in calls[0]
    assert sum("markToolEvicted" in c for c in calls) == 2


def test_a_pin_is_not_greyed_and_a_sweep_stays_quiet():
    assert _fire({"action": "keep_result", "count": 1, "evicted_tcids": ["a"]}) == []
    calls = _fire({"action": "ephemeral_sweep", "count": 1, "tokens": 40, "evicted_tcids": ["c"]})
    assert calls == [
        'if(window.markToolEvicted) markToolEvicted("c", "[auto-collapsed: transient introspection result]");'
    ]


def test_an_old_engine_report_still_reads():
    from craftwerk.ui_qt.agent_controller import _hygiene_chat_line

    assert "(" not in _hygiene_chat_line({"action": "size_cap", "count": 1}).split("auto-evicted")[1].split("-")[0]
    assert _hygiene_chat_line({"action": "window_ok", "count": 32768}) is None
