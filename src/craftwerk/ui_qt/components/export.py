"""Export panel — export selected files as txt/folder/zip.

Extracted from components/__init__.py in patch 11.
"""

import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QCheckBox,
    QLabel, QFileDialog, QMessageBox, QSizePolicy, QMenu, QToolButton,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme

class ExportPanel(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.window = main_window
        layout = QVBoxLayout(self)

        # hotfix52: top row merges counter + first checkbox so the
        # previously empty top row disappears.
        self.lbl_tokens = QLabel("0 files (~ 0 tok)")
        self.lbl_tokens.setStyleSheet("color: " + theme.FG_FAINT + "; font-size: 11px;")

        self.window.explorer_panel.file_model.selectionChanged.connect(self.update_token_count)

        self.cb_sel = QCheckBox("Include selected files tree")
        self.cb_whole = QCheckBox("Include whole project tree")
        self.cb_struct = QCheckBox("Include folder structure")
        self.cb_apply_excludes = QCheckBox("Apply excludes (ignore hidden/excluded files)")

        cfg = self.window.app_config.settings
        self.cb_sel.setChecked(cfg.get("export_cb_sel", True))
        self.cb_whole.setChecked(cfg.get("export_cb_whole", False))
        self.cb_struct.setChecked(cfg.get("export_cb_struct", False))
        self.cb_apply_excludes.setChecked(cfg.get("export_cb_excludes", True))

        self.cb_sel.toggled.connect(lambda v: [cfg.update({"export_cb_sel": v}), self.window.app_config.save()])
        self.cb_whole.toggled.connect(lambda v: [cfg.update({"export_cb_whole": v}), self.window.app_config.save()])
        self.cb_struct.toggled.connect(lambda v: [cfg.update({"export_cb_struct": v}), self.window.app_config.save()])
        self.cb_apply_excludes.toggled.connect(lambda v: [cfg.update({"export_cb_excludes": v}), self.window.app_config.save()])

        # patch109: token counter on its OWN always-visible row.
        self._counter_row = QHBoxLayout()
        self._counter_row.addStretch()
        self._counter_row.addWidget(self.lbl_tokens)
        layout.addLayout(self._counter_row)

        # patch109: build the select-folder / open-excludes buttons (same as
        # before, just constructed before being placed into a group widget).
        self.btn_select_folder = QPushButton("select export folder")
        self.btn_select_folder.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.btn_select_folder.setStyleSheet(
            "background: transparent; border: none; color: " + theme.FG_FAINT + "; "
            "font-weight: normal; text-align: left;")
        self.btn_select_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_select_folder.clicked.connect(self.browse)
        self.btn_open_excludes = QPushButton("open excludes")
        self.btn_open_excludes.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.btn_open_excludes.setStyleSheet("background: transparent; border: none; color: " + theme.FG_MUTE + "; font-weight: normal; text-align: left; ")
        self.btn_open_excludes.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_excludes.clicked.connect(lambda: [Path(self.window.project_path / ".craftwerk" / "excludes.txt").touch(exist_ok=True), self.window.workspace.load_script(self.window.project_path / ".craftwerk" / "excludes.txt"), self.window.central_tabs.setCurrentWidget(self.window.workspace)])

        # patch109: each control GROUP is a reparentable QWidget. It can live in
        # the always-visible 'outside' row OR inside the collapsible container.
        def _grp(widgets):
            w = QWidget()
            gl = QVBoxLayout(w)
            gl.setContentsMargins(0, 0, 0, 0)
            gl.setSpacing(0)
            for wd in widgets:
                gl.addWidget(wd)
            return w

        self._export_groups = {
            "includes": _grp([self.cb_sel, self.cb_whole, self.cb_struct]),
            "apply_excludes": _grp([self.cb_apply_excludes]),
            "select_folder": _grp([self.btn_select_folder]),
            "open_excludes": _grp([self.btn_open_excludes]),
        }

        # patch109: always-visible OUTSIDE row (groups the user pulled out).
        self._outside_host = QWidget()
        self._outside_layout = QVBoxLayout(self._outside_host)
        self._outside_layout.setContentsMargins(0, 0, 0, 0)
        self._outside_layout.setSpacing(0)
        layout.addWidget(self._outside_host)

        # patch109: arrow toggle for the collapsible container.
        self.btn_export_toggle = QToolButton()
        self.btn_export_toggle.setCheckable(True)
        self.btn_export_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_toggle.setStyleSheet(
            "QToolButton { color: " + theme.FG_MUTE + "; font-size: 11px; border: none; padding: 0 2px; }"
            "QToolButton:hover { color: " + theme.LINK_ALT + "; }")
        self.btn_export_toggle.setToolTip("Show/hide export options")
        _open = bool(self.window.app_config.settings.get("export_container_open", False))
        self.btn_export_toggle.setChecked(_open)
        self.btn_export_toggle.setText(("\u25be" if _open else "\u25b8") + " options")
        self.btn_export_toggle.toggled.connect(self._on_export_toggle)
        self._counter_row.insertWidget(0, self.btn_export_toggle)

        # patch109: the collapsible container (groups NOT pulled outside).
        self._export_container = QWidget()
        self._container_layout = QVBoxLayout(self._export_container)
        self._container_layout.setContentsMargins(0, 0, 0, 0)
        self._container_layout.setSpacing(0)
        # faint hint INSIDE the container so the right-click menu is discoverable
        self.lbl_export_hint = QLabel("\u22ef right-click for options")
        self.lbl_export_hint.setStyleSheet("color: " + theme.FG_DIM + "; font-size: 10px;")
        self._container_layout.addWidget(self.lbl_export_hint)
        layout.addWidget(self._export_container)
        self._export_container.setVisible(_open)

        # patch109: place groups inside/outside per saved state, then wire the
        # right-click menu (fires anywhere on the panel).
        self._place_export_groups()
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_export_groups_menu)

        btn_row = QHBoxLayout()
        btn_txt = QPushButton("↓ .txt"); btn_txt.clicked.connect(self.export_txt)
        btn_struct = QPushButton("↓ struct"); btn_struct.clicked.connect(self.export_struct)
        btn_folder = QPushButton("↓ folder"); btn_folder.clicked.connect(self.export_folder)
        btn_zip = QPushButton("↓ zip"); btn_zip.clicked.connect(self.export_zip)

        for b in [btn_txt, btn_struct, btn_folder, btn_zip]:
            b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            b.setStyleSheet("background: transparent; color: " + theme.GOOD + "; font-weight: bold; border: none; padding: 2px 5px;")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_row.addWidget(b)
        btn_row.addStretch()

        layout.addLayout(btn_row)
        layout.addStretch()

    # patch109: collapsible container + 'move outside' menu -----------------
    _EXPORT_GROUP_LABELS = [
        ("includes", "includes"),
        ("apply_excludes", "apply excludes"),
        ("select_folder", "select exp. folder"),
        ("open_excludes", "open excludes"),
    ]

    def _groups_outside(self):
        """Set of group keys pulled OUTSIDE the container (always visible).
        Default (no saved state) = empty: every group starts inside."""
        s = self.window.app_config.settings.get("export_groups_outside")
        if not isinstance(s, list):
            return set()
        valid = {k for k, _ in self._EXPORT_GROUP_LABELS}
        return {k for k in s if k in valid}

    def _place_export_groups(self):
        """Reparent each group into the outside row or the container, per
        saved state. Order follows _EXPORT_GROUP_LABELS so layout is stable."""
        outside = self._groups_outside()
        for key, _label in self._EXPORT_GROUP_LABELS:
            w = self._export_groups.get(key)
            if w is None:
                continue
            dest = self._outside_layout if key in outside else self._container_layout
            dest.addWidget(w)        # addWidget reparents; removes from old layout
            w.setVisible(True)

    def _on_export_toggle(self, on):
        self.btn_export_toggle.setText(("\u25be" if on else "\u25b8") + " options")
        self._export_container.setVisible(bool(on))
        self.window.app_config.settings["export_container_open"] = bool(on)
        self.window.app_config.save()

    def _set_export_group_outside(self, key, outside):
        cur = self._groups_outside()
        cur.add(key) if outside else cur.discard(key)
        self.window.app_config.settings["export_groups_outside"] = list(cur)
        self.window.app_config.save()
        self._place_export_groups()

    def _show_export_groups_menu(self, pos):
        outside = self._groups_outside()
        m = QMenu(self)
        m.setStyleSheet("background-color: " + theme.EDITOR_BG + "; color: " + theme.EDITOR_FG + "; border: 1px solid " + theme.HAIRLINE + ";")
        m.addAction("show outside the panel:").setEnabled(False)
        for key, label in self._EXPORT_GROUP_LABELS:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(key in outside)
            a.toggled.connect(lambda on, k=key: self._set_export_group_outside(k, on))
        m.exec(self.mapToGlobal(pos))

    def update_token_count(self, count=0):
        files = self.window.explorer_panel.file_model.get_selected_files()
        from agentkern.tokenizer import get_counter
        _counter = get_counter()
        try:
            _cap = int((self.window.app_config.settings.get("max_read_tokens", self.window.app_config.settings.get("max_read_chars", 80000) / 4)) * 4)  # 843c
        except Exception:
            _cap = 80000
        # patch296: cache per-file tokens by (path, mtime); re-read only changed files.
        if not hasattr(self, "_tok_cache"):
            self._tok_cache = {}
        tokens = 0
        for f in files:
            try:
                p = self.window.project_path / f
                st = p.stat()
                key = (str(p), st.st_mtime_ns, _cap)
                hit = self._tok_cache.get(key)
                if hit is None:
                    hit = _counter.count_text(p.read_text(encoding="utf-8", errors="ignore")[:_cap])
                    self._tok_cache[key] = hit
                tokens += hit
            except Exception:
                pass
        self.lbl_tokens.setText(f"{len(files)} files (~ {tokens:,} tok)")

    def browse(self):
        current = self.window.app_config.settings.get("export_dir", str(self.window.project_path / "exports"))
        folder = QFileDialog.getExistingDirectory(self, "Select Export Directory", current)
        if folder:
            self.window.app_config.settings.update({"export_dir": folder})
            self.window.app_config.save()
            global_logs.append("System Log", f"[SYSTEM] Export directory set to: {folder}")

    def _get_export_id(self):
        eid = self.window.app_config.settings.get("export_id", 1)
        self.window.app_config.settings["export_id"] = eid + 1
        self.window.app_config.save()
        return eid

    def _snapshot_selection(self):  # patch33
        """Checked Explorer files to restore after export, or None if the
        restore-after-export setting is off."""
        try:
            return list(self.window.explorer_panel.file_model.get_selected_files())
        except Exception:
            return None

    def _restore_selection(self, snapshot):  # patch33
        """Restore `snapshot` after the export-triggered reload(s).

        The watcher reload (FileTreeModel.load -> removeRows) is debounced and
        usually fires TWICE per export, wiping check-states each time. We
        listen to `modelLoaded` across a short settling window and re-apply on
        every fire. Critically, the VISIBLE re-check is driven through the
        PROXY via setData(CheckStateRole) — the same path a user click uses —
        because re-checking the source items with setCheckState updates the
        data but does NOT repaint the view for a freshly-reloaded generation.
        """
        if not snapshot:
            return
        try:
            from PySide6.QtCore import QTimer, Qt as _Qt, QModelIndex
            model = self.window.explorer_panel.file_model
            want = set(snapshot)

            def _apply():
                # 1) restore data/colours/tri-state on the source model
                try:
                    model.set_selected_by_paths(snapshot)
                except Exception:
                    pass
                # 2) drive the proxy with setData so the view PAINTS the ticks
                try:
                    proxy = getattr(self.window.explorer_panel, "proxy_model", None)
                    if proxy is None:
                        return

                    def walk(parent):
                        for r in range(proxy.rowCount(parent)):
                            ix = proxy.index(r, 0, parent)
                            if proxy.data(ix, _Qt.UserRole + 1) == "file":
                                if proxy.data(ix, _Qt.UserRole) in want:
                                    proxy.setData(ix, _Qt.CheckState.Checked,
                                                  _Qt.CheckStateRole)
                            walk(ix)
                    walk(QModelIndex())
                except Exception as _e:
                    from craftwerk.ui_qt.shared import global_logs
                    global_logs.append(
                        "System Log", f"[EXPORT] selection restore failed: {_e}")

            def _on_loaded():
                # Defer one turn so the view finishes processing the reset.
                QTimer.singleShot(0, _apply)

            model.modelLoaded.connect(_on_loaded)

            # Close the settling window: detach the listener after it. 1500ms
            # comfortably covers the ~250ms debounce + the typical second
            # reload. A final direct apply guarantees restoration even if no
            # reload fired at all.
            def _stop():
                try:
                    model.modelLoaded.disconnect(_on_loaded)
                except Exception:
                    pass
            QTimer.singleShot(1500, _stop)
            QTimer.singleShot(450, _apply)
        except Exception:
            pass

    def export_txt(self):
        files = self.window.explorer_panel.file_model.get_selected_files()
        if not files: return QMessageBox.warning(self, "Export", "No files selected.")
        _sel_snapshot = self._snapshot_selection()  # patch33
        eid = self._get_export_id()
        export_dir = self.window.app_config.settings.get("export_dir", str(self.window.project_path / "exports"))
        out_path = Path(export_dir) / f"export_{eid}.txt"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as out:
            out.write(f"EXPORT ID: {eid}\n\n")

            if self.cb_whole.isChecked():
                from agentkern.scanner import build_tree_text, scan_files
                import os
                if getattr(self, "cb_apply_excludes", None) and self.cb_apply_excludes.isChecked():
                    self.window.project_context._refresh_file_cache_if_stale()
                    all_paths = [Path(p) for p in self.window.project_context.file_cache]
                else:
                    old_cwd = os.getcwd()
                    try:
                        os.chdir(self.window.project_path)
                        all_paths = [Path(p) for p in scan_files(apply_excludes=False)]
                    finally:
                        os.chdir(old_cwd)
                tree_str = build_tree_text(all_paths, self.window.project_path.name)
                out.write(f"PROJECT TREE:\n{tree_str}\n\n")
            elif self.cb_struct.isChecked():
                from agentkern.scanner import build_tree_text
                tree_str = build_tree_text([Path(p) for p in files], self.window.project_path.name)
                out.write(f"SELECTED FILES TREE:\n{tree_str}\n\n")

            for f in sorted(files):
                try:
                    content = (self.window.project_path / f).read_text(encoding="utf-8", errors="ignore")
                    out.write(f"FILE: {f}\n{'='*80}\n{content}\n\n")
                except Exception:
                    out.write(f"FILE: {f}\n{'='*80}\n[Binary or Unreadable File]\n\n")

        if self.window.app_config.settings.get("export_open_external", False):
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_path)))
        else:
            self.window.workspace.load_script(out_path)
            self.window.central_tabs.setCurrentWidget(self.window.workspace)
        self._restore_selection(_sel_snapshot)  # patch33

    def export_folder(self):
        files = self.window.explorer_panel.file_model.get_selected_files()
        if not files: return QMessageBox.warning(self, "Export", "No files selected.")
        _sel_snapshot = self._snapshot_selection()  # patch33
        eid = self._get_export_id()
        export_dir = self.window.app_config.settings.get("export_dir", str(self.window.project_path / "exports"))
        out_dir = Path(export_dir) / f"export_dir_{eid}"
        try:
            if out_dir.exists(): shutil.rmtree(out_dir)
            out_dir.mkdir(parents=True)
            include = self.cb_struct.isChecked()
            for f in sorted(files):
                dest = out_dir / f if include else out_dir / Path(f).name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(self.window.project_path / f, dest)
            global_logs.append("System Log", f"[SUCCESS] Exported folder to {out_dir}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))
        except Exception as e: QMessageBox.critical(self, "Error", str(e))
        self._restore_selection(_sel_snapshot)  # patch33

    def export_struct(self): pass
    def export_zip(self): pass
