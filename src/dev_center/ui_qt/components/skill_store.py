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


try:
    from dev_center.core import debug as _dbg
    _dbg.register_channel("skill_store", "Skill store panel actions/errors")
except Exception:
    pass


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
        srt = QHBoxLayout(); srt.setSpacing(8)
        _sl = QLabel("sort:"); _sl.setStyleSheet("color: #8b949e; font-size: 11px;")
        srt.addWidget(_sl)
        try:
            _s = controller.window.app_config.settings
            self._sort_key = _s.get("skill_store_sort_key", "name")
            self._sort_desc = bool(_s.get("skill_store_sort_desc", False))
        except Exception:
            self._sort_key, self._sort_desc = "name", False
        self._sort_btns = {}
        for _k in ("name", "authority", "source"):
            _b = QPushButton(_k)
            _b.setCursor(Qt.CursorShape.PointingHandCursor)
            _b.clicked.connect(lambda _=False, kk=_k: self._set_sort(kk))
            self._sort_btns[_k] = _b; srt.addWidget(_b)
        srt.addStretch()
        lay.addLayout(srt)
        self._tree = QTreeWidget()
        self._tree.setColumnCount(1)
        self._tree.setHeaderLabels(["skill"])
        self._tree.setStyleSheet(
            "QTreeWidget { background: #0d1117; color: #c9d1d9; "
            "border: 1px solid #2d2d2d; font-size: 12px; }"
            "QHeaderView::section { background: #161b22; color: #8b949e; "
            "border: none; padding: 4px; font-size: 11px; }")
        self._tree.setColumnWidth(0, 200)
        self._tree.setStyleSheet(self._tree.styleSheet() + "QTreeWidget::item { margin: 1px 0; }")  # patch456b: row breathing test
        from PySide6.QtWidgets import QSplitter
        self._split = QSplitter(Qt.Orientation.Horizontal)
        self._split.addWidget(self._tree)
        _det = QWidget(); _dv = QVBoxLayout(_det)
        _dv.setContentsMargins(6, 4, 6, 4); _dv.setSpacing(4)
        self._d_name = QLabel("")
        self._d_name.setStyleSheet("color: #c9d1d9; font-weight: bold;")
        self._d_desc = QLabel("(select a skill)"); self._d_desc.setWordWrap(True)
        self._d_desc.setStyleSheet("color: #bcc4cc;")  # patch469: a notch below standard
        _f = self._d_desc.font(); _f.setPointSize(max(6, _f.pointSize() - 1))
        self._d_desc.setFont(_f)
        self._d_meta = QLabel("")
        self._d_meta.setStyleSheet("color: #8b949e; font-size: 11px;")
        _row = QWidget(); _h = QHBoxLayout(_row)
        _h.setContentsMargins(0, 0, 0, 0); _h.setSpacing(10)
        def _mk(txt, cb, color="#58a6ff"):
            b = QPushButton(txt)
            b.setStyleSheet(_LINK + "QPushButton { color: %s; }" % color)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(cb); _h.addWidget(b); return b
        self._b_open = _mk("Open in editor", self._act_open)
        self._b_start = _mk("Start", self._act_start)
        self._b_expl = _mk("Explain", self._act_explain)
        self._b_tog = _mk("Deactivate", self._act_toggle, "#d29922")
        self._b_del = _mk("Delete", self._act_delete, "#f85149")
        _h.addStretch()
        for w in (self._d_name, self._d_desc, self._d_meta, _row):
            _dv.addWidget(w)
        _dv.addStretch()
        _det.setObjectName("skillDetail")
        _det.setStyleSheet("#skillDetail { background: #0d1117; border: 1px solid #2d2d2d; }")
        self._split.addWidget(_det)
        self._split.setSizes([300, 280])
        self._split.setStyleSheet("QSplitter::handle { background: #2d2d2d; width: 4px; }")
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
            from dev_center.core.skills import discover_skills
            skills = discover_skills(self._project_root(), include_disabled=True)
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
            it = QTreeWidgetItem([f"{r['name']}  (seq {r['seq']})"])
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
            self._tree.setItemWidget(act, 0, row)
        inst = QTreeWidgetItem([f"Installed ({len(skills)})", ""])
        self._tree.addTopLevelItem(inst)
        keyf = {"name": lambda s: s.name,
                "authority": lambda s: (s.write_authority, s.name),
                "source": lambda s: (s.source, s.name)}[self._sort_key]
        for s in sorted(skills, key=keyf, reverse=self._sort_desc):
            grp = "system" if s.source == "default" else "project"
            agent_flag = str(s.raw_frontmatter.get("authored_by", "")).lower() == "agent"
            it = QTreeWidgetItem([s.name + (" [A]" if agent_flag else ""), ""])
            it.setIcon(0, self._icon_lock() if grp == "system" else self._icon_led(s.enabled))
            it.setForeground(0, QColor(_AUTH_COLOR.get(s.write_authority, "#c9d1d9")))
            it.setData(0, Qt.ItemDataRole.UserRole, {
                "name": s.name, "grp": grp, "agent": agent_flag, "enabled": s.enabled,
                "desc": s.description, "wa": s.write_authority, "think": s.thinking,
                "path": str(s.path), "rel": s.relative_path})
            inst.addChild(it)
        pend.setExpanded(True); inst.setExpanded(True)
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

    # --- patch461: painted monochrome icons + selection-driven detail pane ---
    def _icon_led(self, on):
        from PySide6.QtGui import QPixmap, QPainter, QIcon, QBrush
        pm = QPixmap(14, 14); pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#3fb950" if on else "#f85149")))
        p.drawEllipse(3, 3, 7, 7)
        p.end()
        return QIcon(pm)

    def _icon_lock(self):
        from PySide6.QtGui import QPixmap, QPainter, QIcon, QPen
        pm = QPixmap(14, 14); pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#8b949e")); pen.setWidthF(1.4); p.setPen(pen)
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
            self._d_meta.setText("")
            return
        self._d_name.setText(d["name"] + ("  [agent-authored]" if d["agent"] else ""))
        self._d_name.setStyleSheet("color: %s; font-weight: bold;"
                                   % _AUTH_COLOR.get(d["wa"], "#c9d1d9"))
        self._d_desc.setText(d["desc"])
        self._d_meta.setText(
            'source: %s &nbsp;&nbsp; write_authority: <span style="color:%s;">%s</span>'
            ' &nbsp;&nbsp; thinking: %s &nbsp;&nbsp; <span style="color:%s;">[%s]</span>' % (
                d["grp"], _AUTH_COLOR.get(d["wa"], "#c9d1d9"), d["wa"], d["think"],
                "#3fb950" if d["enabled"] else "#f85149",
                "active" if d["enabled"] else "deactivated"))
        self._b_tog.setText("Deactivate" if d["enabled"] else "Activate")
        try:
            cfg = self._c.window.app_config
            cfg.settings["skill_store_selected"] = d["name"]
            if hasattr(cfg, "save"):
                cfg.save()
        except Exception as e:
            self._fail(f"selection persist failed: {e}")
        self._b_del.setVisible(d["grp"] != "system")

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

    # --- patch459: per-skill actions (all HUMAN-ONLY UI paths) ---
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
            from dev_center.core import debug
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
        self._send(f"Read {rel} and explain what the '{name}' skill does, when to use it, "
                   "and its stop condition. Do NOT enter the skill span.")

    def _toggle(self, name, cur_enabled):
        try:
            from dev_center.core.skills import set_skill_enabled
            set_skill_enabled(self._project_root(), name, not cur_enabled)
        except Exception as e:
            self._fail(f"toggle failed: {e}")
            return
        self.refresh()

    def _delete(self, name):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "Delete skill",
                f"Delete skill '{name}' from disk? This cannot be undone.") != QMessageBox.StandardButton.Yes:
            return
        try:
            from dev_center.core.skills import delete_skill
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
        for k, b in self._sort_btns.items():
            on = (k == self._sort_key)
            arrow = (" \u25b4" if self._sort_desc else " \u25be") if on else ""
            b.setText(k + arrow)
            b.setStyleSheet(
                _LINK
                + "QPushButton { color: #8b949e; font-size: 11px; font-weight: normal; }"
                  "QPushButton:hover { color: #c9d1d9; text-decoration: none; }")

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
