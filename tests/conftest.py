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
