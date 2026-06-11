"""Skill store (patch456, F10 v1) - pending installs + installed browse.
Reads via the controller (never the store directly). Mount beside Skill log."""
from pathlib import Path
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTreeWidget, QTreeWidgetItem, QSizePolicy)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

_AUTH_COLOR = {"read": "#1f6feb", "write": "#d29922", "shell": "#f85149"}
_LINK = ("QPushButton { background: transparent; font-size: 11px; border: none;"
         " padding: 2px 6px; } QPushButton:hover { text-decoration: underline; }")


class SkillStorePanel(QWidget):
    """Mount via WorkshopPanel.add_section. refresh() rebuilds both lists."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self); lay.setContentsMargins(6, 6, 6, 6); lay.setSpacing(4)
        top = QHBoxLayout()
        self._summary = QLabel("")
        self._summary.setStyleSheet("color: #8b949e; font-size: 11px;")
        btn = QPushButton("refresh")
        btn.setStyleSheet(_LINK + "QPushButton { color: #79c0ff; }")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self.refresh)
        top.addWidget(self._summary); top.addStretch(); top.addWidget(btn)
        lay.addLayout(top)
        self._tree = QTreeWidget()
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels(["skill", "detail"])
        self._tree.setStyleSheet(
            "QTreeWidget { background: #0d1117; color: #c9d1d9; "
            "border: 1px solid #2d2d2d; font-size: 12px; }"
            "QHeaderView::section { background: #161b22; color: #8b949e; "
            "border: none; padding: 4px; font-size: 11px; }")
        self._tree.setColumnWidth(0, 200)
        self._tree.setStyleSheet(self._tree.styleSheet() + "QTreeWidget::item { margin: 1px 0; }")  # patch456b: row breathing test
        lay.addWidget(self._tree, 1)

    def _project_root(self):
        try:
            return Path(self._c.window.project_path)
        except Exception:
            return Path.cwd()

    def refresh(self):
        try:
            pending = self._c.pending_skill_installs()
        except Exception:
            pending = []
        try:
            from dev_center.core.skills import discover_skills
            skills = discover_skills(self._project_root())
        except Exception:
            skills = []
        self._tree.clear()
        self._summary.setText(
            f"{len(skills)} installed \u00b7 {len(pending)} pending approval")
        pend = QTreeWidgetItem([f"Pending installs ({len(pending)})", ""])
        pend.setForeground(0, QColor("#d29922"))
        self._tree.addTopLevelItem(pend)
        if not pending:
            pend.addChild(QTreeWidgetItem(["(none)", ""]))
        for r in pending:
            it = QTreeWidgetItem([r["name"], f"seq {r['seq']}"])
            pend.addChild(it)
            row = QWidget(); h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0); h.setSpacing(10)
            bi = QPushButton("\u2713 Install")
            bi.setStyleSheet(_LINK + "QPushButton { color: #3fb950; font-weight: bold; }")
            bd = QPushButton("\u2717 Discard")
            bd.setStyleSheet(_LINK + "QPushButton { color: #f85149; }")
            for b in (bi, bd):
                b.setCursor(Qt.CursorShape.PointingHandCursor); h.addWidget(b)
            h.addStretch()
            name, eid = r["name"], r["event_id"]
            bi.clicked.connect(lambda _=False, n=name: self._install(n))
            bd.clicked.connect(lambda _=False, e=eid: self._discard(e))
            act = QTreeWidgetItem(["", ""]); it.addChild(act)
            self._tree.setItemWidget(act, 1, row)
        inst = QTreeWidgetItem([f"Installed ({len(skills)})", ""])
        self._tree.addTopLevelItem(inst)
        for s in skills:
            it = QTreeWidgetItem([s.name, s.description[:80]])
            it.setForeground(0, QColor(_AUTH_COLOR.get(s.write_authority, "#c9d1d9")))
            it.addChild(QTreeWidgetItem(["source", s.source]))
            it.addChild(QTreeWidgetItem(["write_authority", s.write_authority]))
            it.addChild(QTreeWidgetItem(["thinking", s.thinking]))
            inst.addChild(it)
        pend.setExpanded(True); inst.setExpanded(True)

    def _install(self, name):
        try:
            self._c.install_skill(name)
        except Exception as e:
            self._summary.setText(f"install failed: {e}")
            return
        self.refresh()

    def _discard(self, event_id):
        try:
            self._c.discard_skill_install(event_id)
        except Exception as e:
            self._summary.setText(f"discard failed: {e}")
            return
        self.refresh()
