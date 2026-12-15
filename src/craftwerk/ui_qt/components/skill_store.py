"""Skill store - pending installs and a browse of the installed skills.

Reads via the controller, never the store directly. Mounted beside the Skill log."""

from pathlib import Path
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QSizePolicy,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from craftwerk.ui_qt.shared import theme

_AUTH_COLOR = {"read": theme.ACCENT_BLUE, "write": theme.WARN, "shell": theme.BAD}
_LINK = (
    "QPushButton { background: transparent; font-size: 11px; border: none;"
    " padding: 2px 6px; } QPushButton:hover { text-decoration: underline; }"
)


try:
    from agentkern import debug as _dbg

    _dbg.register_channel("skill_store", "Skill store panel actions/errors")
except Exception:
    pass


class SkillStorePanel(QWidget):
    """Mount via WorkshopPanel.add_section. refresh() rebuilds both lists."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self._summary = QLabel("")
        self._summary.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        top.addWidget(self._summary)
        top.addStretch()
        lay.addLayout(top)
        try:
            _s = controller.window.app_config.settings
            self._sort_key = _s.get("skill_store_sort_key", "name")
            self._sort_desc = bool(_s.get("skill_store_sort_desc", False))
        except Exception:
            self._sort_key, self._sort_desc = "name", False

        self._tree = QTreeWidget()
        self._tree.setColumnCount(1)
        self._tree.setHeaderLabels(["skill"])
        self._tree.setHeaderHidden(True)  # custom header bar below
        from craftwerk.ui_qt.components.token_inspector import _HtmlCol0Delegate as _HtmlD, _HTML_ROLE as _HROLE

        self._tree.setItemDelegateForColumn(0, _HtmlD(self._tree))
        self._html_role = _HROLE

        self._tree.setStyleSheet(
            f"QTreeWidget {{ background: {theme.BG}; color: {theme.FG}; border: 1px solid {theme.HAIRLINE}; font-size: 12px; }}QHeaderView::section {{ background: {theme.BG_HEADER}; color: {theme.FG_MUTE}; border: none; padding: 4px; font-size: 11px; }}"
        )
        self._tree.setColumnWidth(0, 200)
        from craftwerk.ui_qt.shared import column_mode

        column_mode.install_column_mode(
            self._tree, "skill_store", lambda: getattr(getattr(self._c, "window", None), "app_config", None)
        )
        self._tree.setStyleSheet(self._tree.styleSheet() + "QTreeWidget::item { margin: 1px 0; }")  # row breathing test
        from PySide6.QtWidgets import QSplitter

        self._split = QSplitter(Qt.Orientation.Horizontal)
        _hb = QWidget()  # header-look sort bar (no extra columns)
        _hb.setStyleSheet(f"background: {theme.BG_HEADER};")
        _hbl = QHBoxLayout(_hb)
        _hbl.setContentsMargins(4, 0, 4, 0)
        _hbl.setSpacing(14)
        _hstyle = f"QPushButton {{ background: transparent; border: none; font-weight: normal; color: {theme.FG_MUTE}; font-size: 11px; padding: 4px 0; text-align: left; }} QPushButton:hover {{ color: {theme.FG}; }}"
        self._sort_btns = {}
        for _k, _lbl in (("name", "skill"), ("authority", "authority"), ("source", "source")):
            _b = QPushButton(_lbl)
            _b.setStyleSheet(_hstyle)
            _b.setCursor(Qt.CursorShape.PointingHandCursor)
            _b.clicked.connect(lambda _=False, kk=_k: self._set_sort(kk))
            self._sort_btns[_k] = _b
            _hbl.addWidget(_b)
        _hbl.addStretch()
        _tw = QWidget()  # bar + tree as ONE splitter pane
        _tv = QVBoxLayout(_tw)
        _tv.setContentsMargins(0, 0, 0, 0)
        _tv.setSpacing(0)
        _tv.addWidget(_hb)
        _tv.addWidget(self._tree, 1)
        self._split.addWidget(_tw)
        _det = QWidget()
        _dv = QVBoxLayout(_det)
        _dv.setContentsMargins(10, 8, 10, 8)
        _dv.setSpacing(8)
        # scrollable detail pane (text was clipped/compressed unreadably)
        from PySide6.QtWidgets import QScrollArea

        _scr = QScrollArea()
        _scr.setWidget(_det)
        _scr.setWidgetResizable(True)
        _scr.setFrameShape(QScrollArea.Shape.NoFrame)
        _scr.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        from PySide6.QtWidgets import QGridLayout

        self._d_name = QLabel("")
        self._d_name.setTextFormat(Qt.TextFormat.RichText)
        # list-header grey, header size +2px
        self._d_name.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 12px; font-weight: bold;")

        def _sep():
            s = QWidget()  # true 1px hairline (QFrame HLine draws 2)
            s.setFixedHeight(1)
            s.setStyleSheet(f"background: {theme.HAIRLINE};")
            return s

        self._d_desc = QLabel("(select a skill)")
        self._d_desc.setWordWrap(True)
        self._d_desc.setStyleSheet(f"color: {theme.FG_SOFT};")  # a notch below standard
        try:  # the app font no longer carries a POINT size (pointSize()
            # returns -1 under setPixelSize, which pinned this label at 6pt).
            _skill_style = self._c.window.app_config.settings
        except Exception:
            _skill_style = {}
        _f = self._d_desc.font()
        _f.setPixelSize(max(6, theme.px_for("ui_font_size", _skill_style) - 1))
        self._d_desc.setFont(_f)
        self._d_grid_w = QWidget()
        self._d_grid = QGridLayout(self._d_grid_w)
        self._d_grid.setContentsMargins(0, 0, 0, 0)
        self._d_grid.setHorizontalSpacing(14)
        self._d_grid.setVerticalSpacing(3)
        self._d_grid.setColumnStretch(1, 1)
        _row = QWidget()
        _h = QHBoxLayout(_row)
        _h.setContentsMargins(0, 4, 0, 0)
        _h.setSpacing(10)

        def _mk(txt, cb, color="{theme.LINK}"):
            b = QPushButton(txt)
            b.setStyleSheet(_LINK + "QPushButton { color: %s; }" % color)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(cb)
            _h.addWidget(b)
            return b

        self._b_open = _mk("Open in editor", self._act_open)
        self._b_start = _mk("Start", self._act_start)
        self._b_expl = _mk("Explain", self._act_explain)
        self._b_tog = _mk("Deactivate", self._act_toggle, theme.WARN)
        self._b_del = _mk("Delete", self._act_delete, theme.BAD)
        _h.addStretch()
        for w in (self._d_name, _sep(), self._d_desc, self._d_grid_w, _sep(), _row):
            _dv.addWidget(w)
        _dv.addStretch()
        _det.setObjectName("skillDetail")
        _det.setStyleSheet(f"#skillDetail {{ background: {theme.BG}; border: 1px solid {theme.HAIRLINE}; }}")
        self._split.addWidget(_scr)  # scroll wrapper hosts _det
        self._split.setSizes([300, 280])
        self._split.setStyleSheet(f"QSplitter::handle {{ background: {theme.HAIRLINE}; width: 4px; }}")
        self._sel = None
        for b in (self._b_open, self._b_start, self._b_expl, self._b_tog, self._b_del):
            b.setVisible(False)
        self._tree.currentItemChanged.connect(self._on_select)
        lay.addWidget(self._split, 1)

    def _project_root(self):
        try:
            return Path(self._c.window.project_path)
        except Exception:
            return Path.cwd()

    def refresh(self):
        self._update_sort_buttons()
        try:
            pending = self._c.pending_skill_installs()
        except Exception:
            pending = []
        try:
            from agentkern.skills import discover_skills

            skills = discover_skills(self._project_root(), include_disabled=True)
        except Exception:
            skills = []
        self._tree.clear()
        self._summary.setText(f"{len(skills)} installed \u00b7 {len(pending)} pending approval")
        pend = QTreeWidgetItem([f"Pending installs ({len(pending)})", ""])
        pend.setForeground(0, QColor(theme.WARN))
        self._tree.addTopLevelItem(pend)
        if not pending:
            pend.addChild(QTreeWidgetItem(["(none)", ""]))
        for r in pending:
            it = QTreeWidgetItem([f"{r['name']}  (seq {r['seq']})"])
            pend.addChild(it)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(10)
            bi = QPushButton("\u2713 Install")
            bi.setStyleSheet(_LINK + "QPushButton { color: " + theme.GOOD + "; font-weight: bold; }")
            bd = QPushButton("\u2717 Discard")
            bd.setStyleSheet(_LINK + "QPushButton { color: " + theme.BAD + "; }")
            for b in (bi, bd):
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                h.addWidget(b)
            h.addStretch()
            name, eid = r["name"], r["event_id"]
            bi.clicked.connect(lambda _=False, n=name: self._install(n))
            bd.clicked.connect(lambda _=False, e=eid: self._discard(e))
            act = QTreeWidgetItem(["", ""])
            it.addChild(act)
            self._tree.setItemWidget(act, 0, row)
        inst = QTreeWidgetItem([f"Installed ({len(skills)})", ""])
        self._tree.addTopLevelItem(inst)
        keyf = {
            "name": lambda s: s.name,
            "authority": lambda s: (s.write_authority, s.name),
            "source": lambda s: (s.source, s.name),
        }[self._sort_key]
        # open spans (active=True) -> [active] marker
        try:
            _act_names = {sp.get("name") for sp in (self._c.skill_spans_rows() or []) if sp.get("active")}
        except Exception:
            _act_names = set()
        for s in sorted(skills, key=keyf, reverse=self._sort_desc):
            grp = "system" if s.source == "default" else "project"
            agent_flag = str(s.raw_frontmatter.get("authored_by", "")).lower() == "agent"
            it = QTreeWidgetItem([s.name + (" [A]" if agent_flag else "")])
            it.setIcon(0, self._icon_lock() if grp == "system" else self._icon_led(s.enabled))
            if s.name in _act_names:  # same-column grey marker
                _auth = _AUTH_COLOR.get(s.write_authority, theme.FG)
                it.setData(
                    0,
                    self._html_role,
                    '<span style="color:%s;">%s</span>'
                    ' <span style="color:" + theme.FG_MUTE + "; font-size:11px;">[active]</span>'
                    % (_auth, s.name + (" [A]" if agent_flag else "")),
                )
            it.setForeground(0, QColor(_AUTH_COLOR.get(s.write_authority, theme.FG)))
            it.setData(
                0,
                Qt.ItemDataRole.UserRole,
                {
                    "name": s.name,
                    "grp": grp,
                    "agent": agent_flag,
                    "enabled": s.enabled,
                    "desc": s.description,
                    "wa": s.write_authority,
                    "think": s.thinking,
                    "path": str(s.path),
                    "rel": s.relative_path,
                    "span_active": s.name in _act_names,
                },
            )
            inst.addChild(it)
        pend.setExpanded(True)
        inst.setExpanded(True)
        try:
            want = self._c.window.app_config.settings.get("skill_store_selected")
        except Exception:
            want = None
        if want:
            for k in range(inst.childCount()):
                ch = inst.child(k)
                d = ch.data(0, Qt.ItemDataRole.UserRole)
                if d and d["name"] == want:
                    self._tree.setCurrentItem(ch)
                    break
        self._on_select(self._tree.currentItem())  # detail re-render on every refresh (same-selection fix)

    def _icon_led(self, on):
        from PySide6.QtGui import QPixmap, QPainter, QIcon, QBrush

        pm = QPixmap(14, 14)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(theme.GOOD if on else theme.BAD)))
        p.drawEllipse(3, 3, 7, 7)
        p.end()
        return QIcon(pm)

    def _icon_lock(self):
        from PySide6.QtGui import QPixmap, QPainter, QIcon, QPen

        pm = QPixmap(14, 14)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(theme.FG_MUTE))
        pen.setWidthF(1.4)
        p.setPen(pen)
        p.drawRect(3, 7, 8, 5)
        p.drawArc(4, 2, 6, 8, 0, 180 * 16)
        p.end()
        return QIcon(pm)

    def _on_select(self, cur, _prev=None):
        d = cur.data(0, Qt.ItemDataRole.UserRole) if cur is not None else None
        self._sel = d
        for b in (self._b_open, self._b_start, self._b_expl, self._b_tog, self._b_del):
            b.setVisible(bool(d))
        if not d:
            self._d_name.setText("")
            self._d_desc.setText("(select a skill)")
            self._set_meta([])
            return
        badges = []
        if d["agent"]:
            badges.append(f'<span style="color:{theme.WARN};">[agent-authored]</span>')
        badges.append(
            '<span style="color:%s;">[%s]</span>'
            % (theme.GOOD if d["enabled"] else theme.BAD, "enabled" if d["enabled"] else "disabled")
        )  # rename
        if d.get("span_active"):
            badges.append(f'<span style="color:{theme.FG_MUTE};">[active]</span>')
        self._d_name.setText(
            '<span style="color:%s;">%s</span>'
            '<span style="font-weight:normal; font-size:11px;"> &nbsp; %s</span>'
            % (_AUTH_COLOR.get(d["wa"], theme.FG), d["name"], " ".join(badges))
        )
        self._d_desc.setText(d["desc"])
        n_spans, last = 0, None  # live usage from spans, no new storage
        _open_sp = None
        try:
            for sp in self._c.skill_spans_rows() or []:
                if sp.get("name") == d["name"]:
                    n_spans += 1
                    if sp.get("active"):
                        _open_sp = sp
                    fs = sp.get("from_seq")
                    if fs is not None and (last is None or fs > last):
                        last = fs
        except Exception:
            pass
        used = "%d span%s" % (n_spans, "" if n_spans == 1 else "s")
        if last is not None:
            used += " \u00b7 last seq %s" % last
        _meta = [  # span row only while a span is open
        ]
        if _open_sp is not None:
            _meta.append(
                (
                    "span",
                    "active since seq %s \u00b7 %d tool call%s \u00b7 %d file%s"
                    % (
                        _open_sp.get("from_seq"),
                        len(_open_sp.get("tools") or []),
                        "" if len(_open_sp.get("tools") or []) == 1 else "s",
                        len(_open_sp.get("files") or []),
                        "" if len(_open_sp.get("files") or []) == 1 else "s",
                    )
                    + (
                        " / %d evicted" % len(_open_sp.get("files_evicted") or [])
                        if _open_sp.get("files_evicted")
                        else ""
                    ),
                    theme.FG_MUTE,
                    ("evicted:\n" + "\n".join(_open_sp.get("files_evicted"))) if _open_sp.get("files_evicted") else "",
                )
            )
        self._set_meta(
            [
                ("source", d["grp"], theme.FG),
                ("authority", d["wa"], _AUTH_COLOR.get(d["wa"], theme.FG)),
                ("thinking", str(d["think"]), theme.FG),
                ("used", used, theme.FG),
            ]
            + _meta
            + [
                ("folder", d["rel"], theme.FG_FAINT),
            ]
        )
        self._b_tog.setText("Deactivate" if d["enabled"] else "Activate")
        try:
            cfg = self._c.window.app_config
            cfg.settings["skill_store_selected"] = d["name"]
            if hasattr(cfg, "save"):
                cfg.save()
        except Exception as e:
            self._fail(f"selection persist failed: {e}")
        self._b_del.setVisible(d["grp"] != "system")

    def _set_meta(self, rows):
        # stacked label/value grid (clears + rebuilds)
        while self._d_grid.count():
            w = self._d_grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, _item_row in enumerate(rows):
            k, v, col = _item_row[:3]
            _tip = _item_row[3] if len(_item_row) > 3 else ""
            lk = QLabel(k)
            lk.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
            lv = QLabel(str(v))
            lv.setStyleSheet("color: %s; font-size: 11px;" % col)
            lv.setWordWrap(True)
            if _tip:
                lv.setToolTip(_tip)
            self._d_grid.addWidget(lk, i, 0, Qt.AlignmentFlag.AlignTop)
            self._d_grid.addWidget(lv, i, 1)

    def _act_open(self):
        if self._sel:
            self._open_editor(self._sel["path"])

    def _act_start(self):
        if self._sel:
            self._start(self._sel["name"])

    def _act_explain(self):
        if self._sel:
            self._explain(self._sel["name"], self._sel["rel"])

    def _act_toggle(self):
        if self._sel:
            self._toggle(self._sel["name"], self._sel["enabled"])

    def _act_delete(self):
        if self._sel:
            self._delete(self._sel["name"])

    def _open_editor(self, path):
        for m in ("open_file_in_editor", "open_file", "open_in_editor"):
            if hasattr(self._c, m):
                try:
                    getattr(self._c, m)(path)
                except Exception as e:
                    self._fail(f"open failed: {e}")
                return
        self._summary.setText("open-in-editor: no controller hook found (report method name)")

    def _fail(self, msg):
        self._summary.setText(msg)
        try:
            from agentkern import debug

            debug.log("skill_store", msg)
        except Exception:
            pass

    def _send(self, text):
        # send_message() reads the chat input box - fill it, then trigger.
        try:
            self._c.window.chat_panel.input_box.setPlainText(text)
            self._c.send_message()
        except Exception as e:
            self._fail(f"send failed: {e}")

    def _start(self, name):
        self._send(f"use_skill {name}")

    def _explain(self, name, rel):
        self._send(
            f"Read {rel} and explain what the '{name}' skill does, when to use it, "
            "and its stop condition. Do NOT enter the skill span."
        )

    def _toggle(self, name, cur_enabled):
        try:
            from agentkern.skills import set_skill_enabled

            set_skill_enabled(self._project_root(), name, not cur_enabled)
        except Exception as e:
            self._fail(f"toggle failed: {e}")
            return
        self.refresh()

    def _delete(self, name):
        from PySide6.QtWidgets import QMessageBox

        if (
            QMessageBox.question(self, "Delete skill", f"Delete skill '{name}' from disk? This cannot be undone.")
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            from agentkern.skills import delete_skill

            delete_skill(self._project_root(), name)
        except Exception as e:
            self._fail(f"delete failed: {e}")
            return
        self.refresh()

    def _set_sort(self, key):
        if key == self._sort_key:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_key = key
            self._sort_desc = False
        try:
            cfg = self._c.window.app_config
            cfg.settings["skill_store_sort_key"] = self._sort_key
            cfg.settings["skill_store_sort_desc"] = self._sort_desc
            if hasattr(cfg, "save"):
                cfg.save()
        except Exception as e:
            self._fail(f"sort persist failed: {e}")
        self.refresh()

    def _update_sort_buttons(self):
        # arrows live in the column headers now
        for k, b in self._sort_btns.items():  # arrows on bar buttons
            base = "skill" if k == "name" else k
            arrow = (" \u25b4" if self._sort_desc else " \u25be") if k == self._sort_key else ""
            b.setText(base + arrow)

    def _install(self, name):
        try:
            self._c.install_skill(name)
        except Exception as e:
            self._fail(f"install failed: {e}")
            return
        self.refresh()

    def _discard(self, event_id):
        try:
            self._c.discard_skill_install(event_id)
        except Exception as e:
            self._fail(f"discard failed: {e}")
            return
        self.refresh()
