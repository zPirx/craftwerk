"""Workshop rows move by their header, the order is saved, and a new panel mounts in the saved order."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _panel(settings):
    from PySide6.QtWidgets import QApplication, QWidget, QLabel
    from craftwerk.ui_qt.components.workshop import WorkshopPanel

    QApplication.instance() or QApplication([])

    class Host(QWidget):
        app_config = NS(settings=settings, save=lambda: None)

    host = Host()
    panel = WorkshopPanel(host)
    for t in ("A", "B", "C"):
        panel.add_section(t, QLabel(t))
    panel.add_section("D", QLabel("D"), beside="C")
    return host, panel


def test_move_saves_and_a_new_panel_restores():
    settings = {}
    _h, p = _panel(settings)
    assert p.row_titles() == ["A", "B", "D", "C"]
    p.move_row("C", 0)
    assert p.row_titles() == ["D", "C", "A", "B"] and settings["workshop_order"] == ["D", "C", "A", "B"]
    p.move_row("A", 2)
    assert p.row_titles() == ["D", "C", "B", "A"]
    _h2, again = _panel(settings)
    assert again.row_titles() == ["D", "C", "B", "A"]


def test_a_drop_lands_by_position():
    from PySide6.QtWidgets import QApplication

    host, p = _panel({})
    host.resize(400, 800)
    host.show()
    p.resize(400, 800)
    QApplication.processEvents()
    a = p.section("A")
    below_b = p.section("B").mapToGlobal(p.section("B").rect().bottomLeft()).y() + 1
    p._drop_row(a, below_b)
    assert p.row_titles() == ["B", "A", "D", "C"]
