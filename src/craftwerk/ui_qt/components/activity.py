"""Activity panel — running log of file edits done by the agent.

Extracted from components/__init__.py in patch 11.
"""


from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem, QSizePolicy,
)
from craftwerk.ui_qt.shared import theme

class ActivityPanel(QWidget):
    def __init__(self, project_root):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.project_root = project_root
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.list = QListWidget()
        self.list.setStyleSheet("background: " + theme.EDITOR_BG + "; border: none;")
        self.list.itemDoubleClicked.connect(lambda i: QDesktopServices.openUrl(QUrl.fromLocalFile(i.data(Qt.UserRole))))
        layout.addWidget(self.list)

    def log_action(self, icon, action, target, filepath=None):
        item = QListWidgetItem(f"{icon} [{action}] {target}")
        if filepath: item.setData(Qt.UserRole, str(self.project_root / filepath))
        self.list.insertItem(0, item)
