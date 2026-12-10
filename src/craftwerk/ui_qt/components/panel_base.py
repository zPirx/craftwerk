"""Base classes for file/tree panels.

Extracted from components.py in patch 09. Holds:
  - BaseTreePanel — shared UI shell (search bar, toolbar, footer)
  - FileTreePanelBase — adds physical file-tree data layer + watcher

Concrete panels (ExplorerPanel, ScriptsPanel, ContextPanel, etc.)
still live in __init__.py for now; they'll move out in patches 10–11.
"""

import base64
from pathlib import Path

from PySide6.QtCore import (
    Qt, QTimer, QFileSystemWatcher, QByteArray,
)
from PySide6.QtGui import QAction, QCursor
from craftwerk.ui_qt.shared import column_mode
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QMenu, QLabel,
    QAbstractItemView, QSizePolicy,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from .file_tree import (
    FileTreeModel, FileTreeProxyModel,
    ShiftClickTreeView,
)

class BaseTreePanel(QWidget):
    """Unified UI Shell for Tree Panels (Search, Toolbars, Layout, Header State)"""
    def __init__(self, app_config, panel_id):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.app_config = app_config
        self.panel_id = panel_id
        self._init_done = False

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText(f"🔍 Search {panel_id}...")
        self.search_bar.setStyleSheet(f'background: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; padding: 4px; margin: 5px;')
        self.lbl_search_count = QLabel("")
        self.lbl_search_count.setStyleSheet(f'color: {theme.FG_FAINT}; font-size: 10px; padding: 0 4px; margin: 5px 0;')
        self.btn_sel_results = QPushButton("select\nresults")
        self.btn_sel_results.setToolTip("Check all files matching the active search filter")
        self.btn_sel_results.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sel_results.setStyleSheet(f'QPushButton {{ background: {theme.EDITOR_BG}; color: {theme.FG_FAINT}; font-size: 10px; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; padding: 2px 6px; margin: 5px 5px 5px 0; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}')
        self.btn_sel_results.clicked.connect(self._select_visible_results)
        _search_row = QHBoxLayout(); _search_row.setContentsMargins(0, 0, 0, 0); _search_row.setSpacing(0)
        _search_row.addWidget(self.search_bar); _search_row.addWidget(self.lbl_search_count); _search_row.addWidget(self.btn_sel_results)
        _search_w = QWidget(); _search_w.setLayout(_search_row)
        self.main_layout.addWidget(_search_w)

        from qtflex.responsive_bar import ResponsiveBar  # patch635
        link_style = f'QPushButton {{ background: transparent; color: {theme.FG_FAINT}; font-size: 11px; text-align: left; font-weight: normal; border: none; }} QPushButton:hover {{ color: {theme.LINK_ALT}; text-decoration: none; }}'
        self._top_bar = ResponsiveBar(min_spacing=1, max_spacing=6, margins=(5, 0, 5, 5), spill=False)
        self.btn_sel_all = self._top_bar.add_button(["all"], tooltip="Select all", style=link_style)
        self.btn_clear = self._top_bar.add_button(["none"], tooltip="Clear selection", style=link_style)
        self.btn_exp_sel = self._top_bar.add_button(["expand selected", "exp selected", "exp sel"], tooltip="Expand selected", style=link_style)
        self.btn_expand = self._top_bar.add_button(["expand", "exp"], tooltip="Expand all", style=link_style)
        self.btn_collapse = self._top_bar.add_button(["collapse", "coll"], tooltip="Collapse all", style=link_style)
        self.btn_cols = self._top_bar.add_button(["▦ cols", "▦"], tooltip="Toggle visible columns", style=link_style)
        self.btn_excl = self._top_bar.add_button(["excl"], tooltip="Excluded files: hidden", style=link_style)
        self._top_bar.add_stretch()
        self._concert_bars = [self._top_bar]  # patch653: driven off panel width
        self.main_layout.addWidget(self._top_bar)

        self.tree_container = QVBoxLayout()
        self.tree_container.setContentsMargins(0,0,0,0)
        self.main_layout.addLayout(self.tree_container, 1)

        self.f_ftr = QWidget()
        self.f_ftr.setStyleSheet(f'background: {theme.BG_DEEP};')
        self.f_ftr_layout = QHBoxLayout(self.f_ftr)
        self.f_ftr_layout.setContentsMargins(6, 4, 6, 6)
        self.f_ftr_layout.setSpacing(6)
        self.main_layout.addWidget(self.f_ftr)

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        delay = self.app_config.settings.get("search_delay_ms", 300) if self.app_config else 300
        self.search_bar.textChanged.connect(lambda t: self.search_timer.start(delay))
        self.search_timer.timeout.connect(self._execute_search)

        self.btn_cols.clicked.connect(self._toggle_header)
        self.btn_excl.clicked.connect(self._toggle_excludes)

    def set_tree_widget(self, widget):
        self.tree_view = widget
        self.tree_container.addWidget(widget)

    def create_action_btn(self, text, color, hover_color):
        btn = QPushButton(text)
        btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {color}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {hover_color}; }}")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.f_ftr_layout.addWidget(btn)
        return btn

    def resizeEvent(self, e):  # patch653: concert off REAL panel width
        super().resizeEvent(e)
        for bar in getattr(self, '_concert_bars', []):
            bar._driven = True  # patch715: ONE width source - silence bar resizeEvent
            bar._apply_layout(bar.width())  # patch715: bar's OWN width, not panel width

    def _toggle_header(self):
        if not hasattr(self, 'tree_view'): return
        hidden = not self.tree_view.header().isHidden()
        self.tree_view.setHeaderHidden(hidden)
        if self.app_config:
            self.app_config.settings[f"{self.panel_id}_header_hidden"] = hidden
            self.app_config.save()

    def _persist_header(self, *_):
        if not getattr(self, "_init_done", False) or not self.app_config: return
        raw = self.tree_view.header().saveState().data()
        self.app_config.settings[f"{self.panel_id}_header_state"] = base64.b64encode(raw).decode("utf-8")
        self.app_config.save()

    def restore_header_state(self):
        if not self.app_config: return
        state = self.app_config.settings.get(f"{self.panel_id}_header_state")
        if state:
            try:
                self.tree_view.header().restoreState(QByteArray.fromBase64(state.encode("utf-8")))
            except Exception: pass
        hidden = self.app_config.settings.get(f"{self.panel_id}_header_hidden", True)
        self.tree_view.setHeaderHidden(bool(hidden))
        column_mode.start(self.tree_view, self.panel_id, lambda: self.app_config)

    def _execute_search(self): pass
    def _toggle_excludes(self): pass
    def _select_visible_results(self, *_): pass


class FileTreePanelBase(BaseTreePanel):
    """Data Layer for Panels reading physical files (Explorer & Scripts)"""
    def __init__(self, project_path, app_config, panel_id, apply_excludes):
        super().__init__(app_config, panel_id)
        self.project_path = Path(project_path)
        self.apply_excludes = apply_excludes

        self.file_model = FileTreeModel(self.project_path)
        self.proxy_model = FileTreeProxyModel()
        self.proxy_model.setSourceModel(self.file_model)
        self.proxy_model.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy_model.setFilterKeyColumn(0)
        self.proxy_model.setRecursiveFilteringEnabled(True)
        self.proxy_model.setDynamicSortFilter(True)

        tree = ShiftClickTreeView()
        tree.setModel(self.proxy_model)
        tree.setStyleSheet(f'QTreeView {{ background-color: {theme.EDITOR_BG}; border: none; color: {theme.EDITOR_FG}; }} QTreeView::item {{ padding: 2px; }} QTreeView::item:hover {{ background-color: {theme.HAIRLINE}; }} QHeaderView::section {{ background-color: {theme.BG_DEEP}; color: {theme.FG_MUTE}; border: none; border-right: 1px solid {theme.HAIRLINE}; border-bottom: 1px solid {theme.HAIRLINE}; padding: 4px; }}')
        tree.setEditTriggers(QAbstractItemView.EditTrigger.SelectedClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        tree.setSortingEnabled(True)
        tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.set_tree_widget(tree)

        self.btn_sel_all.clicked.connect(lambda: self.file_model.select_all(Qt.CheckState.Checked))
        self.btn_clear.clicked.connect(lambda: self.file_model.select_all(Qt.CheckState.Unchecked))
        self.btn_expand.clicked.connect(self.tree_view.expandAll)
        self.btn_collapse.clicked.connect(self.tree_view.collapseAll)
        self.btn_exp_sel.clicked.connect(self._expand_selected)

        self.tree_view.header().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.header().customContextMenuRequested.connect(self._show_header_menu)
        self.tree_view.header().sectionResized.connect(self._persist_header)

        self.file_model.modelLoaded.connect(self._on_model_loaded)
        self._load_tree()
        self._sync_excl_style()  # patch623: reflect apply_excludes at startup
        self._init_done = True
        self.restore_header_state()
        self._install_watcher()

    def _sync_excl_style(self):  # patch623
        self.btn_excl.setStyleSheet(
            f'QPushButton {{ background: transparent; color: {theme.GOOD}; font-size: 11px; text-align: left; font-weight: bold; border: none; }} QPushButton:hover {{ color: {theme.GOOD_HOVER}; text-decoration: none; }}'
            if self.apply_excludes else
            f'QPushButton {{ background: transparent; color: {theme.FG_FAINT}; font-size: 11px; text-align: left; font-weight: normal; border: none; }} QPushButton:hover {{ color: {theme.LINK_ALT}; text-decoration: none; }}'
        )
        self.btn_excl.setToolTip("Excluded files: hidden" if self.apply_excludes else "Excluded files: shown")

    def _load_tree(self):
        # patch302: no os.chdir — scan_files takes root explicitly now; the
        # sort runs on _on_model_loaded after the threaded build completes.
        self.file_model.load(apply_excludes=self.apply_excludes)

    def _on_model_loaded(self):
        # patch302: the model build is now async; sort the proxy here (was inline
        # in _load_tree, which returned before the threaded build finished).
        try:
            self.proxy_model.sort(0, Qt.SortOrder.AscendingOrder)
        except Exception:
            pass
        if getattr(self, "_init_done", False):
            self.restore_header_state()
            self.tree_view.sortByColumn(0, Qt.SortOrder.AscendingOrder)

    def _install_watcher(self):
        self._watcher = QFileSystemWatcher(self)
        self._refresh_watcher_paths()
        self._watcher.directoryChanged.connect(self._on_fs_change)

    def _refresh_watcher_paths(self):
        # patch303: the rglob walk runs OFF the GUI thread; only the Qt
        # add/removePaths touch the watcher (main thread, in the callback).
        if not hasattr(self, "_watcher"): return
        from craftwerk.ui_qt.shared.threads import _StoreScanThread
        _root = self.project_path

        def _walk():
            skip_parts = {".git", "node_modules", "__pycache__"}
            out = [str(_root)]
            try:
                for d in _root.rglob("*"):
                    if d.is_dir() and not (set(d.parts) & skip_parts):
                        out.append(str(d))
            except Exception:
                pass
            return out

        self._wp_seq = getattr(self, "_wp_seq", 0) + 1
        _my = self._wp_seq
        th = _StoreScanThread(_walk)
        th._cw_seq = _my  # 1074
        th.scanned.connect(self._on_watcher_scanned)
        self._wp_thread = th  # keep ref so it isn't GC'd mid-run
        th.start()

    def _on_watcher_scanned(self, paths):
        # 1074: bound slot = queued to GUI thread; seq rides sender
        _s = getattr(self.sender(), "_cw_seq", None)
        self._apply_watcher_paths(paths, _s)

    def _apply_watcher_paths(self, paths, seq=None):
        # patch303: main-thread watcher registration. Drops a stale walk result.
        if seq is not None and seq < getattr(self, "_wp_seq", 0):
            return
        if not hasattr(self, "_watcher"):
            return
        old_dirs = self._watcher.directories()
        if old_dirs:
            self._watcher.removePaths(old_dirs)
        if paths:
            self._watcher.addPaths(paths)

    def _on_fs_change(self, path):
        # patch305: ignore ONLY the session-store DB files (they churn on every
        # store write -> a reload loop). All other .craftwerk content (skills,
        # KB, presets) and all project files still trigger a refresh.
        try:
            _n = Path(str(path)).name
            if _n.startswith("session_store.db"):
                return
            # patch557: directoryChanged hands the DIR, so the 305 name check
            # never matched. For .craftwerk, refresh only if something other
            # than the DB files changed (names+mtimes signature).
            if _n in (".craftwerk", ".agentkern"):
                import os
                sig = tuple(sorted(
                    (e.name, e.stat().st_mtime_ns)
                    for e in os.scandir(str(path))
                    if not (e.name.startswith("session_store.db")
                            or e.name.startswith("edit_history.db")
                            or e.name in ("craftwerk_settings.json", "logs"))))  # patch559: settings/log churn never rebuilds the tree
                if sig == getattr(self, "_dc_sig557", None):
                    return
                self._dc_sig557 = sig
        except Exception:
            pass
        from PySide6.QtCore import QTimer
        if not hasattr(self, "_fs_debounce"):
            self._fs_debounce = QTimer(self)
            self._fs_debounce.setSingleShot(True)
            self._fs_debounce.timeout.connect(self._do_fs_refresh)
        self._fs_debounce.start(250)

    def _do_fs_refresh(self):
        from PySide6.QtCore import Qt
        try:
            checked_paths = set(self.file_model.get_selected_files())
        except Exception:
            checked_paths = set()

        expanded_paths = set()
        if hasattr(self, 'tree_view'):
            def save_exp(idx):
                if self.tree_view.isExpanded(idx):
                    expanded_paths.add(self.proxy_model.data(idx, Qt.UserRole))
                for i in range(self.proxy_model.rowCount(idx)):
                    save_exp(self.proxy_model.index(i, 0, idx))
            root_idx = self.proxy_model.index(0, 0)
            if root_idx.isValid():
                save_exp(root_idx.parent())

        self._load_tree()
        self._refresh_watcher_paths()

        try:
            ctx = self.window().project_context
            if hasattr(ctx, "_cache_built_at"): ctx._cache_built_at = 0.0
        except Exception: pass


        # patch114: defer the re-check + expand-restore by one event-loop turn
        # so the proxy has re-mapped/re-sorted to the rebuilt source rows before
        # the proxy setData repaint runs. The synchronous re-check raced the
        # rebuild (marks flashed then vanished). singleShot(0) is the settle.
        from PySide6.QtCore import QTimer as _QTimer114

        # patch314/D1b: restore hangs off modelLoaded (the build is async,
        # 302) — set_selected_by_paths writes the source directly from the
        # checked set, no proxy re-drive, no settle timer (kills 109-115).
        def _restore_on_loaded():
            try:
                self.file_model.modelLoaded.disconnect(_restore_on_loaded)
            except Exception:
                pass
            if checked_paths:
                self.file_model.set_selected_by_paths(checked_paths)
                # patch316/D1b: re-drive checked leaves through the PROXY so the
                # glyphs paint. set_selected_by_paths writes the SOURCE under
                # _is_updating (data correct, no paint). The proxy setData must
                # route to on_item_changed UNGUARDED — guarding it (315) makes
                # the handler early-return and the glyph never repaints (the
                # patch115 bug). Probe v4: unguarded drive sticks (hit=stuck=92).
                from PySide6.QtCore import Qt as _Qt316, QModelIndex as _QMI316
                _pm = self.proxy_model
                _fm = self.file_model
                def _drive(parent):
                    for r in range(_pm.rowCount(parent)):
                        ix = _pm.index(r, 0, parent)
                        if (_pm.data(ix, _Qt316.UserRole + 1) == "file"
                                and _pm.data(ix, _Qt316.UserRole) in checked_paths):
                            _pm.setData(ix, _Qt316.CheckState.Checked,
                                        _Qt316.CheckStateRole)
                        _drive(ix)
                # patch319/D1b: model signals stay LIVE so itemChanged ->
                # on_item_changed paints the glyph (317's blockSignals blocked
                # THAT too -> blank). Disconnect ONLY the export consumer of
                # selectionChanged for the drive (the watchdog 200ms per-node
                # export storm), reconnect + fire it once after. Defensive:
                # only the explorer panel has an export consumer.
                _exp = None
                try:
                    _exp = self.window().export_panel
                except Exception:
                    _exp = None
                _disc = False
                if _exp is not None and _fm is getattr(
                        getattr(self.window(), "explorer_panel", None),
                        "file_model", None):
                    try:
                        _fm.selectionChanged.disconnect(_exp.update_token_count)
                        _disc = True
                    except Exception:
                        _disc = False
                try:
                    _drive(_QMI316())
                finally:
                    if _disc:
                        try:
                            _fm.selectionChanged.connect(_exp.update_token_count)
                        except Exception:
                            pass
                        try:
                            _exp.update_token_count()
                        except Exception:
                            pass
            if hasattr(self, 'tree_view'):
                def restore_exp(idx):
                    if self.proxy_model.data(idx, Qt.UserRole) in expanded_paths:
                        self.tree_view.expand(idx)
                    for i in range(self.proxy_model.rowCount(idx)):
                        restore_exp(self.proxy_model.index(i, 0, idx))
                root_idx = self.proxy_model.index(0, 0)
                if root_idx.isValid():
                    restore_exp(root_idx.parent())

        self.file_model.modelLoaded.connect(_restore_on_loaded)

# patch320-applied

    def _toggle_excludes(self):
        from PySide6.QtCore import Qt

        expanded_paths = set()
        if hasattr(self, 'tree_view'):
            def save_exp(idx):
                if self.tree_view.isExpanded(idx):
                    expanded_paths.add(self.proxy_model.data(idx, Qt.UserRole))
                for i in range(self.proxy_model.rowCount(idx)):
                    save_exp(self.proxy_model.index(i, 0, idx))
            root_idx = self.proxy_model.index(0, 0)
            if root_idx.isValid():
                save_exp(root_idx.parent())

        self.apply_excludes = not self.apply_excludes
        global_logs.append("System Log", f"[EXCLUDES] Visibility toggled. Filter active: {self.apply_excludes}")
        self.btn_excl.setStyleSheet(
            f'QPushButton {{ background: transparent; color: {theme.GOOD}; font-size: 11px; text-align: left; font-weight: bold; border: none; }} QPushButton:hover {{ color: {theme.GOOD_HOVER}; text-decoration: none; }}'
            if self.apply_excludes else
            f'QPushButton {{ background: transparent; color: {theme.FG_FAINT}; font-size: 11px; text-align: left; font-weight: normal; border: none; }} QPushButton:hover {{ color: {theme.LINK_ALT}; text-decoration: none; }}'
        )
        self.btn_excl.setToolTip("Excluded files: hidden" if self.apply_excludes else "Excluded files: shown")  # patch622
        self._load_tree()

        from PySide6.QtCore import QTimer as _QTimerExcl
        def _deferred_restore_excl():
            if not hasattr(self, 'tree_view'):
                return
            def restore_exp(idx):
                if self.proxy_model.data(idx, Qt.UserRole) in expanded_paths:
                    self.tree_view.expand(idx)
                for i in range(self.proxy_model.rowCount(idx)):
                    restore_exp(self.proxy_model.index(i, 0, idx))
            root_idx = self.proxy_model.index(0, 0)
            if root_idx.isValid():
                restore_exp(root_idx.parent())
        _QTimerExcl.singleShot(0, _deferred_restore_excl)

    def _select_visible_results(self, *_):
        from PySide6.QtCore import Qt
        q = self.search_bar.text().strip().lower()
        src = self.file_model
        n = 0
        def walk(idx):
            nonlocal n
            for i in range(self.proxy_model.rowCount(idx)):
                p = self.proxy_model.index(i, 0, idx)
                s = self.proxy_model.mapToSource(p)
                kind = src.data(s, Qt.UserRole + 1)
                if kind == "file":
                    name = (src.data(s, Qt.UserRole) or "").split("/")[-1].lower()
                    if not q or q in name:
                        it = src.itemFromIndex(s)
                        if it is not None:
                            it.setCheckState(Qt.CheckState.Checked)
                            n += 1
                walk(p)
        walk(self.proxy_model.index(0, 0).parent())
        if n:
            for i in range(src.invisibleRootItem().rowCount()):
                src._update_parents_upward(src.invisibleRootItem().child(i, 0))
            src.selectionChanged.emit(src.get_selected_count())

    def _execute_search(self):
        q = self.search_bar.text().strip()
        if q:
            self.proxy_model.setFilterWildcard(f"*{q}*")
            self.tree_view.expandAll()
            self._update_search_count(q)
        else:
            self.proxy_model.setFilterWildcard("")
            self.tree_view.collapseAll()
            self.lbl_search_count.setText("")

    def _update_search_count(self, q):
        from PySide6.QtCore import Qt
        ql = q.lower(); src = self.file_model; n = 0
        def walk(idx):
            nonlocal n
            for i in range(self.proxy_model.rowCount(idx)):
                p = self.proxy_model.index(i, 0, idx)
                s = self.proxy_model.mapToSource(p)
                if src.data(s, Qt.UserRole + 1) == "file":
                    name = (src.data(s, Qt.UserRole) or "").split("/")[-1].lower()
                    if not ql or ql in name:
                        n += 1
                walk(p)
        walk(self.proxy_model.index(0, 0).parent())
        self.lbl_search_count.setText("%d" % n)

    def _expand_selected(self, *_):
        def traverse(index):
            state = self.proxy_model.data(index, Qt.CheckStateRole)
            if state in (Qt.CheckState.Checked, Qt.CheckState.PartiallyChecked, 1, 2):
                self.tree_view.expand(index)
            for i in range(self.proxy_model.rowCount(index)):
                traverse(self.proxy_model.index(i, 0, index))
        for i in range(self.proxy_model.rowCount()):
            traverse(self.proxy_model.index(i, 0))

    def _show_header_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(f'background-color: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};')
        for col, name in [(1, "Size"), (2, "Type"), (3, "Date Modified")]:
            action = QAction(name, self)
            action.setCheckable(True)
            action.setChecked(not self.tree_view.isColumnHidden(col))
            action.toggled.connect(lambda checked, c=col: [self.tree_view.setColumnHidden(c, not checked), self._persist_header()])
            menu.addAction(action)
        column_mode.add_mode_actions(menu, self.tree_view, self.panel_id, lambda: self.app_config)
        menu.exec(QCursor.pos())
