"""Scripts panel — project-local executable scripts.

Extracted from components/__init__.py in patch 10.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QMenu
from craftwerk.ui_qt.shared import theme

from .panel_base import FileTreePanelBase

class ScriptsPanel(FileTreePanelBase):
    # WHY: 317px min-hint floored the left dock column (737-744 class)
    def minimumSizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(120, super().minimumSizeHint().height())

    script_selected = Signal(Path)
    file_selected = Signal(Path)

    def __init__(self, project_path, app_config):
        scripts_root = project_path / ".craftwerk" / "scripts"
        scripts_root.mkdir(parents=True, exist_ok=True)
        super().__init__(scripts_root, app_config, "scripts", apply_excludes=False)

        self.btn_run = self.create_action_btn("run (0)", "" + theme.GOOD + "", "" + theme.GOOD_HOVER + "")
        self.btn_dup = self.create_action_btn("duplicate (0)", "{theme.LINK_ALT}", "{theme.HIGHLIGHT}")
        self.btn_del = self.create_action_btn("delete (0)", "" + theme.BAD + "", "" + theme.BAD_HOVER + "")
        self.btn_fav = self.create_action_btn("favorite (0)", "{theme.LINK_ALT}", "{theme.HIGHLIGHT}")
        self.f_ftr_layout.addStretch()

        self.btn_run.clicked.connect(self._run_selected)
        self.file_model.selectionChanged.connect(lambda c: [self.btn_run.setText(f"run ({c})"), self.btn_dup.setText(f"duplicate ({c})"), self.btn_del.setText(f"delete ({c})"), self.btn_fav.setText(f"favorite ({c})")])

        self.tree_view.doubleClicked.connect(self._on_double_click)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self.show_item_menu)

    def _selected_full_paths(self):
        return [self.project_path / p for p in self.file_model.get_selected_files()]

    def _run_selected(self):
        for p in self._selected_full_paths(): self.script_selected.emit(p)

    def _on_double_click(self, index):
        from PySide6.QtGui import QCursor
        pos = self.tree_view.viewport().mapFromGlobal(QCursor.pos())
        rect = self.tree_view.visualRect(index)
        if index.column() == 0 and (pos.x() - rect.x() < 40):
            return

        path_str = self.proxy_model.data(index, Qt.UserRole)
        is_dir = self.proxy_model.data(index, Qt.UserRole + 1) == "dir"
        if not is_dir and path_str:
            full = self.project_path / path_str
            self.script_selected.emit(full)
            self.file_selected.emit(full)

    def show_item_menu(self, pos):
        index = self.tree_view.indexAt(pos)
        menu = QMenu(self)
        menu.setStyleSheet("background-color: " + theme.EDITOR_BG + "; color: " + theme.EDITOR_FG + "; border: 1px solid " + theme.HAIRLINE + ";")
        if index.isValid() and self.proxy_model.data(index, Qt.UserRole + 1) != "dir":
            full = self.project_path / self.proxy_model.data(index, Qt.UserRole)
            act_open = QAction("Open in Editor", self)
            act_open.triggered.connect(lambda: self.script_selected.emit(full))
            menu.addAction(act_open)

            act_exp = QAction("Show in File Explorer", self)
            act_exp.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(full.parent))))
            act_copy_path = QAction("Copy File Path", self)
            act_copy_path.triggered.connect(lambda: QGuiApplication.clipboard().setText(str(full)))
            menu.addAction(act_exp)
            menu.addAction(act_copy_path)
        menu.exec(self.tree_view.mapToGlobal(pos))
