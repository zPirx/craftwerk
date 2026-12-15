"""handle_agent_event dispatches each event type to its one _ev_<type> handler, and ignores a type with none."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

HANDLED = [
    "agent_error",
    "batch_end",
    "batch_start",
    "compaction_end",
    "compaction_noop",
    "compaction_pp",
    "compaction_progress",
    "compaction_start",
    "compaction_status",
    "context_tokens",
    "discipline_report",
    "hygiene_report",
    "l2_suggestion",
    "message_end",
    "message_start",
    "message_update",
    "pp_progress",
    "skill_end",
    "skill_start",
    "thinking_state",
    "tool_arg",
    "tool_execution_end",
    "tool_execution_start",
    "tool_start",
    "turn_end",
]


def _controller(calls):
    from craftwerk.ui_qt import agent_controller as ac

    page = NS(runJavaScript=calls.append)

    class C(ac.AgentSessionController):
        def __init__(self):
            self.window = NS(chat_panel=NS(web_view=NS(page=lambda: page)))

    return C()


def test_every_handled_type_has_one_handler():
    from craftwerk.ui_qt.agent_controller import AgentSessionController

    found = sorted(n[4:] for n in dir(AgentSessionController) if n.startswith("_ev_"))
    assert found == HANDLED


def test_events_reach_their_handler():
    calls = []
    c = _controller(calls)
    c.handle_agent_event(NS(type="batch_start", data={"count": 2, "names": ["a"]}))
    c.handle_agent_event(NS(type="message_start", data=NS(id="m1")))
    c.handle_agent_event(NS(type="no_such_event", data={"x": 1}))
    assert calls == ['startBatch(2, ["a"]);', 'window._pendingAssistantId = "m1";', "startAssistant();"]
