"""Workshop skill panel (patch194) — a lens over skill spans.

Native-Qt projection of session_store.skill_spans() via the controller (never
the store directly — mirrors ActiveFilesPanel). One row per skill activation:
name, write_authority, seq range, files edited + tools run within the span.
An ACTIVE (unclosed) span shows an 'active' badge + a force-fold button that
ends the skill (same effect as the agent's end_skill — one algorithm).
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTreeWidget,
    QTreeWidgetItem, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor

_AUTH_COLOR = {"read": "#1f6feb", "write": "#d29922", "shell": "#f85149"}


class SkillSpanPanel(QWidget):
    """Mount via WorkshopPanel.add_section. refresh() pulls spans from the
    controller and rebuilds the tree."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self._summary = QLabel("0 skill spans")
        self._summary.setStyleSheet("color: #8b949e; font-size: 11px;")
        link = ("QPushButton { background: transparent; color: #79c0ff; "
                "font-size: 11px; border: none; padding: 2px 6px; } "
                "QPushButton:hover { color: #a5d6ff; }")
        btn_refresh = QPushButton("refresh")
        btn_refresh.setStyleSheet(link)
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(self._summary)
        top.addStretch()
        top.addWidget(btn_refresh)
        lay.addLayout(top)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels(["skill", "detail"])
        self._tree.setStyleSheet(
            "QTreeWidget { background: #0d1117; color: #c9d1d9; "
            "border: 1px solid #2d2d2d; font-size: 12px; }"
            "QHeaderView::section { background: #161b22; color: #8b949e; "
            "border: none; padding: 4px; font-size: 11px; }")
        self._tree.setColumnWidth(0, 320)
        lay.addWidget(self._tree, 1)
        # patch217: restore persisted column widths, wire coalesced save.
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._persist_columns)
        self._restore_columns()
        self._tree.header().sectionResized.connect(
            lambda *_: self._save_timer.start())


    def _restore_columns(self):
        try:
            cfg = self._c.window.app_config.settings
            widths = cfg.get("skill_panel_columns", []) or []
        except Exception:
            return
        for i, w in enumerate(widths):
            if i < self._tree.columnCount() and isinstance(w, int) and w > 0:
                self._tree.setColumnWidth(i, w)

    def _persist_columns(self):
        try:
            ac = self._c.window.app_config
        except Exception:
            return
        widths = [self._tree.columnWidth(i)
                  for i in range(self._tree.columnCount())]
        try:
            ac.settings["skill_panel_columns"] = widths
            ac.save()
        except Exception:
            pass  # persistence is best-effort; never break the panel.

    def refresh(self):
        try:
            spans = self._c.skill_spans_rows()
        except Exception:
            spans = []
        self._tree.clear()
        active_n = 0
        for sp in spans:
            name = sp.get("name", "(unnamed)")
            auth = sp.get("write_authority", "read")
            frm = sp.get("from_seq")
            to = sp.get("to_seq")
            is_active = bool(sp.get("active"))
            if is_active:
                active_n += 1
            rng = f"seq {frm}→{to}" if to is not None else f"seq {frm}→(open)"
            head = QTreeWidgetItem([f"{name}", rng])
            head.setForeground(0, QColor(_AUTH_COLOR.get(auth, "#c9d1d9")))
            head.setData(0, Qt.ItemDataRole.UserRole, sp.get("event_id"))

            auth_item = QTreeWidgetItem([f"write_authority", auth])
            auth_item.setForeground(1, QColor(_AUTH_COLOR.get(auth, "#8b949e")))
            head.addChild(auth_item)

            files = sp.get("files") or []
            f_parent = QTreeWidgetItem(["files edited", str(len(files))])
            for fp in files:
                f_parent.addChild(QTreeWidgetItem([Path(fp).name, fp]))
            head.addChild(f_parent)

            tools = sp.get("tools") or []
            # collapse to counts per tool name, stable order.
            counts = {}
            for tn in tools:
                counts[tn] = counts.get(tn, 0) + 1
            t_parent = QTreeWidgetItem(["tools run", str(len(tools))])
            for tn, cnt in counts.items():
                t_parent.addChild(QTreeWidgetItem(
                    [tn, f"×{cnt}" if cnt > 1 else ""]))
            head.addChild(t_parent)

            # patch199b: warnings (199a) + always-present inspect/editor row.
            meta = {}
            try:
                meta = self._c.skill_meta(name) or {}
            except Exception:
                meta = {}
            _warns = meta.get("warnings") or []
            if _warns:
                w_parent = QTreeWidgetItem([f"\u26a0 warnings ({len(_warns)})", ""])
                w_parent.setForeground(0, QColor("#f85149"))
                for _w in _warns:
                    wi = QTreeWidgetItem([_w, ""])
                    wi.setForeground(0, QColor("#f85149"))
                    w_parent.addChild(wi)
                head.addChild(w_parent)

            if is_active:
                head.setForeground(0, QColor("#3fb950"))
                head.setForeground(1, QColor("#3fb950"))

            # inspect / open / end row, in the skill column (col 0), directly
            # under the head and above write_authority. end is permanent:
            # amber+enabled when active, greyed+disabled otherwise.
            act_row = QTreeWidgetItem(["", ""])
            head.insertChild(0, act_row)
            act_holder = QWidget()
            ah = QHBoxLayout(act_holder)
            ah.setContentsMargins(0, 0, 0, 0)
            ah.setSpacing(12)
            _link = ("QPushButton { background: transparent; color: #58a6ff; "
                     "border: none; padding: 0; font-size: 11px; } "
                     "QPushButton:hover { color: #a5d6ff; }")
            b_inspect = QPushButton("inspect")
            b_inspect.setStyleSheet(_link)
            b_inspect.setCursor(Qt.CursorShape.PointingHandCursor)
            b_inspect.setToolTip("Ask the agent how this skill works,\n"
                                 "and to repair it if it has warnings\n"
                                 "(it backs up the original first).")
            b_inspect.clicked.connect(lambda _=0, n=name: self._inspect(n))
            b_open = QPushButton("open")
            b_open.setStyleSheet(_link)
            b_open.setCursor(Qt.CursorShape.PointingHandCursor)
            b_open.setToolTip("Open this skill's SKILL.md\nin the Monaco editor tab.")
            b_open.clicked.connect(lambda _=0, n=name: self._open_editor(n))
            b_end = QPushButton("end")
            if is_active:
                b_end.setStyleSheet(
                    "QPushButton { background: transparent; color: #d29922; "
                    "border: none; padding: 0; font-size: 11px; "
                    "font-weight: bold; } QPushButton:hover { color: #f0b429; }")
                b_end.setCursor(Qt.CursorShape.PointingHandCursor)
                b_end.setToolTip("Force-fold (end) this active skill,\n"
                                 "releasing its write_authority lock.")
                b_end.clicked.connect(self._force_fold)
            else:
                b_end.setStyleSheet(
                    "QPushButton { background: transparent; color: #484f58; "
                    "border: none; padding: 0; font-size: 11px; }")
                b_end.setEnabled(False)
                b_end.setToolTip("No active skill to end.\n"
                                 "Active only while a skill span is open.")
            ah.addWidget(b_inspect)
            ah.addWidget(b_open)
            ah.addWidget(b_end)
            ah.addStretch()
            self._tree.setItemWidget(act_row, 0, act_holder)

            self._tree.addTopLevelItem(head)
            if is_active:
                head.setExpanded(True)

        self._summary.setText(
            f"{len(spans)} skill span{'s' if len(spans) != 1 else ''}"
            + (f" · {active_n} active" if active_n else ""))

    def _force_fold(self):
        try:
            self._c.force_fold_skill()
        except Exception:
            pass
        self.refresh()

    def _inspect(self, name):
        try:
            self._c.inspect_skill(name)
        except Exception:
            pass

    def _open_editor(self, name):
        try:
            self._c.open_skill_in_editor(name)
        except Exception:
            pass
