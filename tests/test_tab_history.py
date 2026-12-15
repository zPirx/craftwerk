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
    assert not nav.attach()  # no native window before the first show
    win.show()
    app.processEvents()
    assert nav.attach()
    tabs.setCurrentIndex(2)

    def press(button):
        ev = QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(1, 1), QPointF(1, 1), button, button, Qt.KeyboardModifier.NoModifier
        )
        return QApplication.sendEvent(win.windowHandle(), ev)

    press(Qt.MouseButton.BackButton)
    assert tabs.currentIndex() == 0
    press(Qt.MouseButton.ForwardButton)
    assert tabs.currentIndex() == 2
    win.close()


def test_no_application_wide_event_filter():
    """A Python filter on the application sees the object of every event, and PySide's wrapping of an object can
    re-enter it and segfault (w1-h1-g53); filter a widget or a QWindow instead."""
    import ast

    src = Path(__file__).resolve().parents[1] / "src"
    hits = []
    for f in src.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "installEventFilter"
            ):
                target = ast.unparse(node.func.value)
                if "instance()" in target or target in ("app", "qApp", "self.app", "QApplication"):
                    hits.append(f"{f.relative_to(src)}:{node.lineno} {target}")
    assert hits == []
