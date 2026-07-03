"""642/644: concert subscribe; priority spill drops low-priority, keeps high, never empty."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from dev_center.ui_qt.shared.responsive_bar import ResponsiveBar
from dev_center.ui_qt.shared.responsive_container import ResponsiveContainer

_app = QApplication.instance() or QApplication([])

def test_subscribe_concert():
    c = ResponsiveContainer()
    a = ResponsiveBar(); b = ResponsiveBar()
    a.add_button(["expand selected", "exp sel"]); b.add_button(["add context", "+ ctx"])
    c.add(a); c.add(b); a.subscribe_to(c); b.subscribe_to(c)
    assert a._driven and b._driven

def test_priority_spill():
    bar = ResponsiveBar()
    keep = bar.add_button(["A"], priority=100)
    drop = bar.add_button(["BBBBBBBB"], priority=1)
    bar._apply_layout(120)  # fits one button (~91), not both -> low-priority spills
    assert keep.isVisibleTo(bar)
    assert not drop.isVisibleTo(bar)

def test_never_empty():
    bar = ResponsiveBar()
    a = bar.add_button(["A"], priority=1); b = bar.add_button(["B"], priority=1)
    bar._apply_layout(1)  # impossibly tight -> still keeps highest-priority one
    assert sum(x.isVisibleTo(bar) for x in (a, b)) >= 1

def test_overflow_menu():
    bar = ResponsiveBar()
    hits = []
    bar.add_button(["A"], priority=100)
    bar.add_button(["BBBBBBBB"], priority=1, on_click=lambda: hits.append(1))
    bar._apply_layout(120)          # spill low-priority -> menu appears
    assert bar._overflow is not None and bar._overflow.isVisibleTo(bar)
    assert bar._menu.actions()       # spilled action listed
    bar._apply_layout(9999)         # all fit -> menu hidden
    assert not bar._overflow.isVisibleTo(bar)
