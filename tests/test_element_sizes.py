"""Element sizes: a floor raises a button to its px, 0 leaves the font in charge, the scrollbar width follows."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_the_rules():
    from craftwerk.ui_qt.main_window_styles import elem_qss

    q = elem_qss({"button_size": 40, "tab_size": 0, "tree_row_size": 22, "scrollbar_size": 14})
    assert "QPushButton { min-height: 40px; }" in q and "QTabBar::tab" not in q
    assert "QTreeView::item, QListView::item { min-height: 22px; }" in q and "width: 14px" in q
    assert "width: 9px" in elem_qss({})


def test_a_floor_reaches_a_button():
    from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget
    from craftwerk.ui_qt.main_window_styles import elem_qss

    QApplication.instance() or QApplication([])
    host = QWidget()
    btn = QPushButton("x", host)
    QVBoxLayout(host).addWidget(btn)
    host.setStyleSheet(elem_qss({"button_size": 40}))
    host.ensurePolished()
    btn.ensurePolished()
    assert btn.sizeHint().height() >= 40
    host.setStyleSheet(elem_qss({"button_size": 0}))
    btn.ensurePolished()
    assert btn.sizeHint().height() < 40
