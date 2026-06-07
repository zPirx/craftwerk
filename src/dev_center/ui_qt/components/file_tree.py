"""File-tree models and custom tree views.

Extracted from components.py in patch 09. Holds:
  - ShiftClickTreeView / ShiftClickTreeWidget (range-select on shift-click)
  - FileTreeProxyModel (folders-above-files sorting)
  - FileTreeModel (the explorer's data model)
  - Native-icon helpers (cached QFileIconProvider)
"""

import os
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Qt, QFileInfo, QSortFilterProxyModel, QModelIndex, Signal,
)
from PySide6.QtGui import QStandardItemModel, QStandardItem, QColor
from PySide6.QtWidgets import (
    QTreeView, QTreeWidget, QFileIconProvider,
)

from dev_center.core.scanner import scan_files
from dev_center.ui_qt.shared.threads import _StoreScanThread  # patch309/D2a
from dev_center.ui_qt.shared import global_logs

class ShiftClickTreeView(QTreeView):
    """QTreeView with shift-click range select on checkable rows.

    Behavior (matches every file manager / mail client / IDE):
      - Plain click on a row → Qt's default behavior (toggles checkbox if
        the click hit the checkbox, selects the row otherwise).
      - Shift+click anywhere on a row → range-toggle from the last
        clicked row (the "anchor") to this row. Every checkable row in
        between gets set to the SAME state as the target's *current*
        state would have flipped to under a plain click. This means
        shift+clicking an unchecked row checks the whole range, and
        shift+clicking a checked row unchecks the whole range.

    The previous version tried to detect "click was on the checkbox
    sub-rect" via Qt's QStyle internals. That was brittle and silently
    failed across themes. This version doesn't care WHERE on the row
    the click landed — if Shift is held, the whole visible range gets
    toggled. Users expect this anyway.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self._anchor_index = None

    def mousePressEvent(self, event):
        from PySide6.QtCore import Qt as _Qt
        index = self.indexAt(event.pos())
        is_shift = bool(event.modifiers() & _Qt.KeyboardModifier.ShiftModifier)

        if index.isValid() and is_shift and self._anchor_index is not None:
            flags = self.model().flags(index)
            if flags & _Qt.ItemFlag.ItemIsUserCheckable:
                # Determine the target state by what a plain click on
                # `index` would have produced.
                current = self.model().data(index, _Qt.CheckStateRole)
                target_state = (_Qt.CheckState.Unchecked
                                if current == _Qt.CheckState.Checked
                                else _Qt.CheckState.Checked)
                self._bulk_set_between(self._anchor_index, index, target_state)
                # Don't move the anchor on shift-click — keeps the range
                # extensible. (Matches Windows Explorer behavior.)
                event.accept()
                return

        # Plain click — let Qt do its thing, then update the anchor.
        super().mousePressEvent(event)
        if index.isValid():
            self._anchor_index = index

    def _bulk_set_between(self, anchor, target, state):
        """Set every checkable visible row from anchor → target to `state`."""
        from PySide6.QtCore import Qt as _Qt
        ordered = []
        def walk(parent_index):
            rows = self.model().rowCount(parent_index)
            for r in range(rows):
                idx = self.model().index(r, 0, parent_index)
                ordered.append(idx)
                if self.isExpanded(idx):
                    walk(idx)
        # Root walk: use an invalid QModelIndex (rootIndex() is for sub-trees)
        walk(QModelIndex())

        def same(a, b):
            return (a.row() == b.row() and a.parent() == b.parent())
        try:
            ai = next(i for i, x in enumerate(ordered) if same(x, anchor))
            ti = next(i for i, x in enumerate(ordered) if same(x, target))
        except StopIteration:
            # Either anchor or target isn't currently visible (collapsed
            # parent etc). Fall back to single toggle.
            self.model().setData(target, state, _Qt.CheckStateRole)
            return
        lo, hi = sorted((ai, ti))
        for idx in ordered[lo:hi+1]:
            flags = self.model().flags(idx)
            if flags & _Qt.ItemFlag.ItemIsUserCheckable:
                self.model().setData(idx, state, _Qt.CheckStateRole)


class ShiftClickTreeWidget(QTreeWidget):
    """QTreeWidget twin of ShiftClickTreeView. Same UX: plain click does
    Qt's default thing; shift+click anywhere on a checkable row range-
    toggles every checkable row between the anchor and the target to a
    single state (the opposite of what the target currently has).

    Why a separate class: QTreeView + model uses QModelIndex; QTreeWidget
    holds QTreeWidgetItem references and is walked via item APIs. The
    two can be unified once the Diff Manager refactor lands and we
    extract a shared base. For now this is the simplest correct fix."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._anchor_item = None

    def mousePressEvent(self, event):
        from PySide6.QtCore import Qt as _Qt
        item = self.itemAt(event.pos())
        is_shift = bool(event.modifiers() & _Qt.KeyboardModifier.ShiftModifier)

        if item is not None and is_shift and self._anchor_item is not None:
            flags = item.flags()
            if flags & _Qt.ItemFlag.ItemIsUserCheckable:
                current = item.checkState(0)
                target_state = (_Qt.CheckState.Unchecked
                                if current == _Qt.CheckState.Checked
                                else _Qt.CheckState.Checked)
                self._bulk_set_between(self._anchor_item, item, target_state)
                # Keep the anchor where it is — same as ShiftClickTreeView.
                event.accept()
                return

        super().mousePressEvent(event)
        if item is not None:
            self._anchor_item = item

    def _bulk_set_between(self, anchor, target, state):
        from PySide6.QtCore import Qt as _Qt
        # Build the flat visible-order list of items, honoring expansion.
        ordered = []
        def walk(parent):
            n = parent.childCount() if parent is not self else self.topLevelItemCount()
            for i in range(n):
                ch = parent.child(i) if parent is not self else self.topLevelItem(i)
                ordered.append(ch)
                if ch.isExpanded():
                    walk(ch)
        walk(self)

        try:
            ai = ordered.index(anchor)
            ti = ordered.index(target)
        except ValueError:
            # Anchor or target collapsed away; fall back to single toggle.
            if target.flags() & _Qt.ItemFlag.ItemIsUserCheckable:
                target.setCheckState(0, state)
            return
        lo, hi = sorted((ai, ti))
        for it in ordered[lo:hi+1]:
            if it.flags() & _Qt.ItemFlag.ItemIsUserCheckable:
                it.setCheckState(0, state)


class FileTreeProxyModel(QSortFilterProxyModel):
    def lessThan(self, left, right):
        # Always fetch metadata from Column 0, regardless of which column is being sorted
        idx_left = left.sibling(left.row(), 0)
        idx_right = right.sibling(right.row(), 0)

        l_is_dir = self.sourceModel().data(idx_left, Qt.UserRole + 1) == "dir"
        r_is_dir = self.sourceModel().data(idx_right, Qt.UserRole + 1) == "dir"

        # 1. Always put folders above files
        if l_is_dir != r_is_dir:
            return l_is_dir if self.sortOrder() == Qt.SortOrder.AscendingOrder else r_is_dir

        # 2. Sort by name
        if self.sortColumn() == 0:
            l_name = self.sourceModel().data(idx_left, Qt.DisplayRole) or ""
            r_name = self.sourceModel().data(idx_right, Qt.DisplayRole) or ""
            # Strip out file counts like " (3)" so alphabetizing isn't broken
            l_str = re.sub(r' \(\d+\)$', '', str(l_name)).lower()
            r_str = re.sub(r' \(\d+\)$', '', str(r_name)).lower()
            return l_str < r_str

        return super().lessThan(left, right)


_ICON_PROVIDER = None


def _icon_for_path(path):
    """Return the OS-themed icon for a given file or directory path,
    via QFileIconProvider (the same machinery QFileSystemModel uses
    natively). Cached at module level."""
    global _ICON_PROVIDER
    if _ICON_PROVIDER is None:
        _ICON_PROVIDER = QFileIconProvider()
    return _ICON_PROVIDER.icon(QFileInfo(str(path)))


def _icon_for_kind(kind):
    """Return a generic fallback icon when no real path is available.
    kind is 'file' or 'folder'."""
    global _ICON_PROVIDER
    if _ICON_PROVIDER is None:
        _ICON_PROVIDER = QFileIconProvider()
    if kind == "folder":
        return _ICON_PROVIDER.icon(QFileIconProvider.IconType.Folder)
    return _ICON_PROVIDER.icon(QFileIconProvider.IconType.File)


class FileTreeModel(QStandardItemModel):
    selectionChanged = Signal(int)
    modelLoaded = Signal()
    def __init__(self, project_path, parent=None):
        super().__init__(0, 4, parent)
        self.project_path = Path(project_path)
        self.setHorizontalHeaderLabels(["Name", "Size", "Type", "Date Modified"])
        self._is_updating = False
        self.show_icons = True   # toggled by Settings → show_explorer_icons
        self.checked = set()  # patch313/D1b: mirror of checked file paths (additive; not yet source of truth)
        self.itemChanged.connect(self.on_item_changed)

    def load(self, apply_excludes=True):
        try:
            import traceback as _tb
            from dev_center.ui_qt.shared import global_logs as _gl
            _stk = "".join(_tb.format_stack(limit=4)[:-1]).strip().replace(chr(10), " <- ")
            _gl.trace("System Log",
                f"[SEL-TRACE] FileTreeModel.load (WIPE) rows={self.rowCount()} "
                f"caller={_stk[-300:]}")
        except Exception:
            pass
        # patch302: scan OFF the GUI thread; node-build runs on the main
        # thread in _build_tree (Qt items can't be built off-thread).
        # patch306: the wipe (removeRows) is NOT done here — it moved into
        # _build_tree so wipe+fill happen in one turn (no empty-tree flicker).
        if self.columnCount() == 0:
            self.setHorizontalHeaderLabels(["Name", "Size", "Type", "Date Modified"])
        _root = str(self.project_path)
        th = _StoreScanThread(
            lambda: scan_files(apply_excludes=apply_excludes, root=_root))
        th.scanned.connect(self._build_tree)
        self._scan_thread = th  # keep ref so it isn't GC'd mid-run
        th.start()

    def _build_tree(self, files):
        # patch302: MAIN-thread node build (the QStandardItem loop). Receives
        # the scanned list[Path] from the worker via the queued signal.
        if files is None:
            global_logs.append("System Log", "[ERROR] Scan returned no files.")
            files = []
        # patch306: wipe HERE, in the same synchronous turn as the repopulate
        # below — the view never paints the empty state between them.
        self.removeRows(0, self.rowCount())
        root_node = self.invisibleRootItem()
        dir_nodes = {"": root_node}

        for f in files:
            parts = f.parts
            current_path = ""
            parent_node = root_node
            for part in parts[:-1]:
                new_path = f"{current_path}/{part}" if current_path else part
                if new_path not in dir_nodes:
                    d_item = QStandardItem(part)
                    d_item.setCheckable(True)
                    d_item.setData(str(new_path), Qt.UserRole)
                    d_item.setData("dir", Qt.UserRole + 1)
                    if self.show_icons:
                        d_item.setIcon(_icon_for_path(self.project_path / new_path))
                    base_color = "#6e7681" if part.startswith('.') else "#d4d4d4"
                    d_item.setForeground(QColor(base_color))
                    fnt = d_item.font(); fnt.setBold(True); d_item.setFont(fnt)
                    d_date = ""
                    dir_path = self.project_path / new_path
                    if dir_path.exists():
                        d_date = datetime.fromtimestamp(dir_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                    parent_node.appendRow([d_item, QStandardItem(""), QStandardItem("Folder"), QStandardItem(d_date)])
                    dir_nodes[new_path] = d_item
                parent_node = dir_nodes[new_path]
                current_path = new_path

            f_item = QStandardItem(parts[-1])
            f_item.setCheckable(True)
            f_item.setData(str(f), Qt.UserRole)
            f_item.setData("file", Qt.UserRole + 1)
            if self.show_icons:
                f_item.setIcon(_icon_for_path(self.project_path / f))
            base_color = "#6e7681" if parts[-1].startswith('.') else "#d4d4d4"
            f_item.setForeground(QColor(base_color))

            full_path = self.project_path / f
            size_str = ""; date_str = ""
            if full_path.exists():
                stat = full_path.stat()
                size = stat.st_size
                for unit in ['B', 'KB', 'MB', 'GB']:
                    if size < 1024:
                        size_str = f"{size:.1f} {unit}"
                        break
                    size /= 1024
                date_str = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")

            type_str = f.suffix if f.suffix else "File"
            parent_node.appendRow([f_item, QStandardItem(size_str), QStandardItem(type_str), QStandardItem(date_str)])
        self.modelLoaded.emit()

    def on_item_changed(self, item):
        if self._is_updating: return
        if item.column() != 0: return

        # Handle Inline Rename
        old_path_str = item.data(Qt.UserRole)
        if old_path_str:
            import re
            old_base_name = old_path_str.split("/")[-1]
            new_text = item.text()
            new_base_name = re.sub(r' \(\d+\)$', '', new_text)

            if new_base_name != old_base_name and new_base_name != "":
                old_path = self.project_path / old_path_str
                new_path = old_path.parent / new_base_name
                if old_path.exists() and not new_path.exists():
                    try:
                        old_path.rename(new_path)
                        from PySide6.QtCore import QTimer
                        QTimer.singleShot(10, self.load)
                        return
                    except Exception as e:
                        from dev_center.ui_qt.shared import global_logs
                        global_logs.append("System Log", f"[ERROR] Rename failed: {e}")

                self._is_updating = True
                item.setText(old_base_name)
                self._is_updating = False
                return

        self._is_updating = True
        state = item.checkState()

        base_name = item.data(Qt.UserRole).split("/")[-1] if item.data(Qt.UserRole) else item.text()
        base_name = re.sub(r' \(\d+\)$', '', base_name)
        base_color = "#6e7681" if base_name.startswith('.') else "#d4d4d4"

        if item.data(Qt.UserRole + 1) == "file":
            color = "#79c0ff" if state == Qt.CheckState.Checked else base_color
            item.setForeground(QColor(color))
            self._sync_checked(item, state)  # patch313/D1b
        else:
            self._set_children_state(item, state)
            color = "#79c0ff" if state == Qt.CheckState.Checked else base_color
            item.setForeground(QColor(color))
            sel_count = self._count_checked_files(item)
            item.setText(f"{base_name} ({sel_count})" if sel_count > 0 else base_name)

        self._update_parents_upward(item)
        self._is_updating = False
        self.selectionChanged.emit(self.get_selected_count())

    def _set_children_state(self, parent_item, state):
        for i in range(parent_item.rowCount()):
            child = parent_item.child(i, 0)
            if child:
                child.setCheckState(state)
                if child.data(Qt.UserRole + 1) == "file":
                    self._sync_checked(child, state)  # patch313/D1b
                if state == Qt.CheckState.Checked: child.setForeground(QColor("#79c0ff"))
                elif state == Qt.CheckState.PartiallyChecked: child.setForeground(QColor("#d29922"))
                else:
                    base_name = child.data(Qt.UserRole).split("/")[-1] if child.data(Qt.UserRole) else child.text()
                    base_name = re.sub(r' \(\d+\)$', '', base_name)
                    base_color = "#6e7681" if base_name.startswith('.') else "#d4d4d4"
                    child.setForeground(QColor(base_color))
                if child.data(Qt.UserRole + 1) == "dir":
                    self._set_children_state(child, state)
                    _bn = child.data(Qt.UserRole).split("/")[-1] if child.data(Qt.UserRole) else child.text()
                    _bn = re.sub(r' \(\d+\)$', '', _bn)
                    _sc = self._count_checked_files(child)
                    child.setText(f"{_bn} ({_sc})" if _sc > 0 else _bn)

    def _update_parents_upward(self, item):
        parent = item.parent()
        if not parent: return
        total = parent.rowCount(); checked = 0; partial = 0
        for i in range(total):
            c_state = parent.child(i, 0).checkState()
            if c_state == Qt.CheckState.Checked: checked += 1
            elif c_state == Qt.CheckState.PartiallyChecked: partial += 1

        base_name = parent.data(Qt.UserRole).split("/")[-1] if parent.data(Qt.UserRole) else parent.text()
        base_name = re.sub(r' \(\d+\)$', '', base_name)
        base_color = "#6e7681" if base_name.startswith('.') else "#d4d4d4"

        if checked == total and total > 0: state = Qt.CheckState.Checked; color = QColor("#79c0ff")
        elif checked > 0 or partial > 0: state = Qt.CheckState.PartiallyChecked; color = QColor("#d29922")
        else: state = Qt.CheckState.Unchecked; color = QColor(base_color)

        parent.setCheckState(state)
        sel_count = self._count_checked_files(parent)
        parent.setText(f"{base_name} ({sel_count})" if sel_count > 0 else base_name)
        parent.setForeground(color)
        self._update_parents_upward(parent)

    def _sync_checked(self, item, state):  # patch313/D1b
        p = item.data(Qt.UserRole)
        if not p:
            return
        if state == Qt.CheckState.Checked:
            self.checked.add(p)
        else:
            self.checked.discard(p)

    def _count_checked_files(self, parent_item):
        count = 0
        for i in range(parent_item.rowCount()):
            child = parent_item.child(i, 0)
            if child.data(Qt.UserRole + 1) == "file" and child.checkState() == Qt.CheckState.Checked: count += 1
            elif child.data(Qt.UserRole + 1) == "dir": count += self._count_checked_files(child)
        return count

    def get_selected_files(self):
        selected = []
        def traverse(parent_item):
            for i in range(parent_item.rowCount()):
                child = parent_item.child(i, 0)
                if child.data(Qt.UserRole + 1) == "file" and child.checkState() == Qt.CheckState.Checked: selected.append(child.data(Qt.UserRole))
                elif child.data(Qt.UserRole + 1) == "dir": traverse(child)
        traverse(self.invisibleRootItem())
        return selected

    def get_selected_count(self): return len(self.get_selected_files())

    def select_all(self, state=Qt.CheckState.Checked):
        self._is_updating = True
        self._set_children_state(self.invisibleRootItem(), state)
        for i in range(self.invisibleRootItem().rowCount()):
            self._update_parents_upward(self.invisibleRootItem().child(i, 0))
        self._is_updating = False
        self.selectionChanged.emit(self.get_selected_count())

    def set_selected_by_paths(self, paths):  # patch33
        """Check exactly the file items whose stored path (Qt.UserRole) is in
        `paths`; uncheck the rest. Recomputes folder tri-state + colours,
        mirroring select_all. This restores the DATA; the export restore path
        also drives the proxy via setData so the VIEW repaints (see export.py).
        """
        wanted = {str(p) for p in (paths or [])}
        self.checked = set(wanted)  # patch313/D1b
        self._is_updating = True

        def walk(parent_item):
            for i in range(parent_item.rowCount()):
                child = parent_item.child(i, 0)
                if child is None:
                    continue
                kind = child.data(Qt.UserRole + 1)
                if kind == "file":
                    is_on = child.data(Qt.UserRole) in wanted
                    child.setCheckState(
                        Qt.CheckState.Checked if is_on else Qt.CheckState.Unchecked)
                    base_name = (child.data(Qt.UserRole).split("/")[-1]
                                 if child.data(Qt.UserRole) else child.text())
                    base_name = re.sub(r' \(\d+\)$', '', base_name)
                    base_color = "#6e7681" if base_name.startswith('.') else "#d4d4d4"
                    child.setForeground(
                        QColor("#79c0ff") if is_on else QColor(base_color))
                elif kind == "dir":
                    walk(child)

        walk(self.invisibleRootItem())
        for i in range(self.invisibleRootItem().rowCount()):
            self._update_parents_upward(self.invisibleRootItem().child(i, 0))
        self._is_updating = False
        self.selectionChanged.emit(self.get_selected_count())
