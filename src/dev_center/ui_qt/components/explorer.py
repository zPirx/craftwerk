"""Explorer panel — main project file tree with selection.

Extracted from components/__init__.py in patch 10.
"""


from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QMenu, QMessageBox, QInputDialog,
)

from .panel_base import FileTreePanelBase

class ExplorerPanel(FileTreePanelBase):
    def __init__(self, project_path, app_config):
        super().__init__(project_path, app_config, "explorer", apply_excludes=True)

        self.btn_copy = self.create_action_btn("copy (0)", "#79c0ff", "#a5d6ff")
        self.btn_dup = self.create_action_btn("duplicate (0)", "#79c0ff", "#a5d6ff")
        self.lbl_del_count = self.create_action_btn("delete (0)", "#f85149", "#ff7b72")
        self.btn_new_ctx = self.create_action_btn("new context (0)", "#d29922", "#f0a93b")
        self.f_ftr_layout.addStretch()

        self.btn_new_ctx.clicked.connect(self._save_selection_as_context)
        self.file_model.selectionChanged.connect(lambda c: [self.btn_copy.setText(f"copy ({c})"), self.btn_dup.setText(f"duplicate ({c})"), self.lbl_del_count.setText(f"delete ({c})"), self.btn_new_ctx.setText(f"new context ({c})")])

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
        path_str = self.proxy_model.data(index, Qt.UserRole) if index.isValid() else ""
        menu = QMenu(self)
        menu.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; border: 1px solid #2d2d2d;")

        act_new_file = QAction("New File Here", self)
        act_new_dir = QAction("New Folder Here", self)
        menu.addAction(act_new_file)
        menu.addAction(act_new_dir)
        menu.addSeparator()

        if index.isValid():
            sel_count = self.file_model.get_selected_count()
            count_str = f" ({sel_count})" if sel_count > 0 else ""

            act_open = QAction("Open in Editor", self)
            act_open.triggered.connect(lambda: [self.window().workspace.load_script(self.project_path / path_str), self.window().central_tabs.setCurrentWidget(self.window().workspace)])

            act_exp = QAction("Show in File Explorer", self)
            act_exp.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str((self.project_path / path_str).parent))))

            act_copy_path = QAction("Copy File Path", self)
            act_copy_path.triggered.connect(lambda: QGuiApplication.clipboard().setText(str(self.project_path / path_str)))

            act_fav = QAction(f"Add to Favorites{count_str}", self)
            act_fav.triggered.connect(lambda: self.window().favorites_panel.add_favs(self.file_model.get_selected_files() or [path_str]))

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
        if not sel: return

        ex_file = self.project_path / ".dev_center" / "excludes.txt"
        ex_file.parent.mkdir(parents=True, exist_ok=True)
        existing = ex_file.read_text(encoding="utf-8").splitlines() if ex_file.exists() else []
        added = 0
        for p in sel:
            if p not in existing:
                existing.append(p)
                added += 1
        if added:
            ex_file.write_text("\n".join(existing) + "\n", encoding="utf-8")
            from dev_center.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[EXCLUDES] Added {added} items to excludes.txt")
            self._do_fs_refresh()

    def _save_selection_as_context(self):
        sel = [str(p) for p in self.file_model.get_selected_files()]
        if not sel: return QMessageBox.information(self, "No selection", "Check some files first.")
        name, ok = QInputDialog.getText(self, "New context", f"Save {len(sel)} files as a context preset.\nName:")
        if ok and name.strip():
            ctx_dir = self.project_path / ".dev_center" / "context"
            ctx_dir.mkdir(parents=True, exist_ok=True)
            target = ctx_dir / f"{name.strip()}.json"
            import json
            target.write_text(json.dumps({"name": name.strip(), "files": sel, "patterns": []}, indent=2), encoding="utf-8")
            from dev_center.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[CONTEXT] Saved {target.name}")
