"""Context Presets panel — saved file-selection groups.

Holds ContextTreeItem (a QTreeWidgetItem sorting folders first) and ContextPanel.
"""

from pathlib import Path
import re
from datetime import datetime


# column 1 = Size, column 2 = Date Modified. Display strings;
# raw bytes/epoch are stashed at UserRole+1 for numeric column sorting.
_SORT_ROLE = 256 + 1  # Qt.ItemDataRole.UserRole + 1 (evaluated at import; Qt not yet imported here)


def _human_size(n):
    try:
        n = float(n)
    except Exception:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024.0 or unit == "GB":
            if unit == "B":
                return "%d B" % int(n)
            return "%.1f %s" % (n, unit)
        n /= 1024.0
    return ""


def _fmt_mtime(epoch):
    try:
        return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


from PySide6.QtCore import Qt, QTimer, QFileSystemWatcher, Signal
from PySide6.QtGui import QAction, QGuiApplication, QDesktopServices, QCursor
from PySide6.QtCore import QUrl
from qtflex import FloorCap
from PySide6.QtWidgets import (
    QTreeWidgetItem,
    QAbstractItemView,
    QMenu,
    QInputDialog,
    QMessageBox,
    QLabel,
)
from craftwerk.ui_qt.shared import theme

from .panel_base import BaseTreePanel
from .file_tree import ShiftClickTreeWidget, _icon_for_kind, _icon_for_path


class ContextTreeItem(QTreeWidgetItem):
    def __lt__(self, other):
        try:
            col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        except RuntimeError:
            col = 0  # the tree is being deleted; once per comparison, so no trace

        def kind_of(it):
            return (it.data(0, Qt.ItemDataRole.UserRole) or {}).get("kind", "")

        sk, ok = kind_of(self), kind_of(other)
        if sk != ok:
            desc = (
                self.treeWidget().header().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
                if self.treeWidget()
                else False
            )
            return (not (sk == "folder")) if desc else (sk == "folder")
        # numeric columns (Size/Date) carry a raw key at
        # _SORT_ROLE; compare those numerically when BOTH rows have one.
        sk_num = self.data(col, _SORT_ROLE)
        ok_num = other.data(col, _SORT_ROLE)
        if sk_num is not None and ok_num is not None:
            try:
                return float(sk_num) < float(ok_num)
            except Exception:
                pass
        return (self.text(col) or "").lower() < (other.text(col) or "").lower()


class ContextPanel(FloorCap, BaseTreePanel):
    # WHY: 229px min-hint floored the whole bottom dock column (737-744 class)
    FLOOR_W = 120

    presets_changed = Signal(set)
    summary_updated = Signal(str)

    def __init__(self, project_path, app_config):
        super().__init__(app_config, "context")
        self.project_path = Path(project_path)
        self.context_dir = self.project_path / ".craftwerk" / "context"
        self.context_dir.mkdir(parents=True, exist_ok=True)
        self._suspend_signals = False

        self.tree_view = ShiftClickTreeWidget()
        self.tree_view.setColumnCount(3)
        self.tree_view.setHeaderLabels(["Name", "Size", "Date Modified"])
        self.tree_view.setSortingEnabled(True)
        self.tree_view.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.tree_view.setStyleSheet(
            f"QTreeWidget {{ background-color: {theme.EDITOR_BG}; border: none; color: {theme.EDITOR_FG}; }} QTreeWidget::item {{ padding: 2px; }} QTreeWidget::item:hover {{ background-color: {theme.HAIRLINE}; }} QHeaderView::section {{ background-color: {theme.BG_DEEP}; color: {theme.FG_MUTE}; border: none; border-right: 1px solid {theme.HAIRLINE}; border-bottom: 1px solid {theme.HAIRLINE}; padding: 4px; }}"
        )

        self.tree_view.setEditTriggers(
            QAbstractItemView.EditTrigger.SelectedClicked | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.set_tree_widget(self.tree_view)

        self.btn_sel_all.clicked.connect(self._check_all)
        self.btn_clear.clicked.connect(self.clear_all)
        self.btn_expand.clicked.connect(self.tree_view.expandAll)
        self.btn_collapse.clicked.connect(self.tree_view.collapseAll)
        self.btn_exp_sel.clicked.connect(self._expand_selected)

        self.btn_new_group = self.create_action_btn("new group", "{theme.LINK_ALT}", "{theme.HIGHLIGHT}")
        self.btn_new_group.clicked.connect(self._create_new_group)

        self.ctx_btn_del = self.create_action_btn("delete (0)", theme.BAD, theme.BAD_HOVER)
        self.ctx_btn_del.clicked.connect(self._delete_selected)

        self.lbl_summary = QLabel("0 presets · 0 files")
        self.lbl_summary.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 10px; font-weight: normal;")
        self.f_ftr_layout.addWidget(self.lbl_summary)
        self.f_ftr_layout.addStretch()

        self.tree_view.header().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.header().customContextMenuRequested.connect(self._show_header_menu)
        self.tree_view.header().sectionResized.connect(self._persist_header)
        self.tree_view.itemChanged.connect(self._on_item_changed)
        self.tree_view.itemDoubleClicked.connect(self._on_double_click)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self.show_item_menu)

        self.refresh()
        self._install_watcher()
        self._init_done = True
        self.restore_header_state()

    def show_item_menu(self, pos):
        item = self.tree_view.itemAt(pos)
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QAction
        import shutil

        menu = QMenu(self)
        menu.setStyleSheet(
            f"background-color: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};"
        )

        act_new_group = QAction("New Group", self)
        act_new_group.triggered.connect(self._create_new_group)
        menu.addAction(act_new_group)

        if item:
            meta = item.data(0, Qt.ItemDataRole.UserRole)
            if meta:
                menu.addSeparator()
                if meta.get("kind") == "preset":
                    path = Path(meta["path"])
                    act_open = QAction("Open in Editor", self)
                    act_open.triggered.connect(
                        lambda: [
                            self.window().workspace.load_script(path),
                            self.window().central_tabs.setCurrentWidget(self.window().workspace),
                        ]
                    )
                    menu.addAction(act_open)

                    act_dup = QAction("Duplicate", self)

                    def _dup():
                        new_name, ok = QInputDialog.getText(
                            self, "Duplicate", "New preset name:", text=f"{path.stem}_copy"
                        )
                        if ok and new_name:
                            shutil.copy2(path, path.parent / f"{new_name}.json")
                            self.refresh()

                    act_dup.triggered.connect(_dup)
                    menu.addAction(act_dup)

                act_del = QAction("Delete", self)

                def _del():
                    ans = QMessageBox.question(
                        self, "Delete", f"Delete {meta.get('name', Path(meta.get('path', '')).name)}?"
                    )
                    if ans == QMessageBox.Yes:
                        target = self.context_dir / meta["name"] if meta.get("kind") == "folder" else Path(meta["path"])
                        if target.is_dir():
                            shutil.rmtree(target)
                        else:
                            target.unlink()
                        self.refresh()

                act_del.triggered.connect(_del)
                menu.addAction(act_del)

                menu.addSeparator()

                target_path = self.context_dir / meta["name"] if meta.get("kind") == "folder" else Path(meta["path"])
                act_exp = QAction("Show in File Explorer", self)
                act_exp.triggered.connect(
                    lambda: QDesktopServices.openUrl(
                        QUrl.fromLocalFile(str(target_path.parent if target_path.is_file() else target_path))
                    )
                )
                menu.addAction(act_exp)

                act_copy_path = QAction("Copy File Path", self)
                act_copy_path.triggered.connect(lambda: QGuiApplication.clipboard().setText(str(target_path)))
                menu.addAction(act_copy_path)

        menu.exec(self.tree_view.mapToGlobal(pos))

    def _create_new_group(self):
        name, ok = QInputDialog.getText(self, "New Group", "Group folder name:")
        if ok and name.strip():
            (self.context_dir / name.strip()).mkdir(exist_ok=True)
            self.refresh()

    def _delete_selected(self):
        import shutil

        to_delete = []

        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                if ch.checkState(0) == Qt.CheckState.Checked:
                    meta = ch.data(0, Qt.ItemDataRole.UserRole)
                    if meta:
                        target = self.context_dir / meta["name"] if meta.get("kind") == "folder" else Path(meta["path"])
                        to_delete.append(target)
                walk(ch)

        walk(self.tree_view.invisibleRootItem())

        if not to_delete:
            return
        ans = QMessageBox.question(self, "Delete", f"Delete {len(to_delete)} selected item(s)?")
        if ans == QMessageBox.Yes:
            for target in to_delete:
                try:
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                except Exception:
                    pass
            self.refresh()

    def refresh(self):
        saved_state = (
            self.get_state() if self.tree_view.topLevelItemCount() > 0 else getattr(self, "_startup_state", None)
        )
        self._suspend_signals = True
        _was_sorting = self.tree_view.isSortingEnabled()
        self.tree_view.setSortingEnabled(False)
        self.tree_view.clear()

        dir_icon = _icon_for_kind("folder")
        folders = {}
        for d in sorted(self.context_dir.iterdir()):
            if d.is_dir():
                folders.setdefault(d.name, [])

        for json_path in sorted(self.context_dir.rglob("*.json")):
            rel = json_path.relative_to(self.context_dir)
            folder_key = str(rel.parent) if str(rel.parent) != "." else ""
            folders.setdefault(folder_key, []).append(json_path)

        for folder_key in sorted(folders.keys()):
            presets = folders[folder_key]
            if folder_key == "":
                parent = self.tree_view.invisibleRootItem()
            else:
                parent = ContextTreeItem(self.tree_view, [folder_key])
                parent.setFlags(
                    parent.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsAutoTristate
                    | Qt.ItemFlag.ItemIsEditable
                )
                parent.setCheckState(0, Qt.CheckState.Unchecked)
                parent.setIcon(0, dir_icon)
                parent.setData(0, Qt.ItemDataRole.UserRole, {"kind": "folder", "name": folder_key})
            for json_path in presets:
                _badge = ""
                try:
                    import json as _json

                    _d = _json.loads(json_path.read_text(encoding="utf-8"))
                    _nf = len(_d.get("files", []) or [])
                    _np = len(_d.get("patterns", []) or [])
                    _badge = ("[%d+%d] " % (_nf, _np)) if _np else ("[%d] " % _nf)
                except Exception:
                    _badge = ""
                item = ContextTreeItem(parent, [_badge + json_path.stem])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
                item.setCheckState(0, Qt.CheckState.Unchecked)
                item.setIcon(0, _icon_for_path(json_path))
                item.setData(0, Qt.ItemDataRole.UserRole, {"kind": "preset", "path": str(json_path)})
                try:
                    _st = json_path.stat()
                    item.setText(1, _human_size(_st.st_size))
                    item.setText(2, _fmt_mtime(_st.st_mtime))
                    item.setData(1, _SORT_ROLE, int(_st.st_size))
                    item.setData(2, _SORT_ROLE, float(_st.st_mtime))
                except Exception:
                    pass

        if saved_state:
            self.restore_state(saved_state)
        else:
            self.tree_view.expandAll()
            self._suspend_signals = False
            self._emit_selection()
        if _was_sorting:
            self.tree_view.setSortingEnabled(True)
            self.tree_view.sortItems(
                self.tree_view.sortColumn() if self.tree_view.sortColumn() >= 0 else 0,
                self.tree_view.header().sortIndicatorOrder(),
            )

    def get_state(self):
        state = {"checked": [], "expanded": []}

        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                meta = ch.data(0, Qt.ItemDataRole.UserRole) or {}
                key = f"{meta.get('kind')}::{meta.get('path', meta.get('name', ''))}"
                if ch.checkState(0) == Qt.CheckState.Checked:
                    state["checked"].append(key)
                if ch.isExpanded():
                    state["expanded"].append(key)
                walk(ch)

        walk(self.tree_view.invisibleRootItem())
        return state

    def restore_state(self, state):
        checked, expanded = set(state.get("checked", [])), set(state.get("expanded", []))
        self._suspend_signals = True

        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                meta = ch.data(0, Qt.ItemDataRole.UserRole) or {}
                key = f"{meta.get('kind')}::{meta.get('path', meta.get('name', ''))}"
                if key in checked:
                    ch.setCheckState(0, Qt.CheckState.Checked)
                if meta.get("kind") == "folder":
                    ch.setExpanded(key in expanded)
                elif key in expanded:
                    ch.setExpanded(True)
                walk(ch)

        walk(self.tree_view.invisibleRootItem())
        self._suspend_signals = False
        self._emit_selection()

    def get_selected_files(self):
        selected = set()
        explorer_files = []
        try:
            host = self.window()
            if hasattr(host, "project_context"):
                host.project_context._refresh_file_cache_if_stale()
                explorer_files = [str(p) for p in host.project_context.file_cache]
        except Exception:
            pass

        explorer_files_set = set(explorer_files)

        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                meta = ch.data(0, Qt.ItemDataRole.UserRole)
                if meta and meta.get("kind") == "preset" and ch.checkState(0) == Qt.CheckState.Checked:
                    try:
                        import json

                        data = json.loads(Path(meta["path"]).read_text(encoding="utf-8"))
                        for f in data.get("files", []):
                            if f in explorer_files_set:
                                selected.add(f)
                        patterns = data.get("patterns", [])
                        if patterns and explorer_files:
                            from craftwerk.ui_qt.shared.patterns import _compile_pattern

                            for pat in patterns:
                                rx, is_search = _compile_pattern(pat)
                                if not rx:
                                    continue
                                match_fn = rx.search if is_search else rx.match
                                selected.update(fp for fp in explorer_files if match_fn(fp))
                    except Exception:
                        pass
                walk(ch)

        walk(self.tree_view.invisibleRootItem())
        return selected

    def _on_item_changed(self, item, col):
        if self._suspend_signals:
            return
        if col == 0:
            meta = item.data(0, Qt.ItemDataRole.UserRole)
            if not meta:
                return
            # strip the file-count badge prefix (`[N] `/`[N+M] `)
            # before the rename compare. itemChanged fires on a
            # checkbox toggle too; without this a toggle looks like a rename
            # and bakes the badge into the filename (-> `[1] [1] ...` stack).
            # Strip BOTH sides so files already corrupted by this bug stop
            # re-triggering. Mirrors file_tree.py `(N)` strip.
            _BADGE_RE = re.compile(r"^\[\d+(?:\+\d+)?\] ")
            _raw_old = meta.get("name") if meta.get("kind") == "folder" else Path(meta["path"]).stem
            old_name = _BADGE_RE.sub("", _raw_old)
            new_name = _BADGE_RE.sub("", item.text(0).strip())

            if new_name and new_name != old_name:
                if meta.get("kind") == "folder":
                    old_dir = self.context_dir / meta["name"]
                    new_dir = self.context_dir / new_name
                    if old_dir.exists() and not new_dir.exists():
                        old_dir.rename(new_dir)
                else:
                    old_path = Path(meta["path"])
                    new_path = old_path.parent / f"{new_name}.json"
                    if old_path.exists() and not new_path.exists():
                        old_path.rename(new_path)

                from PySide6.QtCore import QTimer

                QTimer.singleShot(10, self.refresh)
                return
            elif new_name != old_name:
                self._suspend_signals = True
                item.setText(0, old_name)
                self._suspend_signals = False
                return

        from PySide6.QtCore import QTimer

        if not hasattr(self, "_emit_debounce"):
            self._emit_debounce = QTimer(self)
            self._emit_debounce.setSingleShot(True)
            self._emit_debounce.timeout.connect(self._emit_selection)
        self._emit_debounce.start(10)

    def _emit_selection(self):
        files = self.get_selected_files()
        n_checked = sum(
            1
            for i in range(self.tree_view.invisibleRootItem().childCount())
            for ch in [self.tree_view.invisibleRootItem().child(i)]
            if ch.checkState(0) == Qt.CheckState.Checked
        )
        self.lbl_summary.setText(f"{n_checked} presets · {len(files)} files")
        self.ctx_btn_del.setText(f"delete ({n_checked})")
        self.presets_changed.emit(files)

    def _execute_search(self):
        q = self.search_bar.text().strip().lower()

        def filter_node(node):
            any_match = False
            for i in range(node.childCount()):
                ch = node.child(i)
                visible = (not q) or (q in ch.text(0).lower()) or filter_node(ch)
                ch.setHidden(not visible)
                if visible:
                    any_match = True
            return any_match

        filter_node(self.tree_view.invisibleRootItem())
        if q:
            self.tree_view.expandAll()

    def _check_all(self):
        self._suspend_signals = True

        def walk(n):
            for i in range(n.childCount()):
                n.child(i).setCheckState(0, Qt.CheckState.Checked)
                walk(n.child(i))

        walk(self.tree_view.invisibleRootItem())
        self._suspend_signals = False
        self._emit_selection()

    def clear_all(self):
        self._suspend_signals = True

        def walk(n):
            for i in range(n.childCount()):
                n.child(i).setCheckState(0, Qt.CheckState.Unchecked)
                walk(n.child(i))

        walk(self.tree_view.invisibleRootItem())
        self._suspend_signals = False
        self._emit_selection()

    def _expand_selected(self, *_):
        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                meta = ch.data(0, Qt.ItemDataRole.UserRole)
                if meta and meta.get("kind") == "folder":
                    has_checked = False

                    def scan(n):
                        nonlocal has_checked
                        for i2 in range(n.childCount()):
                            c2 = n.child(i2)
                            m2 = c2.data(0, Qt.ItemDataRole.UserRole)
                            if m2 and m2.get("kind") == "preset" and c2.checkState(0) == Qt.CheckState.Checked:
                                has_checked = True
                                return
                            scan(c2)

                    scan(ch)
                    if has_checked:
                        ch.setExpanded(True)
                walk(ch)

        walk(self.tree_view.invisibleRootItem())

    def check_presets_by_paths(self, paths):
        wanted = {str(p) for p in (paths or [])}
        try:
            import traceback as _tb
            from craftwerk.ui_qt.shared import global_logs as _gl

            _stk = "".join(_tb.format_stack(limit=4)[:-1]).strip().replace(chr(10), " <- ")
            _gl.trace("System Log", f"[SEL-TRACE] check_presets_by_paths n={len(wanted)} caller={_stk[-300:]}")
        except Exception:
            pass
        self._suspend_signals = True

        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                meta = ch.data(0, Qt.ItemDataRole.UserRole) or {}
                if meta.get("kind") == "preset":
                    ch.setCheckState(
                        0, Qt.CheckState.Checked if meta.get("path") in wanted else Qt.CheckState.Unchecked
                    )
                walk(ch)

        walk(self.tree_view.invisibleRootItem())
        self._suspend_signals = False
        self._emit_selection()

    def _on_double_click(self, item, col):
        from PySide6.QtGui import QCursor

        pos = self.tree_view.viewport().mapFromGlobal(QCursor.pos())
        rect = self.tree_view.visualItemRect(item)
        # Checkbox + expand icon width is ~36px. If clicked in that area, abort opening.
        if col == 0 and (pos.x() - rect.x() < 40):
            return

        meta = item.data(0, Qt.ItemDataRole.UserRole)
        if meta and meta.get("kind") == "preset":
            try:
                self.window().workspace.load_script(Path(meta["path"]))
                self.window().central_tabs.setCurrentWidget(self.window().workspace)
            except Exception as e:
                from craftwerk.ui_qt.shared import global_logs as _gl

                _gl.append("System Log", f"[CONTEXT] could not open preset {meta.get('path')}: {e}")

    def _show_header_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(
            f"background-color: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};"
        )
        for col, name in [(1, "Size"), (2, "Date Modified")]:
            act = QAction(name, self)
            act.setCheckable(True)
            act.setChecked(not self.tree_view.isColumnHidden(col))
            act.toggled.connect(
                lambda checked, c=col: [self.tree_view.setColumnHidden(c, not checked), self._persist_header()]
            )
            menu.addAction(act)
        from craftwerk.ui_qt.shared import column_mode

        column_mode.add_mode_actions(menu, self.tree_view, self.panel_id, lambda: self.app_config)
        menu.exec(QCursor.pos())

    def _install_watcher(self):
        self._watcher = QFileSystemWatcher(self)
        self._refresh_watcher_paths()
        self._watcher.directoryChanged.connect(self._on_fs_change)
        self._watcher.fileChanged.connect(self._on_fs_change)

    def _refresh_watcher_paths(self):
        if not hasattr(self, "_watcher"):
            return
        old_dirs, old_files = self._watcher.directories(), self._watcher.files()
        if old_dirs:
            self._watcher.removePaths(old_dirs)
        if old_files:
            self._watcher.removePaths(old_files)
        paths = (
            [str(self.context_dir)]
            + [str(d) for d in self.context_dir.rglob("*") if d.is_dir()]
            + [str(f) for f in self.context_dir.rglob("*.json")]
        )
        if paths:
            self._watcher.addPaths(paths)

    def _on_fs_change(self, _path):
        if not hasattr(self, "_fs_debounce"):
            self._fs_debounce = QTimer(self)
            self._fs_debounce.setSingleShot(True)
            self._fs_debounce.timeout.connect(lambda: [self.refresh(), self._refresh_watcher_paths()])
        self._fs_debounce.start(150)
