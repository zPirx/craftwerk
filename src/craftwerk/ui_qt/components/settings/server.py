"""The LLM Server section: the model presets, their folder watcher, the launch parameters and the saved parameter
sets."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from qtflex import FlowGrid

from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared.swallowed import swallowed
from craftwerk.ui_qt.components.settings.flow import _FlowCells


class ServerMixin:
    """The server part of SettingsPanel."""

    def build_llm_server_section(self):
        sec = self.create_section("LLM Server")
        self._build_preset_row(sec)
        self._build_launch_params(sec)
        self._build_preview_and_bench(sec)

    def _build_preset_row(self, sec):
        """The auto-save hint, the Active Model row with its preset actions, and start and stop."""
        _hint = QLabel(
            "All settings auto-save the moment you change them - no save button needed. "
            "\n\nThe server log follows ~/.config/craftwerk/logs/llama-server.log, "
            "so a server left running survives app restarts WITH its log view."
        )
        _hint.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 10px;")
        _hint.setWordWrap(True)
        sec.addWidget(_hint)
        row = QHBoxLayout()
        row.addWidget(QLabel("Active Model:"))
        self.model_combo = QComboBox()
        import yaml

        models_dir = Path.home() / ".config" / "craftwerk" / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        model_names = []
        for f in models_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(f.read_text())
                if data and "model_name" in data:
                    model_names.append(data["model_name"])
            except Exception as e:
                swallowed(f"preset {f.name}", e)
        self.model_combo.addItems(model_names)
        saved_model = self.app_config.settings.get("llm_model", "")
        if saved_model in model_names:
            self.model_combo.setCurrentText(saved_model)
        self.model_combo.currentTextChanged.connect(self.on_model_changed)
        # a preset change reloads the parameter controls, so an edit never saves the previous preset's values
        self.model_combo.currentTextChanged.connect(
            lambda t: self._load_params_1041(t.removesuffix(" *")) if getattr(self, "_p1041", None) else None
        )
        row.addWidget(self.model_combo)
        from craftwerk.ui_qt.components.vision_toggle import VisionToggle

        self.vision_toggle = VisionToggle(self)  # mirrors Launch parameters > vision, bound once that is built
        row.addWidget(self.vision_toggle)
        _acts_w = QWidget()  # the preset actions flow onto a second line when the panel narrows
        _acts = FlowGrid(_acts_w, hspacing=6, vspacing=2, uniform=False)
        _acts.setContentsMargins(0, 0, 0, 0)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self._ensure_models_watcher)

        btn_open = QPushButton("open in editor")
        btn_open.setStyleSheet(
            f"background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.WARN_HOVER};"
        )
        btn_open.setStyleSheet(
            f"background: transparent; color: {theme.LINK_ALT}; font-weight: bold; border: none; font-size: 11px;"
        )
        btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open.clicked.connect(self._open_model_yaml)

        btn_save1041 = QPushButton("save")
        btn_save1041.setStyleSheet(
            f"background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.GOOD_HOVER};"
        )
        btn_save1041.clicked.connect(self._save_preset_1041)
        _acts.addWidget(btn_save1041)
        btn_load1041 = QPushButton("load")
        btn_load1041.setStyleSheet(
            f"background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.LINK_ALT};"
        )
        btn_load1041.setToolTip("restore preset defaults (discard edits)")
        btn_load1041.clicked.connect(self._restore_preset_1041)
        _acts.addWidget(btn_load1041)
        btn_del1041 = QPushButton("delete")
        btn_del1041.setStyleSheet(
            f"background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.BAD};"
        )
        btn_del1041.clicked.connect(self._delete_preset_1041)
        _acts.addWidget(btn_del1041)
        btn_save_as = QPushButton("save as")
        btn_save_as.setStyleSheet(
            f"background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.GOOD_HOVER};"
        )
        btn_save_as.setStyleSheet(
            f"background: transparent; color: {theme.LINK_ALT}; font-weight: bold; border: none; font-size: 11px;"
        )
        btn_save_as.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_as.clicked.connect(self._save_as_model_yaml)

        _acts.addWidget(btn_open)
        _acts.addWidget(btn_save_as)
        row.addWidget(_acts_w, 1)
        row.addStretch()
        sec.addLayout(row)

        btn_row = QHBoxLayout()
        # Text-only buttons that keep the play/stop symbols. The universal
        # hover rule (from hotfix3) handles visual feedback.
        # Per-state styling: idle / hover / pressed / disabled all visible.
        start_qss = f"QPushButton {{ background: transparent; border: none;                 font-weight: bold; padding: 4px 8px;                 font-size: 12px; color: {theme.GOOD}; }} QPushButton:hover   {{ color: {theme.GOOD_HOVER}; }} QPushButton:pressed {{ color: {theme.GOOD_HOVER}; }} QPushButton:disabled {{ color: {theme.GOOD_DIM}; }}"
        stop_qss = f"QPushButton {{ background: transparent; border: none;                 font-weight: bold; padding: 4px 8px;                 font-size: 12px; color: {theme.BAD}; }} QPushButton:hover   {{ color: {theme.BAD_HOVER}; }} QPushButton:pressed {{ color: {theme.BAD_HOVER}; }} QPushButton:disabled {{ color: {theme.BAD_DIM}; }}"
        btn_start = QPushButton("▶ start server")
        btn_start.setStyleSheet(start_qss)
        btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_stop = QPushButton("⏹ stop server")
        btn_stop.setStyleSheet(stop_qss)
        btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        from craftwerk.ui_qt.shared import llm_manager

        btn_start.clicked.connect(lambda: llm_manager.start_server(self.model_combo.currentText()))
        btn_stop.clicked.connect(llm_manager.stop_server)
        btn_row.addWidget(btn_start)
        btn_row.addWidget(btn_stop)
        btn_row.addStretch()
        sec.addLayout(btn_row)

    def _build_launch_params(self, sec):
        """The Launch parameters fold: a control per declared parameter, grouped, saved as edited."""
        # label removed (fold header owns the title)

        from PySide6.QtWidgets import QDoubleSpinBox, QSlider
        from PySide6.QtCore import Qt as _Qt
        from craftwerk.ui_qt.shared import model_overrides as _mo

        self._p1041 = {}
        params_box = QWidget()  # frameless, house fold

        params_v = QVBoxLayout(params_box)
        params_v.setContentsMargins(15, 0, 5, 5)
        _groups = {}
        # fold handled by _mini_fold_1044 at addWidget site

        for _grp, _key, _wt, _cfg in _mo.PARAM_SPECS:
            if _grp not in _groups:
                _gb = QGroupBox(_grp)
                _gl = _FlowCells(_gb, max_columns=3, hspacing=16, vspacing=6)
                _gb.setStyleSheet(  # frameless
                    f"QGroupBox{{border:none; margin-top:14px; color:{theme.FG_MUTE}; font-size:12px;}} "
                    "QGroupBox::title{subcontrol-origin: margin; left:0;}"
                )
                _groups[_grp] = (_gl, [0])
                params_v.addWidget(_gb)
            _gl, _cnt = _groups[_grp]
            _r, _c = divmod(_cnt[0], 3)
            _cnt[0] += 1
            _cell = QHBoxLayout()
            _klbl = QLabel(_key)
            _klbl.setToolTip(_mo.PARAM_TIPS.get(_key, ""))
            _cell.addWidget(_klbl)
            if _wt == "flag":
                _w = QCheckBox()
                _w.stateChanged.connect(lambda *_: self._on_param_edit_1041())
            elif _wt == "spin":
                _w = QSpinBox()
                _w.setRange(_cfg[0], _cfg[1])
                _w.setSingleStep(_cfg[2])
                _w.valueChanged.connect(lambda *_: self._on_param_edit_1041())
            elif _wt == "dspin":
                _w = QDoubleSpinBox()
                _w.setRange(_cfg[0], _cfg[1])
                _w.setSingleStep(_cfg[2])
                _w.setDecimals(2)
                _w.valueChanged.connect(lambda *_: self._on_param_edit_1041())
            elif _wt == "combo":
                _w = QComboBox()
                _w.addItems(_cfg)
                _w.currentTextChanged.connect(lambda *_: self._on_param_edit_1041())
            else:  # slider
                _w = QSlider(_Qt.Orientation.Horizontal)
                _w.setRange(_cfg[0], _cfg[1])
                _w.setSingleStep(_cfg[2])
                _w.setMinimumWidth(120)
                _lbl = QLabel("0")
                _cell.addWidget(_lbl)
                _w.valueChanged.connect(lambda v, l=_lbl: l.setText(str(v)))
                _w.valueChanged.connect(lambda *_: self._on_param_edit_1041())
            _cell.addWidget(_w)
            if _key == "n_ctx":  # the measured max of these settings on this machine, from the benchmark store
                self.ctx_fit_lbl = QLabel()
                _cell.addWidget(self.ctx_fit_lbl)
            _cell.addStretch(1)
            _gl.addLayout(_cell, _r, _c)
            self._p1041[_key] = (_wt, _w)
        self.vision_toggle.sync()
        # compaction limit: a percent of n_ctx; the label shows the point the engine will use (compaction_trigger)
        from agentkern.compaction import compaction_trigger

        _mgl, _mcnt = _groups["Model and Runtime"]
        _ccell = QHBoxLayout()
        _ccell.addWidget(QLabel("compact at"))
        self.compaction_limit_pct = QSlider(_Qt.Orientation.Horizontal)
        self.compaction_limit_pct.setRange(50, 95)
        self.compaction_limit_pct.setSingleStep(5)
        self.compaction_limit_pct.setMinimumWidth(120)
        self.compaction_limit_pct.setToolTip(
            "Compact the chat once the context reaches this share of n_ctx.<br>"
            "Unset, the engine compacts at the window less its reserve, at most 85%."
        )
        self.compaction_limit_lbl = QLabel()

        def _show_compaction_limit():
            pct = int(self.app_config.settings.get("compaction_limit_pct") or 0)
            _nw = self._p1041.get("n_ctx")
            n = int(_nw[1].value()) if _nw else 8192
            tok = compaction_trigger(n, pct)
            self.compaction_limit_lbl.setText(
                f"{(str(pct) + '%') if pct else 'default'} \u00b7 {tok / 1000:.1f}k of {n / 1000:.1f}k"
            )

        def _compaction_pct_moved(v):
            self.app_config.settings["compaction_limit_pct"] = int(v)
            self.app_config.save()
            _show_compaction_limit()

        self.compaction_limit_pct.setValue(int(self.app_config.settings.get("compaction_limit_pct") or 85))
        self.compaction_limit_pct.valueChanged.connect(_compaction_pct_moved)
        if "n_ctx" in self._p1041:
            self._p1041["n_ctx"][1].valueChanged.connect(lambda *_: _show_compaction_limit())
        _ccell.addWidget(self.compaction_limit_pct)
        _ccell.addWidget(self.compaction_limit_lbl)
        _ccell.addStretch(1)
        _r, _c = divmod(_mcnt[0], 3)
        _mcnt[0] += 1
        _mgl.addLayout(_ccell, _r, _c)
        _show_compaction_limit()
        # template dropdown + strip-thinking into the Reasoning group
        _rgl, _rcnt = _groups["Reasoning"]
        _tdir = Path.home() / ".config/craftwerk/models/templates"
        _tdir.mkdir(parents=True, exist_ok=True)
        _tcell = QHBoxLayout()
        _tcell.addWidget(QLabel("template"))
        self.tpl_combo_1043 = QComboBox()
        self.tpl_combo_1043.addItem("(model default)")
        for _f in sorted(_tdir.glob("*.jinja")):
            self.tpl_combo_1043.addItem(_f.name)

        def _tpl_changed(txt):
            if getattr(self, "_p1041_loading", False):
                return
            vals = self._param_values_1041()
            if txt != "(model default)":
                vals["chat_template_file"] = str(_tdir / txt)
            edited = _mo.save_override(self._combo_base_name_1041(), vals)
            self._mark_edited_1041(edited)
            self.on_model_changed(self._combo_base_name_1041())

        self.tpl_combo_1043.currentTextChanged.connect(_tpl_changed)
        _tcell.addWidget(self.tpl_combo_1043)
        _tcell.addStretch(1)
        _r, _c = divmod(_rcnt[0], 3)
        _rcnt[0] += 1
        _rgl.addLayout(_tcell, _r, _c)
        # reasoning-preserve flag checkbox (bare template flag via flags_off)
        _pcell = QHBoxLayout()
        _pcell.addWidget(QLabel("reasoning preserve"))
        cb_rp = QCheckBox()
        cb_rp.setToolTip(
            "llama-server --reasoning-preserve.<br>OFF is required for strip-thinking to fully work (server restart needed)."
        )

        def _rp_state():
            return "--reasoning-preserve" not in (
                _mo.load_override(self._combo_base_name_1041()).get("flags_off") or []
            )

        cb_rp.setChecked(_rp_state())

        def _rp_toggled(v):
            if getattr(self, "_p1041_loading", False):
                return
            name = self._combo_base_name_1041()
            o = _mo.load_override(name)
            fo = set(o.get("flags_off") or [])
            (fo.discard if v else fo.add)("--reasoning-preserve")
            vals = self._param_values_1041()
            vals["flags_off"] = fo
            self._mark_edited_1041(_mo.save_override(name, vals) or bool(fo))
            self.on_model_changed(name)

        cb_rp.toggled.connect(_rp_toggled)
        _pcell.addWidget(cb_rp)
        _pcell.addStretch(1)
        _r, _c = divmod(_rcnt[0], 3)
        _rcnt[0] += 1
        _rgl.addLayout(_pcell, _r, _c)
        _scell = QHBoxLayout()
        _scell.addWidget(QLabel("strip thinking from prompt"))
        cb_strip = QCheckBox()
        cb_strip.setToolTip(
            "Prior-turn thinking is never sent back to the server.<br>Flipping mid-session reprocesses the prefix ONCE."
        )
        from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT

        cb_strip.setChecked(bool(self.app_config.settings.get("strip_thinking_from_history", STRIP_THINKING_DEFAULT)))

        def _strip_toggled_1045(v):
            self.app_config.settings.update({"strip_thinking_from_history": v})
            self.app_config.save()
            _ac = getattr(self.window(), "agent_controller", None)
            if _ac is not None:
                _ac.refresh_thinking_label()
            try:  # live push - containers re-render without restart/send
                _pg = self.window().chat_panel.web_view.page()  # settings reaches top-level via QWidget.window()
                _pg.runJavaScript(f"if (window.setStripThinking) window.setStripThinking({str(bool(v)).lower()});")
            except Exception:
                pass
            if v and cb_rp.isChecked():
                from PySide6.QtWidgets import QMessageBox as _MB

                _MB.information(
                    self,
                    "strip thinking",
                    "Full effect needs reasoning-preserve OFF + a server restart.\n"
                    "Flipping mid-session reprocesses the prefix once.",
                )

        cb_strip.toggled.connect(_strip_toggled_1045)
        _scell.addWidget(cb_strip)
        _scell.addStretch(1)
        _r, _c = divmod(_rcnt[0], 3)
        _rcnt[0] += 1
        _rgl.addLayout(_scell, _r, _c)
        sec.addWidget(self._mini_fold_1044("Launch parameters", "launch_params", params_box))
        sec.addWidget(params_box)

    def _build_preview_and_bench(self, sec):
        """The command preview with its drag handle, and the measurements of this machine."""
        prev_box = QWidget()  # frameless, house fold
        prev_v = QVBoxLayout(prev_box)
        prev_v.setContentsMargins(15, 0, 5, 5)
        self.cmd_preview = QPlainTextEdit()

        self.cmd_preview.setReadOnly(True)
        self.cmd_preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.cmd_preview.setMinimumHeight(120)
        self.cmd_preview.setStyleSheet(
            f"font-family: 'DejaVu Sans Mono', monospace; background-color: {theme.BG}; color: {theme.HIGHLIGHT}; border: 1px solid {theme.HAIRLINE};"
        )
        prev_v.addWidget(self.cmd_preview)
        sec.addWidget(self._mini_fold_1044("Command preview", "cmd_preview", prev_box))
        sec.addWidget(prev_box)
        from craftwerk.ui_qt.components.bench_section import BenchSection

        self.bench_section = BenchSection(self)
        sec.addWidget(self._mini_fold_1044("Measured on this machine", "bench", self.bench_section))
        sec.addWidget(self.bench_section)
        # drag handle to resize the preview vertically
        from PySide6.QtWidgets import QFrame

        _grip = QFrame(self.cmd_preview)  # lives ON the bottom border
        _grip.setFixedSize(64, 5)
        _grip.setCursor(Qt.CursorShape.SizeVerCursor)
        _grip.setStyleSheet(
            f"QFrame {{ background: {theme.HAIRLINE}; border-radius: 2px; }}QFrame:hover {{ background: {theme.LINK_ALT}; }}"
        )
        _state = {"y": None, "h": None}

        def _gp(e):
            _state["y"] = e.globalPosition().y()
            _state["h"] = self.cmd_preview.height()

        def _gm(e):
            if _state["y"] is not None:
                _nh = int(_state["h"] + e.globalPosition().y() - _state["y"])
                self.cmd_preview.setFixedHeight(max(60, min(800, _nh)))
                self.app_config.settings["cmd_preview_height"] = self.cmd_preview.height()
                self.app_config.save()

        def _gr(e):
            _state["y"] = None

        _grip.mousePressEvent = _gp
        _grip.mouseMoveEvent = _gm
        _grip.mouseReleaseEvent = _gr

        def _place_grip(_e=None, _orig=self.cmd_preview.resizeEvent):
            if _e is not None:
                _orig(_e)
            _grip.move((self.cmd_preview.width() - 64) // 2, self.cmd_preview.height() - 5)
            _grip.raise_()

        self.cmd_preview.resizeEvent = _place_grip
        _place_grip()
        self._load_params_1041(self._combo_base_name_1041())
        self.on_model_changed(self.model_combo.currentText())

    def _get_active_yaml_path(self):
        from pathlib import Path

        models_dir = Path.home() / ".config" / "craftwerk" / "models"
        model_name = self.model_combo.currentText()
        if not model_name:
            return None
        for f in models_dir.glob("*.yaml"):
            try:
                import yaml

                data = yaml.safe_load(f.read_text())
                if data and data.get("model_name") == model_name:
                    return f
            except Exception as e:
                swallowed(f"preset {f.name}", e)
        return None

    def _open_model_yaml(self):
        p = self._get_active_yaml_path()
        if p and hasattr(self.window(), "workspace"):
            self.window().workspace.load_script(p)
            self.window().central_tabs.setCurrentWidget(self.window().workspace)

    def _save_as_model_yaml(self):
        p = self._get_active_yaml_path()
        if not p:
            return
        new_name, ok = QInputDialog.getText(self, "Save As", "New Model Name:")
        if ok and new_name:
            import yaml

            data = yaml.safe_load(p.read_text())
            data["model_name"] = new_name
            new_file = p.with_name(new_name.replace(" ", "_").lower() + ".yaml")
            new_file.write_text(yaml.dump(data), encoding="utf-8")
            self.model_combo.addItem(new_name)
            self.model_combo.setCurrentText(new_name)
            self.app_config.settings["llm_model"] = new_name
            self.app_config.save()

    def _ensure_models_watcher(self):
        try:
            from PySide6.QtCore import QFileSystemWatcher
        except Exception:
            return
        if getattr(self, "_models_watcher", None) is not None:
            return
        d = Path.home() / ".config" / "craftwerk" / "models"
        d.mkdir(parents=True, exist_ok=True)
        self._models_watcher = QFileSystemWatcher(self)
        self._models_watcher.addPath(str(d))
        self._models_watcher.directoryChanged.connect(self._on_models_dir_changed)

    def _on_models_dir_changed(self, _path=None):
        try:
            import yaml

            combo = getattr(self, "model_combo", None)
            if combo is None:
                return  # s16: guard deleted-widget slot
            d = Path.home() / ".config" / "craftwerk" / "models"
            names = []
            for f in d.glob("*.yaml"):
                try:
                    data = yaml.safe_load(f.read_text())
                    if data and "model_name" in data:
                        names.append(data["model_name"])
                except Exception:
                    pass
            cur = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(names)
            if cur in names:
                combo.setCurrentText(cur)
            combo.blockSignals(False)
        except RuntimeError:
            self._models_watcher = None
        except Exception:
            pass

    def on_model_changed(self, model_name):
        import re as _re

        model_name = str(model_name).removesuffix(" *")  # the edited marker goes

        if self.app_config.settings.get("llm_model") != model_name:  # a refresh of the same model writes nothing
            self.app_config.settings["llm_model"] = model_name
            self.app_config.save()
        import yaml

        models_dir = Path.home() / ".config" / "craftwerk" / "models"
        cmd_text = "Model YAML not found."
        for f in models_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(f.read_text())
                if data and data.get("model_name") == model_name:
                    cmd = data.get("server_command_template", "No template found.")
                    for k, v in data.items():
                        if isinstance(v, (str, int, float)):
                            cmd = cmd.replace(f"{{{k}}}", str(v))
                    for k, v in data.get("server_parameters", {}).items():
                        if isinstance(v, dict) and "default" in v:
                            cmd = cmd.replace(f"{{{k}}}", str(v["default"]))
                    _toks = _re.split(r"\s+(?=-{1,2}[a-zA-Z])", cmd)
                    _head, _flags = _toks[0], [t.strip() for t in _toks[1:]]
                    _long = [t for t in _flags if len(t) > 40]
                    _short = [t for t in _flags if len(t) <= 40]
                    _w = max((len(t) for t in _short), default=0) + 2
                    _rows = [
                        _short[i].ljust(_w) + (_short[i + 1] if i + 1 < len(_short) else "")
                        for i in range(0, len(_short), 2)
                    ]
                    cmd_text = "\n".join([_head] + _long + _rows)
                    break
            except Exception as e:
                swallowed("command preview", e)
        from craftwerk.ui_qt.shared import model_overrides

        cmd_text = model_overrides.render_command(model_name)  # merged view
        _toks = _re.split(r"\s+(?=-{1,2}[a-zA-Z])", cmd_text)
        _head = _toks[0] if _toks else cmd_text
        _long = [t for t in _toks[1:] if len(t) > 44]
        _short = [t for t in _toks[1:] if len(t) <= 44]
        _rows = [
            "%-44s %s" % (_short[j], _short[j + 1] if j + 1 < len(_short) else "") for j in range(0, len(_short), 2)
        ]
        cmd_text = "\n".join([_head] + _long + _rows)
        self.cmd_preview.setPlainText(cmd_text)
        _n = cmd_text.count("\n") + 1  # auto-height
        _mh = self.app_config.settings.get("cmd_preview_height")
        self.cmd_preview.setFixedHeight(
            int(_mh) if _mh else min(620, _n * self.cmd_preview.fontMetrics().lineSpacing() + 24)
        )
        if getattr(self, "bench_section", None) is not None:
            self.bench_section.refresh()

    def _param_values_1041(self):
        out = {}
        for k, (wt, w) in getattr(self, "_p1041", {}).items():
            if wt == "flag":
                out[k] = "on" if w.isChecked() else "off"
            elif wt == "combo":
                out[k] = w.currentText()
            elif wt == "dspin":
                out[k] = round(w.value(), 4)
            else:
                out[k] = w.value()
        return out

    def _load_params_1041(self, model_name):
        from craftwerk.ui_qt.shared import model_overrides as _mo

        vals = _mo.merged_params(model_name)
        self._p1041_loading = True
        try:
            for k, (wt, w) in getattr(self, "_p1041", {}).items():
                v = vals.get(k)
                w.setEnabled(v is not None)  # a key the preset does not declare would change nothing
                w.setToolTip("" if v is not None else "this preset does not declare " + k)
                if v is None:
                    continue
                try:
                    if wt == "flag":
                        w.setChecked(str(v).lower() in ("on", "1", "true"))
                    elif wt == "combo":
                        w.setCurrentText(str(v))
                    elif wt == "dspin":
                        w.setValue(float(v))
                    else:
                        w.setValue(int(float(v)))
                except Exception:
                    pass
        finally:
            self._p1041_loading = False
        self._mark_edited_1041(_mo.has_override(model_name))
        if getattr(self, "bench_section", None) is not None:  # the preview compares the values just loaded
            self.bench_section.refresh()

    def _on_param_edit_1041(self):
        if getattr(self, "_p1041_loading", False):
            return
        from craftwerk.ui_qt.shared import model_overrides as _mo

        name = self._combo_base_name_1041()
        edited = _mo.save_override(name, self._param_values_1041())
        self._mark_edited_1041(edited)  # matrix mechanic: back-at-base -> marker gone
        self.on_model_changed(self._combo_base_name_1041())

    def _combo_base_name_1041(self):
        return self.model_combo.currentText().removesuffix(" *")

    def _mark_edited_1041(self, edited):
        i = self.model_combo.currentIndex()
        base = self._combo_base_name_1041()
        want = base + " *" if edited else base
        if self.model_combo.itemText(i) != want:
            self.model_combo.blockSignals(True)
            self.model_combo.setItemText(i, want)
            self.model_combo.blockSignals(False)

    def _save_preset_1041(self):
        from craftwerk.ui_qt.shared import model_overrides as _mo

        self._mark_edited_1041(_mo.save_override(self._combo_base_name_1041(), self._param_values_1041()))

    def _restore_preset_1041(self):
        from craftwerk.ui_qt.shared import model_overrides as _mo

        name = self._combo_base_name_1041()
        _mo.clear_override(name)
        self._load_params_1041(name)  # marker auto-clears (has_override False)
        self.on_model_changed(self._combo_base_name_1041())

    def _delete_preset_1041(self):
        from PySide6.QtWidgets import QMessageBox
        from craftwerk.ui_qt.shared import model_overrides as _mo

        name = self._combo_base_name_1041()
        if (
            QMessageBox.question(self, "Delete preset", f"Delete preset '{name}'? This removes the YAML file.")
            != QMessageBox.StandardButton.Yes
        ):
            return
        _mo.delete_preset(name)
        self.model_combo.removeItem(self.model_combo.currentIndex())
