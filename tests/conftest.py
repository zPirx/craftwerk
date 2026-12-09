"""Shared pytest fixtures for the dev-center test suite (patch 17).

Provides the session QApplication and convenience fixtures. Test doubles
live in tests/fakes.py.
"""

import os
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# Every test runs on a throwaway engine root unless it sets its own, so none opens the cwd store.
import tempfile
os.environ["AGENTKERN_PROJECT_ROOT"] = tempfile.mkdtemp(prefix="craftwerk-tests-")


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def fake_chat_panel():
    from fakes import FakeChatPanel
    return FakeChatPanel()


@pytest.fixture
def fake_diff_panel():
    from fakes import FakeDiffPanel
    return FakeDiffPanel()


# 1118: real-store leak guard (977/1105 scar). If any test writes the REAL
# .agentkern store instead of its tmp root, the suite fails loudly at teardown.
import sqlite3 as _sq1118
from pathlib import Path as _P1118
import pytest as _pt1118

_REAL_DB = _P1118(__file__).resolve().parent.parent / ".agentkern" / "session_store.db"

def _real_counts():
    if not _REAL_DB.exists():
        return None
    c = _sq1118.connect(f"file:{_REAL_DB}?mode=ro", uri=True)
    try:
        return tuple(c.execute(
            "SELECT (SELECT COUNT(*) FROM chat_turns),"
            "(SELECT COUNT(*) FROM events),"
            "(SELECT COUNT(*) FROM summaries),"
            "(SELECT COUNT(*) FROM findings)").fetchone())
    finally:
        c.close()

@_pt1118.fixture(scope="session", autouse=True)
def _real_store_leak_guard():
    before = _real_counts()
    yield
    after = _real_counts()
    assert after == before, (
        f"REAL STORE LEAK: a test wrote {_REAL_DB} "
        f"(before={before}, after={after}) - fixture tmp-redirect inert (977 class)")
