"""651: ResponsiveHeader collapses low-priority columns by width class; col 0 kept."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QTreeWidget, QTreeWidgetItem
from dev_center.ui_qt.shared.responsive_header import ResponsiveHeader

_app = QApplication.instance() or QApplication([])

def _tree():
    t = QTreeWidget(); t.setColumnCount(4)
    t.setHeaderLabels(["name", "size", "mtime", "kind"])
    QTreeWidgetItem(t, ["a", "1", "x", "py"])
    return t

def test_full_shows_all():
    t = _tree()
    h = ResponsiveHeader(t, {1: 10, 2: 5, 3: 1})
    h.apply('full')
    assert not any(t.isColumnHidden(c) for c in range(4))

def test_compact_hides_lowest():
    t = _tree()
    h = ResponsiveHeader(t, {1: 10, 2: 5, 3: 1})
    h.apply('compact')
    assert t.isColumnHidden(3)          # priority 1 -> first to go
    assert not t.isColumnHidden(0)      # name never hidden

def test_min_hides_more():
    t = _tree()
    h = ResponsiveHeader(t, {1: 10, 2: 5, 3: 1})
    h.apply('min')
    assert not t.isColumnHidden(0)
    assert sum(t.isColumnHidden(c) for c in range(4)) >= 2
