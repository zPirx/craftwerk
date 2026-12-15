"""A finished roll-up refreshes the token counter and the inspector, as a finished fold does."""

import os
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_rollup_done_refreshes_counter_and_inspector():
    from craftwerk.ui_qt.agent_controller import AgentSessionController

    ctrl = AgentSessionController.__new__(AgentSessionController)
    calls = []
    ctrl.window = types.SimpleNamespace(chat_panel=types.SimpleNamespace(set_running=lambda on: None))
    ctrl.service = object()
    ctrl._refresh_token_counter = lambda use_server_exact=True: calls.append("counter")
    ctrl.refresh_token_inspector = lambda: calls.append("inspector")
    ctrl._on_l2_rollup_done({"folded_count": 3, "covers_from_seq": 1, "covers_to_seq": 9})
    assert ctrl.service is None and calls == ["counter", "inspector"]
