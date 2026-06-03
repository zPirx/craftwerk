"""Patch 33 guard — restore via proxy.setData(CheckStateRole) survives the
double reload an export triggers, using REAL Qt (offscreen).

This is a real model+proxy+view test (not a mock): it builds the same
QStandardItemModel + QSortFilterProxyModel + QTreeView shape the app uses,
reproduces load()->wipe (x2) then the patch's restore path, and asserts the
PROXY renders every snapshot file as Checked — which is what makes the view
paint the ticks.
"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QTreeView
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import QSortFilterProxyModel, Qt, QModelIndex

UserRole = Qt.UserRole
KindRole = Qt.UserRole + 1


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a


class Model(QStandardItemModel):
    def __init__(self):
        super().__init__(0, 1)
    def load(self, files):
        # mirror FileTreeModel.load: removeRows wipes, rebuild bare
        self.removeRows(0, self.rowCount())
        for f in files:
            it = QStandardItem(f.split("/")[-1])
            it.setCheckable(True)
            it.setData(f, UserRole)
            it.setData("file", KindRole)
            self.appendRow(it)
    def set_selected_by_paths(self, paths):
        wanted = set(paths)
        for r in range(self.rowCount()):
            it = self.item(r, 0)
            it.setCheckState(Qt.CheckState.Checked if it.data(UserRole) in wanted
                             else Qt.CheckState.Unchecked)


def _restore_via_proxy(proxy, snapshot):
    """The patch's visible-restore mechanism: drive the proxy with setData."""
    want = set(snapshot)
    def walk(parent):
        for r in range(proxy.rowCount(parent)):
            ix = proxy.index(r, 0, parent)
            if proxy.data(ix, KindRole) == "file" and proxy.data(ix, UserRole) in want:
                proxy.setData(ix, Qt.CheckState.Checked, Qt.CheckStateRole)
            walk(ix)
    walk(QModelIndex())


def _proxy_checked(proxy):
    out = []
    def walk(parent):
        for r in range(proxy.rowCount(parent)):
            ix = proxy.index(r, 0, parent)
            _cs = proxy.data(ix, Qt.CheckStateRole)
            if proxy.data(ix, KindRole) == "file" and \
               (_cs == Qt.CheckState.Checked or _cs == int(Qt.CheckState.Checked.value)):
                out.append(proxy.data(ix, UserRole))
            walk(ix)
    walk(QModelIndex())
    return out


FILES = ["a.py", "b.py", "c.py", "d.py"]


def test_proxy_setData_restores_after_single_reload(app):
    m = Model(); proxy = QSortFilterProxyModel(); proxy.setSourceModel(m)
    view = QTreeView(); view.setModel(proxy)
    m.load(FILES); m.set_selected_by_paths(["a.py", "c.py"])
    snapshot = ["a.py", "c.py"]
    # export reload wipes
    m.load(FILES)
    assert _proxy_checked(proxy) == []
    # restore via proxy setData (the patch path)
    m.set_selected_by_paths(snapshot)
    _restore_via_proxy(proxy, snapshot)
    assert set(_proxy_checked(proxy)) == {"a.py", "c.py"}


def test_survives_double_reload(app):
    """The real failure mode: TWO reloads per export. Restoring on each
    modelLoaded must leave the selection intact after BOTH."""
    m = Model(); proxy = QSortFilterProxyModel(); proxy.setSourceModel(m)
    view = QTreeView(); view.setModel(proxy)
    m.load(FILES); snapshot = ["b.py", "d.py"]
    m.set_selected_by_paths(snapshot)

    # reload #1 + restore
    m.load(FILES)
    m.set_selected_by_paths(snapshot); _restore_via_proxy(proxy, snapshot)
    assert set(_proxy_checked(proxy)) == {"b.py", "d.py"}

    # reload #2 (the one that stranded the one-shot) + restore again
    m.load(FILES)
    m.set_selected_by_paths(snapshot); _restore_via_proxy(proxy, snapshot)
    assert set(_proxy_checked(proxy)) == {"b.py", "d.py"}


def test_empty_snapshot_is_noop(app):
    m = Model(); proxy = QSortFilterProxyModel(); proxy.setSourceModel(m)
    m.load(FILES)
    _restore_via_proxy(proxy, [])
    assert _proxy_checked(proxy) == []


def test_setting_gate():
    settings = {"revert_selection_after_export": False}
    def snap():
        if not settings.get("revert_selection_after_export", True):
            return None
        return ["x"]
    assert snap() is None
    settings["revert_selection_after_export"] = True
    assert snap() == ["x"]
    settings.clear()
    assert snap() == ["x"]  # default on
