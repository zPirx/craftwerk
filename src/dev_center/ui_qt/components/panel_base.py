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
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QMenu, QLabel,
    QAbstractItemView, QSizePolicy,
)

from dev_center.ui_qt.shared import global_logs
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
        self.search_bar.setStyleSheet("background: #1e1e1e; color: #d4d4d4; border: 1px solid #2d2d2d; border-radius: 3px; padding: 4px; margin: 5px;")
        self.lbl_search_count = QLabel("")
        self.lbl_search_count.setStyleSheet("color: #6e7681; font-size: 10px; padding: 0 4px; margin: 5px 0;")
        self.btn_sel_results = QPushButton("select\nresults")
        self.btn_sel_results.setToolTip("Check all files matching the active search filter")
        self.btn_sel_results.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sel_results.setStyleSheet("QPushButton { background: #1e1e1e; color: #6e7681; font-size: 10px; border: 1px solid #2d2d2d; border-radius: 3px; padding: 2px 6px; margin: 5px 5px 5px 0; } QPushButton:hover { color: #79c0ff; }")
        self.btn_sel_results.clicked.connect(self._select_visible_results)
        _search_row = QHBoxLayout(); _search_row.setContentsMargins(0, 0, 0, 0); _search_row.setSpacing(0)
        _search_row.addWidget(self.search_bar); _search_row.addWidget(self.lbl_search_count); _search_row.addWidget(self.btn_sel_results)
        _search_w = QWidget(); _search_w.setLayout(_search_row)
        self.main_layout.addWidget(_search_w)

        row1_widget = QWidget()
        row1 = QHBoxLayout(row1_widget)
        row1.setContentsMargins(5, 0, 5, 5)
        link_style = "QPushButton { background: transparent; color: #6e7681; font-size: 11px; text-align: left; font-weight: normal; border: none; } QPushButton:hover { color: #79c0ff; text-decoration: none; }"

        self.btn_sel_all = QPushButton("all"); self.btn_sel_all.setStyleSheet(link_style)
        self.btn_clear = QPushButton("none"); self.btn_clear.setStyleSheet(link_style)
        self.btn_exp_sel = QPushButton("exp. selected"); self.btn_exp_sel.setStyleSheet(link_style)
        self.btn_expand = QPushButton("expand"); self.btn_expand.setStyleSheet(link_style)
        self.btn_collapse = QPushButton("collapse"); self.btn_collapse.setStyleSheet(link_style)
        self.btn_cols = QPushButton("▦ cols"); self.btn_cols.setStyleSheet(link_style)
        self.btn_cols.setToolTip("Toggle visible columns")
        self.btn_cols.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_excl = QPushButton("excl. [on]")
        self.btn_excl.setStyleSheet(link_style)
        self.btn_excl.setToolTip("Toggle excluded files visibility")
        self.btn_excl.setCursor(Qt.CursorShape.PointingHandCursor)

        for b in [self.btn_sel_all, self.btn_clear, self.btn_exp_sel, self.btn_expand, self.btn_collapse, self.btn_cols, self.btn_excl]:
            row1.addWidget(b)
        row1.addStretch()
        self.main_layout.addWidget(row1_widget)

        self.tree_container = QVBoxLayout()
        self.tree_container.setContentsMargins(0,0,0,0)
        self.main_layout.addLayout(self.tree_container, 1)

        self.f_ftr = QWidget()
        self.f_ftr.setStyleSheet("background: #1a1a1a;")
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
        tree.setStyleSheet("QTreeView { background-color: #1e1e1e; border: none; color: #d4d4d4; } QTreeView::item { padding: 2px; } QTreeView::item:hover { background-color: #2d2d2d; } QHeaderView::section { background-color: #141414; color: #8b949e; border: none; border-right: 1px solid #2d2d2d; border-bottom: 1px solid #2d2d2d; padding: 4px; }")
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
        self._init_done = True
        self.restore_header_state()
        self._install_watcher()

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
        from dev_center.ui_qt.shared.threads import _StoreScanThread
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
        th.scanned.connect(lambda paths, _s=_my: self._apply_watcher_paths(paths, _s))
        self._wp_thread = th  # keep ref so it isn't GC'd mid-run
        th.start()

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
        # store write -> a reload loop). All other .dev_center content (skills,
        # KB, presets) and all project files still trigger a refresh.
        try:
            _n = Path(str(path)).name
            if _n.startswith("session_store.db"):
                return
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
        try:
            import traceback as _tb
            from dev_center.ui_qt.shared import global_logs as _gl
            _stk = "".join(_tb.format_stack(limit=4)[:-1]).strip().replace(chr(10), " <- ")
            _gl.trace("System Log",
                f"[SEL-TRACE] _do_fs_refresh snapshot_n={len(checked_paths)} "
                f"caller={_stk[-300:]}")
        except Exception:
            pass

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

        # patch114 DEBUG: proxy row count at the SYNC point (right after the
        # rebuild). If this is 0/stale while the deferred count below is full,
        # the proxy-not-yet-mapped race is confirmed as the paint killer.
        try:
            from dev_center.ui_qt.shared import global_logs as _gl114
            _sync_rows = self.proxy_model.rowCount(self.proxy_model.index(0, 0).parent())
            _gl114.trace("System Log",
                f"[SEL-TRACE] sync-after-load proxy_top_rows={_sync_rows} "
                f"(deferring re-check to next event-loop turn)")
        except Exception:
            pass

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

    def _reapply_checks(self, checked_paths):
        try:
            import traceback as _tb
            from dev_center.ui_qt.shared import global_logs as _gl
            _stk = "".join(_tb.format_stack(limit=4)[:-1]).strip().replace(chr(10), " <- ")
            _gl.trace("System Log",
                f"[SEL-TRACE] _reapply_checks n={len(checked_paths or [])} "
                f"caller={_stk[-300:]}")
        except Exception:
            pass
        """Walk the freshly-loaded model and re-check every file whose
        relative path is in `checked_paths`. Folder tri-states are
        recomputed automatically via _update_parents_upward inside the
        model. Files that no longer exist are silently skipped."""
        from PySide6.QtCore import Qt as _Qt
        self.file_model._is_updating = True
        try:
            def walk(node):
                for i in range(node.rowCount()):
                    child = node.child(i, 0)
                    if child.data(_Qt.UserRole + 1) == "file":
                        if child.data(_Qt.UserRole) in checked_paths:
                            child.setCheckState(_Qt.CheckState.Checked)
                    elif child.data(_Qt.UserRole + 1) == "dir":
                        walk(child)
            walk(self.file_model.invisibleRootItem())
        finally:
            self.file_model._is_updating = False

        # Recompute folder tri-states and emit a single change signal,
        # mirroring the bottom of FileTreeModel.select_all().
        self.file_model._is_updating = True
        try:
            root = self.file_model.invisibleRootItem()
            for i in range(root.rowCount()):
                top = root.child(i, 0)
                self.file_model._update_parents_upward(top)
            # patch115: release the suppression flag BEFORE the proxy
            # repaint below. proxy.setData(CheckStateRole) routes to the
            # source setCheckState -> on_item_changed, which PAINTS the
            # checkbox glyph and early-returns while _is_updating is True.
            # Suppressed here = data set ('(N)' count correct) but glyph
            # never repainted (blank checkbox). Reset now so it paints.
            self.file_model._is_updating = False
            # patch111: REPAINT pass. The source-side setCheckState above (under
            # _is_updating) updates data + tri-state but does NOT repaint the
            # proxy view (guardrail §8). Re-drive the checked leaves through the
            # PROXY via setData(CheckStateRole) — the user-click path — so the
            # view paints the marks and folder tri-state shows. Best-effort;
            # never raises into the reload path.
            try:
                from PySide6.QtCore import QModelIndex as _QMI
                proxy = getattr(self, "proxy_model", None)
                if proxy is not None and checked_paths:
                    def _repaint(parent):
                        for r in range(proxy.rowCount(parent)):
                            ix = proxy.index(r, 0, parent)
                            if proxy.data(ix, _Qt.UserRole + 1) == "file":
                                if proxy.data(ix, _Qt.UserRole) in checked_paths:
                                    proxy.setData(ix, _Qt.CheckState.Checked,
                                                  _Qt.CheckStateRole)
                            _repaint(ix)
                    # patch294: guard the repaint so on_item_changed early-returns
                    # (no per-node selectionChanged -> no per-node export disk read);
                    # emit ONCE after the loop.
                    _fm = getattr(self, "file_model", None) or getattr(self, "explorer_model", None)
                    _prev = getattr(_fm, "_is_updating", None) if _fm is not None else None
                    if _fm is not None:
                        _fm._is_updating = True
                    try:
                        _repaint(_QMI())
                    finally:
                        if _fm is not None:
                            _fm._is_updating = bool(_prev)
                    if _fm is not None:
                        try:
                            _fm.selectionChanged.emit(_fm.get_selected_count())
                        except Exception:
                            pass
            except Exception as _e:
                try:
                    from dev_center.ui_qt.shared import global_logs as _gl
                    _gl.append("System Log",
                        f"[EXPLORER] _reapply_checks proxy repaint failed: {_e}")
                except Exception:
                    pass
        finally:
            self.file_model._is_updating = False
        self.file_model.selectionChanged.emit(
            self.file_model.get_selected_count())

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
        self.btn_excl.setText("excl. [on]" if self.apply_excludes else "excl. [off]")
        self.btn_excl.setStyleSheet(
            "QPushButton { background: transparent; color: #6e7681; font-size: 11px; text-align: left; font-weight: normal; border: none; } QPushButton:hover { color: #79c0ff; text-decoration: none; }"
            if self.apply_excludes else
            "QPushButton { background: transparent; color: #d29922; font-size: 11px; text-align: left; font-weight: bold; border: none; } QPushButton:hover { color: #f0a93b; text-decoration: none; }"
        )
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
        menu.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; border: 1px solid #2d2d2d;")
        for col, name in [(1, "Size"), (2, "Type"), (3, "Date Modified")]:
            action = QAction(name, self)
            action.setCheckable(True)
            action.setChecked(not self.tree_view.isColumnHidden(col))
            action.toggled.connect(lambda checked, c=col: [self.tree_view.setColumnHidden(c, not checked), self._persist_header()])
            menu.addAction(action)
        menu.exec(QCursor.pos())
