"""Thumb buttons step back and forward through the tabs shown, and a new visit drops the forward steps."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_history_steps():
    from craftwerk.ui_qt.shared.tab_history import TabHistory
    h = TabHistory()
    for i in (0, 2, 1):
        h.visit(i)
    assert h.back() == 2 and h.back() == 0 and h.back() is None
    assert h.forward() == 2
    h.visit(3)
    assert h.forward() is None and h.back() == 2


def test_a_thumb_press_switches_the_tab():
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QMainWindow, QTabWidget, QWidget
    from craftwerk.ui_qt.shared.tab_history import ThumbNav
    app = QApplication.instance() or QApplication([])
    win = QMainWindow()
    tabs = QTabWidget()
    pages = [QWidget() for _ in range(3)]
    for i, page in enumerate(pages):
        tabs.addTab(page, str(i))
    win.setCentralWidget(tabs)
    nav = ThumbNav(win, tabs)
    app.installEventFilter(nav)
    try:
        tabs.setCurrentIndex(2)

        def press(button):
            ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(1, 1), QPointF(1, 1), button, button,
                             Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(pages[tabs.currentIndex()], ev)
        press(Qt.MouseButton.BackButton)
        assert tabs.currentIndex() == 0
        press(Qt.MouseButton.ForwardButton)
        assert tabs.currentIndex() == 2
    finally:
        app.removeEventFilter(nav)
