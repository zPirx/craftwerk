"""Explorer panel — main project file tree with selection."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QMenu,
    QMessageBox,
    QInputDialog,
)
from pathlib import Path

from craftwerk.ui_qt.shared import theme

from .panel_base import FileTreePanelBase


class ExplorerPanel(FileTreePanelBase):
    def __init__(self, project_path, app_config):
        super().__init__(project_path, app_config, "explorer", apply_excludes=True)

        from qtflex.responsive_bar import ResponsiveBar

        self._ftr_bar = ResponsiveBar(
            min_spacing=1, max_spacing=6, margins=(0, 0, 0, 0), spill=False, compact_counts=True
        )
        _cp = "{theme.LINK_ALT}"
        _cph = "{theme.HIGHLIGHT}"
        self.btn_copy = self._ftr_bar.add_button(
            ["copy ({n})", "c{n}"],
            style=f"QPushButton {{ background: transparent; color: {theme.LINK_ALT}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }}",
        )
        self.btn_dup = self._ftr_bar.add_button(
            ["duplicate ({n})", "dupl ({n})", "d{n}"],
            tooltip="Duplicate selected",
            style=f"QPushButton {{ background: transparent; color: {theme.LINK_ALT}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }}",
        )
        self.lbl_del_count = self._ftr_bar.add_button(
            ["delete ({n})", "del ({n})", "x{n}"],
            tooltip="Delete selected",
            style=f"QPushButton {{ background: transparent; color: {theme.BAD}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.BAD_HOVER}; }}",
        )
        self.btn_new_ctx = self._ftr_bar.add_button(
            ["add context ({n})", "add cont ({n})", "+ cont ({n})", "+{n}"],
            tooltip="Save selection as a new context",
            style=f"QPushButton {{ background: transparent; color: {theme.WARN}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.WARN_HOVER}; }}",
        )
        self._ftr_bar.add_stretch()
        self.f_ftr_layout.addWidget(self._ftr_bar)
        self._concert_bars.append(self._ftr_bar)  # footer joins concert

        self.btn_new_ctx.clicked.connect(self._save_selection_as_context)
        self.lbl_del_count.clicked.connect(self._delete_selected)
        self.btn_dup.clicked.connect(self._duplicate_selected)
        self.file_model.selectionChanged.connect(
            lambda c: [
                self._ftr_bar.set_count(w, c)
                for w in (self.btn_copy, self.btn_dup, self.lbl_del_count, self.btn_new_ctx)
            ]
        )

        self.tree_view.doubleClicked.connect(self._on_double_click)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self.show_item_menu)

    def _on_double_click(self, index):
        from PySide6.QtGui import QCursor

        pos = self.tree_view.viewport().mapFromGlobal(QCursor.pos())
        rect = self.tree_view.visualRect(index)
        # Checkbox + indent area is ~40px. Ignore open request if clicked here.
        if index.column() == 0 and (pos.x() - rect.x() < 40):
            return

        path_str = self.proxy_model.data(index, Qt.UserRole)
        is_dir = self.proxy_model.data(index, Qt.UserRole + 1) == "dir"
        if not is_dir and path_str:
            self.window().workspace.load_script(self.project_path / path_str)
            self.window().central_tabs.setCurrentWidget(self.window().workspace)

    def show_item_menu(self, pos):
        index = self.tree_view.indexAt(pos)
        path_str = (self.proxy_model.data(index, Qt.UserRole) if index.isValid() else "") or ""
        menu = QMenu(self)
        menu.setStyleSheet(
            f"background-color: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};"
        )

        act_new_file = QAction("New File Here", self)
        act_new_dir = QAction("New Folder Here", self)
        menu.addAction(act_new_file)
        menu.addAction(act_new_dir)
        menu.addSeparator()

        if index.isValid():
            sel_count = self.file_model.get_selected_count()
            count_str = f" ({sel_count})" if sel_count > 0 else ""

            act_open = QAction("Open in Editor", self)
            act_open.triggered.connect(
                lambda: [
                    self.window().workspace.load_script(self.project_path / path_str),
                    self.window().central_tabs.setCurrentWidget(self.window().workspace),
                ]
            )

            act_exp = QAction("Show in File Explorer", self)
            act_exp.triggered.connect(
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str((self.project_path / path_str).parent)))
            )

            act_copy_path = QAction("Copy File Path", self)
            act_copy_path.triggered.connect(
                lambda: QGuiApplication.clipboard().setText(str(self.project_path / path_str))
            )

            act_fav = QAction(f"Add to Favorites{count_str}", self)
            act_fav.triggered.connect(
                lambda: self.window().favorites_panel.add_favs(self.file_model.get_selected_files() or [path_str])
            )

            act_new_ctx = QAction(f"Save selection as context preset{count_str}", self)
            act_new_ctx.triggered.connect(self._save_selection_as_context)

            act_add_excl = QAction("Add to Excludes", self)
            act_add_excl.triggered.connect(self._add_to_excludes)

            menu.addAction(act_open)
            menu.addAction(act_exp)
            menu.addAction(act_copy_path)
            menu.addSeparator()
            menu.addAction(act_fav)
            menu.addAction(act_new_ctx)
            menu.addAction(act_add_excl)

            act_del = QAction("Delete", self)  # pointer-scoped
            act_del.triggered.connect(lambda _=False, p=path_str: self._delete_selected(only=p))
            menu.addSeparator()
            menu.addAction(act_del)

            act_dup = QAction("Duplicate", self)  # pointer-scoped
            act_dup.triggered.connect(lambda _=False, p=path_str: self._duplicate_selected(only=p))
            menu.addAction(act_dup)

        menu.addSeparator()
        act_refresh = QAction("↻ Refresh", self)
        act_refresh.triggered.connect(self._do_fs_refresh)
        menu.addAction(act_refresh)
        menu.exec(self.tree_view.mapToGlobal(pos))

    def _add_to_excludes(self):
        sel = self.file_model.get_selected_files()
        if not sel:
            idx = self.tree_view.currentIndex()
            if idx.isValid():
                sel = [self.proxy_model.data(idx, Qt.UserRole)]
        if not sel:
            return

        from agentkern.config import host_paths

        ex_file = host_paths(self.project_path)[1]
        ex_file.parent.mkdir(parents=True, exist_ok=True)
        existing = ex_file.read_text(encoding="utf-8").splitlines() if ex_file.exists() else []
        added = 0
        for p in sel:
            if p not in existing:
                existing.append(p)
                added += 1
        if added:
            ex_file.write_text("\n".join(existing) + "\n", encoding="utf-8")
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[EXCLUDES] Added {added} items to excludes.txt")
            self._do_fs_refresh()

    def _save_selection_as_context(self):
        sel = [str(p) for p in self.file_model.get_selected_files()]
        if not sel:
            return QMessageBox.information(self, "No selection", "Check some files first.")
        name, ok = QInputDialog.getText(self, "New context", f"Save {len(sel)} files as a context preset.\nName:")
        if ok and name.strip():
            ctx_dir = self.project_path / ".craftwerk" / "context"
            ctx_dir.mkdir(parents=True, exist_ok=True)
            target = ctx_dir / f"{name.strip()}.json"
            import json

            target.write_text(
                json.dumps({"name": name.strip(), "files": sel, "patterns": []}, indent=2), encoding="utf-8"
            )
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CONTEXT] Saved {target.name}")

    def _delete_selected(self, only: str = ""):
        """Delete the checked files, else the clicked `fallback` path: confirm, remove, refresh.
        One failing item never aborts the batch."""
        import shutil
        from craftwerk.ui_qt.shared import global_logs

        # only= wins (pointer-scoped menu); else the checkbox selection.
        if only:
            sel = [only]
        else:
            sel = [str(p) for p in self.file_model.get_selected_files()]
        if not sel:
            return QMessageBox.information(self, "Nothing to delete", "Check some files first.")
        n = len(sel)
        ans = QMessageBox.question(
            self,
            "Delete",
            f"Permanently delete {n} item(s)?\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        deleted = 0
        for rel in sel:
            try:
                target = self.project_path / rel
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                deleted += 1
            except Exception as _e:
                global_logs.append("System Log", f"[DELETE] failed for {rel}: {_e}")
        global_logs.append("System Log", f"[DELETE] removed {deleted}/{n} item(s).")
        self._do_fs_refresh()

    def _duplicate_selected(self, only: str = ""):
        """Copy each selected item beside itself with a
        collision-safe " copy" name. shutil.copy2 (files) / copytree
        (dirs). Per-item try/except; refresh after."""
        import shutil
        from craftwerk.ui_qt.shared import global_logs

        # only= wins (pointer-scoped menu); else the checkbox selection.
        if only:
            sel = [only]
        else:
            sel = [str(p) for p in self.file_model.get_selected_files()]
        if not sel:
            return QMessageBox.information(self, "Nothing to duplicate", "Check some files first.")
        done = 0
        for rel in sel:
            try:
                src = self.project_path / rel
                dst = self._dup_target(src)
                if src.is_dir():
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
                done += 1
            except Exception as _e:
                global_logs.append("System Log", f"[DUPLICATE] failed for {rel}: {_e}")
        global_logs.append("System Log", f"[DUPLICATE] copied {done}/{len(sel)} item(s).")
        self._do_fs_refresh()

    def _dup_target(self, src: Path) -> Path:
        """First free `<stem> copy[ N]<suffix>` beside src (dir: no suffix)."""
        suffix = "" if src.is_dir() else src.suffix
        stem = src.name if src.is_dir() else src.stem
        cand = src.with_name(f"{stem} copy{suffix}")
        i = 2
        while cand.exists():
            cand = src.with_name(f"{stem} copy {i}{suffix}")
            i += 1
        return cand
