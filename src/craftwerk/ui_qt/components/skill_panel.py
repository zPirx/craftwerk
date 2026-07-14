"""Workshop skill panel (patch194) — a lens over skill spans.

Native-Qt projection of session_store.skill_spans() via the controller (never
the store directly — mirrors ActiveFilesPanel). One row per skill activation:
name, write_authority, seq range, files edited + tools run within the span.
An ACTIVE (unclosed) span shows an 'active' badge + a force-fold button that
ends the skill (same effect as the agent's end_skill — one algorithm).
"""

from pathlib import Path  # patch506: files loop was dead pre-503
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTreeWidget,
    QTreeWidgetItem, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from craftwerk.ui_qt.shared import theme

_AUTH_COLOR = {"read": "" + theme.ACCENT_BLUE + "", "write": "" + theme.WARN + "", "shell": "" + theme.BAD + ""}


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
        self._summary.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px;")
        link = ("QPushButton { background: transparent; color: " + theme.LINK_ALT + "; "
                "font-size: 11px; border: none; padding: 2px 6px; } "
                "QPushButton:hover { color: " + theme.HIGHLIGHT + "; }")
        top.addWidget(self._summary)
        top.addStretch()
        # patch479: header-click sorting (replaces the 478 button)
        self._sort_col = 0
        self._sort_desc = False
        try:
            _s = self._c.window.app_config.settings
            self._sort_col = int(_s.get("skill_log_sort_col", 0))
            self._sort_desc = bool(_s.get("skill_log_sort_desc", False))
        except Exception:
            pass
        lay.addLayout(top)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels(["skill", "spans"])
        self._tree.setStyleSheet(
            "QTreeWidget { background: " + theme.BG + "; color: " + theme.FG + "; "
            "border: 1px solid " + theme.HAIRLINE + "; font-size: 12px; }"
            "QHeaderView::section { background: " + theme.BG_HEADER + "; color: " + theme.FG_MUTE + "; "
            "border: none; padding: 4px; font-size: 11px; }")
        self._tree.setColumnWidth(0, 320)
        hdr = self._tree.header()  # patch481: text-glyph arrows (467 convention)
        hdr.setSectionsClickable(True)
        hdr.sectionClicked.connect(self._on_header_sort)
        self._sync_headers()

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
            _act_rows = []  # patch504: (row, widget) applied post-attach
        except Exception:
            spans = []
        self._rebuilding = True  # patch477: ignore collapse signals in rebuild
        self._tree.clear()
        active_n = 0
        groups, order = {}, []
        for sp in spans:
            n = sp.get("name", "(unnamed)")
            if n not in groups:
                groups[n] = []
                order.append(n)
            groups[n].append(sp)

        def _g_key(n):
            g = groups[n]
            act = any(bool(s.get("active")) for s in g)
            sec = len(g) if self._sort_col == 1 else n.lower()
            return (0 if act else 1, sec)
        order.sort(key=_g_key)
        if self._sort_desc:  # patch479: flip, active stays pinned
            pin = [n for n in order if any(s.get("active") for s in groups[n])]
            rest = [n for n in order if n not in pin]
            order = pin + rest[::-1]
        try:
            collapsed = set(self._c.window.app_config.settings.get(
                "skill_log_groups_collapsed", []) or [])
        except Exception:
            collapsed = set()

        for gname in order:
            g = groups[gname]
            g_active = any(bool(s.get("active")) for s in g)
            grp = QTreeWidgetItem([gname, "%d span%s%s" % (
                len(g), "" if len(g) == 1 else "s",
                " · active" if g_active else "")])
            grp.setData(0, Qt.ItemDataRole.UserRole, "grp:" + gname)
            if g_active:
                grp.setForeground(0, QColor("" + theme.GOOD + ""))
                grp.setForeground(1, QColor("" + theme.GOOD + ""))

            for sp in sorted(g, key=lambda s: (
                    0 if s.get("active") else 1, -(s.get("from_seq") or 0))):
                name = sp.get("name", "(unnamed)")
                auth = sp.get("write_authority", "read")
                frm = sp.get("from_seq")
                to = sp.get("to_seq")
                is_active = bool(sp.get("active"))
                if is_active:
                    active_n += 1
                rng = f"seq {frm}\u2192{to}" if to is not None else f"seq {frm}\u2192(open)"
                head = QTreeWidgetItem([rng, "active" if is_active else ""])
                head.setForeground(0, QColor(_AUTH_COLOR.get(auth, "" + theme.FG + "")))
                head.setData(0, Qt.ItemDataRole.UserRole, sp.get("event_id"))

                auth_item = QTreeWidgetItem(["write_authority", auth])
                auth_item.setForeground(1, QColor(_AUTH_COLOR.get(auth, "" + theme.FG_MUTE + "")))
                head.addChild(auth_item)

                files = sp.get("files") or []
                f_parent = QTreeWidgetItem(["files edited", str(len(files))])
                for fp in files:
                    f_parent.addChild(QTreeWidgetItem([Path(fp).name, fp]))
                head.addChild(f_parent)

                tools = sp.get("tools") or []
                counts = {}
                for tn in tools:
                    counts[tn] = counts.get(tn, 0) + 1
                t_parent = QTreeWidgetItem(["tools run", str(len(tools))])
                for tn, cnt in counts.items():
                    t_parent.addChild(QTreeWidgetItem(
                        [tn, f"\u00d7{cnt}" if cnt > 1 else ""]))
                head.addChild(t_parent)

                meta = {}
                try:
                    meta = self._c.skill_meta(name) or {}
                except Exception:
                    meta = {}
                _warns = meta.get("warnings") or []
                if _warns:
                    w_parent = QTreeWidgetItem([f"\u26a0 warnings ({len(_warns)})", ""])
                    w_parent.setForeground(0, QColor("" + theme.BAD + ""))
                    for _w in _warns:
                        wi = QTreeWidgetItem([_w, ""])
                        wi.setForeground(0, QColor("" + theme.BAD + ""))
                        w_parent.addChild(wi)
                    head.addChild(w_parent)

                if is_active:
                    head.setForeground(0, QColor("" + theme.GOOD + ""))
                    head.setForeground(1, QColor("" + theme.GOOD + ""))

                act_row = QTreeWidgetItem(["", ""])
                head.insertChild(0, act_row)
                act_holder = QWidget()
                ah = QHBoxLayout(act_holder)
                ah.setContentsMargins(0, 0, 0, 0)
                ah.setSpacing(12)
                _link = ("QPushButton { background: transparent; color: " + theme.LINK + "; "
                         "border: none; padding: 0; font-size: 11px; } "
                         "QPushButton:hover { color: " + theme.HIGHLIGHT + "; }")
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
                        "QPushButton { background: transparent; color: " + theme.WARN + "; "
                        "border: none; padding: 0; font-size: 11px; "
                        "font-weight: bold; } QPushButton:hover { color: " + theme.WARN_HOVER + "; }")
                    b_end.setCursor(Qt.CursorShape.PointingHandCursor)
                    b_end.setToolTip("Force-fold (end) this active skill,\n"
                                     "releasing its write_authority lock.")
                    b_end.clicked.connect(self._force_fold)
                else:
                    b_end.setStyleSheet(
                        "QPushButton { background: transparent; color: " + theme.FG_DIM + "; "
                        "border: none; padding: 0; font-size: 11px; }")
                    b_end.setEnabled(False)
                    b_end.setToolTip("No active skill to end.\n"
                                     "Active only while a skill span is open.")
                ah.addWidget(b_inspect)
                ah.addWidget(b_open)
                ah.addWidget(b_end)
                ah.addStretch()
                grp.addChild(head)
                _act_rows.append((act_row, act_holder))  # patch504
                if is_active:
                    head.setExpanded(True)

            self._tree.addTopLevelItem(grp)
            for _r4, _w4 in _act_rows:  # patch504: items are IN the tree now
                self._tree.setItemWidget(_r4, 0, _w4)
            _act_rows = []
            grp.setExpanded(g_active or gname not in collapsed)

        if not getattr(self, "_grp_wired", False):
            self._grp_wired = True  # patch477: wire once, survives refreshes
            self._tree.itemExpanded.connect(lambda it: self._grp_state(it, True))
            self._tree.itemCollapsed.connect(lambda it: self._grp_state(it, False))
        self._rebuilding = False

        self._summary.setText(
            f"{len(spans)} skill span{'s' if len(spans) != 1 else ''}"
            + f" \u00b7 {len(order)} skill{'s' if len(order) != 1 else ''}"
            + (f" \u00b7 {active_n} active" if active_n else ""))

    def _on_header_sort(self, col):
        # patch479: same-col click flips, new col starts ascending
        if col == self._sort_col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col, self._sort_desc = col, False
        try:
            cfg = self._c.window.app_config
            cfg.settings["skill_log_sort_col"] = self._sort_col
            cfg.settings["skill_log_sort_desc"] = self._sort_desc
            cfg.save()
        except Exception:
            pass
        self._sync_headers()
        self.refresh()

    def _sync_headers(self):
        # patch481: same glyph logic as store 467
        hi = self._tree.headerItem()
        for i, base in ((0, "skill"), (1, "spans")):
            arrow = ((" \u25b4" if self._sort_desc else " \u25be")
                     if i == self._sort_col else "")
            hi.setText(i, base + arrow)

    def _grp_state(self, item, expanded):
        # patch477: persist per-group collapse (READ_FIRST s16)
        if getattr(self, "_rebuilding", False) or item.parent() is not None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if not (isinstance(key, str) and key.startswith("grp:")):
            return
        gname = key[4:]
        try:
            cfg = self._c.window.app_config
            cur = set(cfg.settings.get("skill_log_groups_collapsed", []) or [])
            (cur.discard if expanded else cur.add)(gname)
            cfg.settings["skill_log_groups_collapsed"] = sorted(cur)
            cfg.save()
        except Exception:
            pass  # best-effort, never break the panel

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
