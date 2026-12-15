"""The controller's worker-thread lists drop finished threads, so a long session does not hold one per turn."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


class _Thread:
    def __init__(self, finished):
        self.finished = finished

    def isFinished(self):
        return self.finished


def test_twenty_refreshes_leave_only_the_running_thread():
    from craftwerk.ui_qt.agent_controller import AgentSessionController

    holder = type("Holder", (), {})()
    threads = [_Thread(False) for _ in range(20)]
    for th in threads:
        AgentSessionController._hold_thread(holder, "_tok_threads", th)
        th.finished = True
    threads[-1].finished = False
    AgentSessionController._hold_thread(holder, "_tok_threads", _Thread(False))
    assert len(holder._tok_threads) == 2


def test_every_site_uses_the_helper():
    ui = Path(__file__).resolve().parents[1] / "src/craftwerk/ui_qt"
    src = "\n".join(p.read_text() for p in [ui / "agent_controller.py", *sorted((ui / "agent").glob("*.py"))])
    assert "._tok_threads.append(" not in src and "._insp_threads.append(" not in src
    assert src.count('self._hold_thread("_tok_threads", th)') == 2
    assert src.count('self._hold_thread("_insp_threads", th)') == 1
