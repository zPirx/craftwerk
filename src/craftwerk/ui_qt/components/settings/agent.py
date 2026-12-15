"""The Agent section: limits, compaction, thinking and the curation matrix."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from craftwerk.ui_qt.shared import theme


class AgentMixin:
    """The agent part of SettingsPanel."""

    def build_agent_section(self):
        sec = self.create_section("Agent")
        self._build_agent_limits(sec)
        self._build_write_scope(sec)
        self._build_docker_row(sec)
        self._build_curation_matrix(sec)

    def _build_agent_limits(self, sec):
        """The thinking budget, the compaction sliders, the read cap and the confirm and backup row."""
        b_row = QHBoxLayout()
        b_row.addWidget(QLabel("Thinking budget:"))  # llama-server ends thinking after this many tokens
        self.bgt_lbl = QLabel()
        self.bgt_lbl.setStyleSheet(f"color: {theme.LINK_ALT}; font-weight: bold;")
        self.bgt_slider = QSlider(Qt.Orientation.Horizontal)
        self.bgt_slider.setRange(0, 32768)
        self.bgt_slider.setSingleStep(1024)
        self.bgt_slider.setToolTip("Tokens the model may think per answer; all the way left is unlimited.")
        self.bgt_slider.setValue(int(self.app_config.settings.get("thinking_budget_tokens") or 0))

        def _bgt_label(v):
            self.bgt_lbl.setText(f"{v:,} tok" if v > 0 else "unlimited")

        def update_bgt(v):  # only a move writes; 0 clears the budget
            _bgt_label(v)
            if v > 0:
                self.app_config.settings["thinking_budget_tokens"] = v
                self.app_config.save()
            else:
                self.app_config.unset("thinking_budget_tokens")

        self.bgt_slider.valueChanged.connect(update_bgt)
        _bgt_label(self.bgt_slider.value())
        b_row.addWidget(self.bgt_lbl)
        _agrid1043 = QGridLayout()  # 2x2 sliders
        _agrid1043.addLayout(b_row, 0, 0)
        _agrid1043.addWidget(self.bgt_slider, 1, 0)
        c_row = QHBoxLayout()
        c_row.addWidget(QLabel("Compaction keep-tail:"))
        self.cmp_lbl = QLabel()
        self.cmp_lbl.setStyleSheet(f"color: {theme.LINK_ALT}; font-weight: bold;")
        self.cmp_slider = QSlider(Qt.Orientation.Horizontal)
        _mctx = 96000  # scale max with active model n_ctx
        try:
            import yaml

            _md = Path.home() / ".config" / "craftwerk" / "models"
            _sel = self.app_config.settings.get("llm_model", "")
            for _f in _md.glob("*.yaml"):
                _d = yaml.safe_load(_f.read_text())
                if _d and _d.get("model_name") == _sel:
                    _np = _d.get("server_parameters", {}).get("n_ctx", {})
                    _mctx = int(_np.get("default", 96000)) if isinstance(_np, dict) else int(_np)
                    break
        except Exception:
            pass
        self.cmp_slider.setRange(4096, max(8192, _mctx))
        self.cmp_slider.setSingleStep(2048)
        # unset, the slider shows the engine's default - a quarter of the model window - and saves nothing until moved
        self.cmp_slider.setValue(int(self.app_config.settings.get("keep_recent_tokens") or max(4096, _mctx // 4)))
        self.cmp_lbl.setText(f"{self.cmp_slider.value():,} tok")

        def update_cmp(v):
            self.cmp_lbl.setText(f"{v:,} tok")
            self.app_config.settings["keep_recent_tokens"] = v
            self.app_config.save()

        self.cmp_slider.valueChanged.connect(update_cmp)
        c_row.addWidget(self.cmp_lbl)
        _agrid1043.addLayout(c_row, 2, 0)
        _agrid1043.addWidget(self.cmp_slider, 3, 0)
        sec.addLayout(_agrid1043)

        grid = _agrid1043  # one grid, 2 cols
        lbl_read = QLabel("Max tokens per file:")
        lbl_read.setToolTip(
            "Maximum characters the agent reads from a single file into context.<br>Larger files are truncated to this cap.<br>Shown in tokens beside the field — your per-file context budget."
        )
        self.read_lbl = QLabel()
        self.read_lbl.setStyleSheet(f"color: {theme.LINK_ALT}; font-weight: bold;")
        spin_read = QSlider(Qt.Orientation.Horizontal)
        spin_read.setRange(1000, 125000)
        spin_read.setSingleStep(1000)
        from craftwerk.ui_qt.shared import read_cap as _read_cap

        self.read_auto_btn = QPushButton("auto")
        self.read_auto_btn.setToolTip("Clear the dial: read up to half the active model's context window.")
        self.read_slider = spin_read

        def _show_read():  # opening the panel shows the cap and writes nothing
            v = _read_cap.cap_tokens(self.app_config.settings)
            spin_read.blockSignals(True)
            spin_read.setValue(int(v))
            spin_read.blockSignals(False)
            dial = self.app_config.settings.get("max_read_tokens")
            self.read_lbl.setText(f"{v:,} tok" if dial else f"auto · {v:,} tok")
            self.read_auto_btn.setVisible(bool(dial))

        def _upd_read(v):
            self.app_config.settings["max_read_tokens"] = v
            self.app_config.save()
            _show_read()

        def _auto_read():
            self.app_config.unset("max_read_tokens")
            _show_read()

        spin_read.valueChanged.connect(_upd_read)
        self.read_auto_btn.clicked.connect(_auto_read)
        _show_read()
        _rr = QHBoxLayout()
        _rr.addWidget(lbl_read)
        _rr.addWidget(self.read_lbl)
        _rr.addWidget(self.read_auto_btn)
        grid.addLayout(_rr, 0, 2)
        grid.addWidget(spin_read, 1, 2)

        lbl_tools = QLabel("Max Tools/Loop:")
        spin_tools = QSpinBox()
        spin_tools.setRange(1, 100)
        spin_tools.setFixedWidth(80)
        spin_tools.setValue(self.app_config.settings.get("agent_tool_call_limit", 25))
        spin_tools.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"agent_tool_call_limit": v}), self.app_config.save()]
        )

        lbl_conf = QLabel("Confirm Timeout (s):")
        self.conf_lbl = QLabel()
        self.conf_lbl.setStyleSheet(f"color: {theme.LINK_ALT}; font-weight: bold;")
        spin_conf = QSlider(Qt.Orientation.Horizontal)
        spin_conf.setRange(30, 1200)
        spin_conf.setSingleStep(30)
        spin_conf.setValue(self.app_config.settings.get("confirmation_timeout", 300))

        def _upd_conf(v):
            self.conf_lbl.setText(f"{v} s")
            self.app_config.settings["confirmation_timeout"] = v
            self.app_config.save()

        spin_conf.valueChanged.connect(_upd_conf)
        self.conf_lbl.setText(f"{spin_conf.value()} s")  # opening writes nothing
        _cr = QHBoxLayout()
        _cr.addWidget(lbl_conf)
        _cr.addWidget(self.conf_lbl)
        grid.addLayout(_cr, 2, 2)
        grid.addWidget(spin_conf, 3, 2)

        cb_backup = QCheckBox("Backup before edit (SQLite)")
        cb_backup.setChecked(self.app_config.settings.get("agent_backup", True))
        cb_backup.toggled.connect(
            lambda v: [self.app_config.settings.update({"agent_backup": v}), self.app_config.save()]
        )

        cb_docker = QCheckBox("Sandbox uses Docker")
        cb_docker.setChecked(self.app_config.settings.get("sandbox_use_docker", False))
        cb_docker.toggled.connect(
            lambda v: [self.app_config.settings.update({"sandbox_use_docker": v}), self.app_config.save()]
        )

        _bd_row = QHBoxLayout()  # backup | docker | Max Tools/Loop
        _bd_row.addWidget(cb_backup)
        _bd_row.addStretch()
        _bd_row.addWidget(cb_docker)
        _bd_row.addStretch()
        _bd_row.addWidget(lbl_tools)
        _bd_row.addWidget(spin_tools)
        _bd_row.addStretch()
        sec.addLayout(_bd_row)

    def _build_write_scope(self, sec):
        """Which folders the agent may change in this project, saved to .agentkern/agent.json."""
        # which files the agent may change in this project: jail_roots in .agentkern/agent.json, the user's choice
        from craftwerk.ui_qt.shared import write_scope as _ws

        _ws_row = QHBoxLayout()
        _ws_row.addWidget(QLabel("Agent may write:"))
        self.write_scope_editor = _ws.WriteScopeEditor()
        _ws_row.addWidget(self.write_scope_editor, 1)
        sec.addLayout(_ws_row)
        self.write_scope_status = QLabel("")
        self.write_scope_status.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        sec.addWidget(self.write_scope_status)
        _ws_root = _ws.project_root()
        _ws_mode, _ws_folders, _ws_chosen = _ws.read_scope(_ws_root)
        self.write_scope_editor.set_scope(_ws_mode, _ws_folders)
        if not _ws_chosen:
            self.write_scope_status.setText("not chosen for this project yet - the sandbox folders apply")

        def _save_write_scope():
            mode, folders = self.write_scope_editor.value()
            try:
                _ws.write_scope(_ws_root, mode, folders)
            except ValueError as e:
                self.write_scope_status.setText(str(e))
                return
            self.write_scope_status.setText("saved - applies from the next message")

        self.write_scope_editor.changed.connect(_save_write_scope)

    def _build_docker_row(self, sec):
        """The Docker sandbox row: daemon and image status with their buttons."""
        # Live Docker daemon status — polled when the section first opens
        # and after the user clicks 'Start daemon'.
        docker_row = QWidget()
        docker_row.setStyleSheet(
            f"background: {theme.BG_HEADER}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px;"
        )
        dr_layout = QHBoxLayout(docker_row)
        dr_layout.setContentsMargins(4, 4, 4, 4)
        dr_layout.setSpacing(8)
        self._docker_status_lbl = QLabel("● Checking Docker…")
        self._docker_status_lbl.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px; padding: 4px 6px;")
        dr_layout.addWidget(self._docker_status_lbl, 1)

        def _btn(text, c1, c2):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {c1}; font-size: 11px; border: none; padding: 4px 8px; }} QPushButton:hover {{ color: {c2}; }}"
            )
            return b

        self._docker_start_btn = _btn("▶ Start Daemon", theme.GOOD, theme.GOOD_HOVER)
        self._docker_stop_btn = _btn("⏹ Stop Daemon", theme.BAD, theme.BAD_HOVER)
        self._docker_build_btn = _btn("🔨 Build Image", theme.WARN, theme.WARN_HOVER)
        self._docker_remove_btn = _btn("🗑 Remove Image", theme.BAD, theme.BAD_HOVER)

        self._docker_build_btn.setToolTip(
            "Builds the 'craftwerk-sandbox' docker image required for execution.\nRebuild this if project requirements change or you need fresh dependencies."
        )
        self._docker_remove_btn.setToolTip("Removes the 'craftwerk-sandbox' docker image.")

        self._docker_start_btn.clicked.connect(self._start_docker_daemon)
        self._docker_stop_btn.clicked.connect(self._stop_docker_daemon)
        self._docker_build_btn.clicked.connect(self._build_docker_image)
        self._docker_remove_btn.clicked.connect(self._remove_docker_image)

        for btn in [self._docker_start_btn, self._docker_stop_btn, self._docker_build_btn, self._docker_remove_btn]:
            dr_layout.addWidget(btn)
            btn.setVisible(False)

        sec.addWidget(docker_row)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(300, self._refresh_docker_status)

    def _build_curation_matrix(self, sec):
        """The curation matrix: per-kind thinking and autonomy, its presets and the session grant."""
        # curation matrix - foldable, below docker. Presets + per-kind
        # {thinking, autonomy} + session grant + legend. _detect_preset re-selects a
        # preset when the grid matches it (revert an edit -> the preset returns).
        # The autonomy column gates the agent's tool for each kind (save_finding, evict_context, apply_supersede,
        # delete_turns); confirm asks in the approval queue. Distill is no tool call, so only its Thinking box acts.
        _KIND_ROWS = [
            (
                "save_finding",
                "Save finding",
                "The agent records a durable fact it learned. Additive and reversible - safe unattended.",
            ),
            (
                "distill",
                "Distill",
                "The agent compresses a stretch of old conversation into one dense summary, freeing context while keeping the knowledge. Reversible.",
            ),
            (
                "evict",
                "Evict",
                "The agent drops a bulky item (usually a large file it read) out of live context to reclaim space. Content stays recoverable.",
            ),
            (
                "supersede",
                "Supersede finding",
                "The agent replaces an older finding with a newer, better one. The old version is kept in history.",
            ),
            (
                "delete",
                "Delete turns",
                "The agent permanently removes turns from the database. Unrecoverable - the only destructive action, defaults to human-only.",
            ),
        ]
        _AUT = ["autonomous", "confirm", "suggest", "human-only"]
        _AUT_HELP = (
            "<b>autonomous</b>: the agent just does it.<br>"
            "<b>confirm</b>: the agent asks you first, each time.<br>"
            "<b>suggest</b>: the agent proposes it but never runs it.<br>"
            "<b>human-only</b>: only you can do it; the agent never proposes it."
        )
        _PRESETS = {
            "Paranoid": {k: ("human-only", True) for k, _, _ in _KIND_ROWS},
            "Safe": {
                "save_finding": ("confirm", False),
                "distill": ("confirm", False),
                "evict": ("confirm", True),
                "supersede": ("confirm", True),
                "delete": ("human-only", True),
            },
            "Balanced": {
                "save_finding": ("autonomous", False),
                "distill": ("autonomous", False),
                "evict": ("confirm", False),
                "supersede": ("confirm", True),
                "delete": ("human-only", True),
            },
            "Smart": {
                "save_finding": ("autonomous", False),
                "distill": ("autonomous", False),
                "evict": ("confirm", True),
                "supersede": ("confirm", True),
                "delete": ("human-only", True),
            },
            "Autonomous": {
                "save_finding": ("autonomous", False),
                "distill": ("autonomous", False),
                "evict": ("autonomous", False),
                "supersede": ("autonomous", False),
                "delete": ("confirm", True),
            },
        }
        _BUILTIN = list(_PRESETS.keys())
        _DEF_AUT = {
            "save_finding": "autonomous",
            "distill": "autonomous",
            "evict": "autonomous",
            "supersede": "confirm",
            "delete": "human-only",
        }

        # -- fold toggle --
        cur_btn = QPushButton("▼ Curation matrix")
        cur_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cur_btn.setStyleSheet(
            f"text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 13px; padding-top: 10px;"
        )
        cur_btn.setCheckable(True)
        cur_btn.setChecked(True)
        _ck = "curation_matrix_subsection"
        if self.app_config and not self.app_config.settings.get("settings_collapsed", {}).get(_ck, True):
            from PySide6.QtCore import QTimer as _QTc

            _QTc.singleShot(0, lambda b=cur_btn: b.setChecked(False))

        def _save_cur_fold(v, _k=_ck):
            if self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(_k) != v:
                    d[_k] = v
                    self.app_config.save()

        cur_btn.toggled.connect(_save_cur_fold)
        sec.addWidget(cur_btn)

        cur_container = QWidget()
        cur_v = QVBoxLayout(cur_container)
        cur_v.setContentsMargins(10, 0, 0, 0)

        # -- preset row --
        _pr_row = QHBoxLayout()
        _pr_row.addWidget(QLabel("Preset:"))
        self._cur_preset_dd = QComboBox()
        self._cur_preset_dd.setToolTip(
            "A named set of autonomy + thinking values.<br>Editing a cell switches to 'Custom'; reverting to a preset's values re-selects it."
        )
        _pr_row.addWidget(self._cur_preset_dd, 1)

        def _txt_btn(t):
            b = QPushButton(t)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {theme.EDITOR_FG}; font-size: 11px; padding: 4px 8px; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}"
            )
            return b

        _btn_save = _txt_btn("save")
        _btn_remove = _txt_btn("remove")
        _pr_row.addWidget(_btn_save)
        _pr_row.addWidget(_btn_remove)
        cur_v.addLayout(_pr_row)

        # -- session grant (honest label + spacing) --
        cur_v.addSpacing(10)
        cb_grant = QCheckBox("Let the agent act without asking (this session)")
        cb_grant.setToolTip(
            "A scoped, logged relaxation for this session only. It relaxes confirm/human-only to autonomous, so the agent stops pausing for matrix approval.<br><br>It changes WHO authorizes (agent instead of you), never the mechanism - every action is still logged. Genuinely destructive actions (delete) keep their own per-call confirmation and are NOT silently armed by this."
        )
        cb_grant.setChecked(bool(self.app_config.settings.get("autonomy_grant", False)))
        cb_grant.toggled.connect(
            lambda v: [self.app_config.settings.update({"autonomy_grant": bool(v)}), self.app_config.save()]
        )
        cur_v.addWidget(cb_grant)
        cur_v.addSpacing(10)

        # -- the grid --
        _cur_grid = QGridLayout()
        _cur_grid.setSpacing(10)
        _h_dec = QLabel("Decision")
        _h_dec.setStyleSheet("font-weight: bold;")
        _h_th = QLabel("Thinking")
        _h_th.setStyleSheet("font-weight: bold;")
        _h_th.setToolTip(
            "Let the model reason before it writes a Distill. Only Distill runs as a request "
            "of its own; the other decisions are tool calls inside one reply. Costs latency."
        )
        _h_au = QLabel("Autonomy")
        _h_au.setStyleSheet("font-weight: bold;")
        _h_au.setToolTip(_AUT_HELP)
        _cur_grid.addWidget(_h_dec, 0, 0)
        _cur_grid.addWidget(_h_th, 0, 1)
        _cur_grid.addWidget(_h_au, 0, 2)
        _cur_matrix = dict(self.app_config.settings.get("curation_matrix", {}) or {})
        _cur_think = dict(self.app_config.settings.get("curation_thinking", {}) or {})
        self._cur_think_cbs = {}
        self._cur_aut_dds = {}
        self._cur_applying = False
        for _ri, (_k, _label, _desc) in enumerate(_KIND_ROWS, start=1):
            _kl = QLabel(_label)
            _kl.setToolTip(_desc)
            _cb_t = QCheckBox()
            _cb_t.setChecked(bool(_cur_think.get(_k, False)))

            def _mk_think(kind):
                def _h(v):
                    d = dict(self.app_config.settings.get("curation_thinking", {}) or {})
                    d[kind] = bool(v)
                    self.app_config.settings["curation_thinking"] = d
                    self.app_config.save()
                    if not self._cur_applying:
                        _detect_preset()

                return _h

            _cb_t.toggled.connect(_mk_think(_k))
            _dd = QComboBox()
            _dd.addItems(_AUT)
            _dd.setToolTip(_AUT_HELP)
            _dd.setCurrentText(_cur_matrix.get(_k, _DEF_AUT.get(_k, "autonomous")))

            def _mk_aut(kind):
                def _h(txt):
                    d = dict(self.app_config.settings.get("curation_matrix", {}) or {})
                    d[kind] = txt
                    self.app_config.settings["curation_matrix"] = d
                    self.app_config.save()
                    if not self._cur_applying:
                        _detect_preset()

                return _h

            _dd.currentTextChanged.connect(_mk_aut(_k))
            self._cur_think_cbs[_k] = _cb_t
            self._cur_aut_dds[_k] = _dd
            if _k == "supersede":
                self._supersede_row = _dd  # gates apply_supersede
            # only Distill runs as a request of its own; the other kinds are tool calls inside one reply
            _cb_t.setVisible(_k == "distill")
            _cur_grid.addWidget(_kl, _ri, 0)
            _cur_grid.addWidget(_cb_t, _ri, 1)
            _cur_grid.addWidget(_dd, _ri, 2)
        cur_v.addLayout(_cur_grid)

        # -- legend (foldable, small font) --
        _leg_btn = QPushButton("▶ What these mean")
        _leg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        _leg_btn.setStyleSheet(
            f"text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 11px; padding-top: 6px;"
        )
        _leg_btn.setCheckable(True)
        _leg_btn.setChecked(False)
        _lk = "curation_legend_subsection"
        if self.app_config and self.app_config.settings.get("settings_collapsed", {}).get(_lk, False):
            from PySide6.QtCore import QTimer as _QTl

            _QTl.singleShot(0, lambda b=_leg_btn: b.setChecked(True))

        def _save_leg_fold(v, _k=_lk):
            if self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(_k) != v:
                    d[_k] = v
                    self.app_config.save()

        _leg_btn.toggled.connect(_save_leg_fold)
        cur_v.addWidget(_leg_btn)
        _legend = QLabel("<br>".join(f"<b>{_lb}</b> - {_ds}" for _k, _lb, _ds in _KIND_ROWS))
        _legend.setWordWrap(True)
        _legend.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 10px; margin-top: 2px;")
        _leg_box = QWidget()
        _leg_vv = QVBoxLayout(_leg_box)
        _leg_vv.setContentsMargins(10, 2, 0, 0)
        _leg_vv.addWidget(_legend)
        _leg_box.setVisible(False)
        cur_v.addWidget(_leg_box)
        _leg_btn.toggled.connect(
            lambda checked, w=_leg_box, b=_leg_btn: self._fold_guarded(w, checked, b, "What these mean")
        )

        sec.addWidget(cur_container)
        cur_btn.toggled.connect(
            lambda checked, w=cur_container, b=cur_btn: self._fold_guarded(w, checked, b, "Curation matrix")
        )

        # -- preset logic --
        def _user_presets():
            return dict(self.app_config.settings.get("curation_presets", {}) or {})

        def _reload_preset_dd(select=None):
            self._cur_preset_dd.blockSignals(True)
            self._cur_preset_dd.clear()
            self._cur_preset_dd.addItems(_BUILTIN + list(_user_presets().keys()) + ["Custom"])
            if select:
                self._cur_preset_dd.setCurrentText(select)
            self._cur_preset_dd.blockSignals(False)

        def _current_grid():
            return {
                k: (self._cur_aut_dds[k].currentText(), self._cur_think_cbs[k].isChecked()) for k, _, _ in _KIND_ROWS
            }

        def _apply_preset(spec):
            self._cur_applying = True
            for k, (aut, th) in spec.items():
                if k in self._cur_aut_dds:
                    self._cur_aut_dds[k].setCurrentText(aut)
                    self._cur_think_cbs[k].setChecked(bool(th))
            self._cur_applying = False
            self.app_config.settings["curation_matrix"] = {k: v[0] for k, v in spec.items()}
            self.app_config.settings["curation_thinking"] = {k: bool(v[1]) for k, v in spec.items()}
            self.app_config.save()

        def _detect_preset():
            # THE FEATURE: name the preset the grid currently matches, else Custom.
            cur = _current_grid()
            match = "Custom"
            for _pn, _spec in {**_PRESETS, **_user_presets()}.items():
                if len(cur) == len(_spec) and all(cur.get(_k) == (_v[0], bool(_v[1])) for _k, _v in _spec.items()):
                    match = _pn
                    break
            self.app_config.settings["curation_preset_selected"] = match
            self.app_config.save()
            self._cur_preset_dd.blockSignals(True)
            self._cur_preset_dd.setCurrentText(match)
            self._cur_preset_dd.blockSignals(False)

        def _on_preset_changed(name):
            if name == "Custom":
                return
            spec = _PRESETS.get(name) or _user_presets().get(name)
            if not spec:
                return
            _apply_preset(spec)
            self.app_config.settings["curation_preset_selected"] = name
            self.app_config.save()
            self._cur_preset_dd.blockSignals(True)
            self._cur_preset_dd.setCurrentText(name)
            self._cur_preset_dd.blockSignals(False)

        def _on_save():
            nm, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
            nm = (nm or "").strip()
            if not ok or not nm or nm in _BUILTIN:
                return
            d = _user_presets()
            d[nm] = _current_grid()
            self.app_config.settings["curation_presets"] = d
            self.app_config.settings["curation_preset_selected"] = nm
            self.app_config.save()
            _reload_preset_dd(select=nm)

        def _on_remove():
            nm = self._cur_preset_dd.currentText()
            if nm in _BUILTIN or nm == "Custom":
                return
            d = _user_presets()
            d.pop(nm, None)
            self.app_config.settings["curation_presets"] = d
            self.app_config.save()
            _reload_preset_dd(select="Custom")

        self._cur_preset_dd.currentTextChanged.connect(_on_preset_changed)
        _btn_save.clicked.connect(_on_save)
        _btn_remove.clicked.connect(_on_remove)
        _reload_preset_dd(select=self.app_config.settings.get("curation_preset_selected", "Balanced"))
