"""The User Interface section: fonts, the highlight colour, the panel toggles and the Monaco editor bundle."""

import base64
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QFontComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from qtflex import FlowGrid

from craftwerk.monaco_assets import install_monaco
from craftwerk.ui_qt.shared import global_logs, theme
from ..monaco import WheelDelayFilter


class UserInterfaceMixin:
    """The ui part of SettingsPanel."""

    def build_user_interface_section(self):
        sec = self.create_section("User Interface")
        self._build_ui_options(sec)
        self._build_monaco_row(sec)
        self._build_fonts(sec)

    def _build_ui_options(self, sec):
        """The panel toggles, the delays, the live-diff speed and cap, and the dialog reset."""
        self.wheel_filter = WheelDelayFilter(self.app_config)

        _ui_holder = QWidget()  # the checkboxes wrap to fewer columns as the panel narrows
        grid = FlowGrid(_ui_holder, max_columns=3, hspacing=10, vspacing=10)
        grid.setContentsMargins(0, 0, 0, 0)

        self.cb_auto = QCheckBox("Auto expand folders")
        self.cb_auto.setChecked(self.app_config.settings.get("auto_expand_presets", True))
        self.cb_auto.toggled.connect(
            lambda v: [self.app_config.settings.update({"auto_expand_presets": v}), self.app_config.save()]
        )

        self.cb_export_ext = QCheckBox("Open exports externally")
        self.cb_export_ext.setChecked(self.app_config.settings.get("export_open_external", False))
        self.cb_export_ext.toggled.connect(
            lambda v: [self.app_config.settings.update({"export_open_external": v}), self.app_config.save()]
        )

        self.cb_monaco = QCheckBox("Use Monaco Editor")
        self.cb_monaco.setChecked(self.app_config.settings.get("use_monaco_editor", False))
        self.cb_live_diff = QCheckBox("Diff animation")
        self.cb_live_diff.setChecked(self.app_config.settings.get("live_diff_view", True))
        self.cb_live_diff.toggled.connect(
            lambda v: [self.app_config.settings.update({"live_diff_view": bool(v)}), self.app_config.save()]
        )
        self.cb_live_hl = QCheckBox("Highlight live-diff edits")
        self.cb_live_hl.setChecked(self.app_config.settings.get("live_diff_highlight", True))
        self.cb_live_hl.toggled.connect(
            lambda v: [self.app_config.settings.update({"live_diff_highlight": bool(v)}), self.app_config.save()]
        )
        self._lbl_live_speed = QLabel(
            "Live-diff speed: %d ms/char" % int(self.app_config.settings.get("live_diff_speed", 22))
        )
        self.sld_live_speed = QSlider()
        self.sld_live_speed.setOrientation(Qt.Horizontal)
        self.sld_live_speed.setMinimum(0)
        self.sld_live_speed.setMaximum(120)
        self.sld_live_speed.setValue(int(self.app_config.settings.get("live_diff_speed", 22)))
        self.sld_live_speed.setToolTip("0 = instant replace; higher = slower typing")
        self.sld_live_speed.valueChanged.connect(
            lambda v: [
                self.app_config.settings.update({"live_diff_speed": int(v)}),
                self.app_config.save(),
                self._lbl_live_speed.setText("Live-diff speed: %d ms/char" % int(v)),
            ]
        )
        from PySide6.QtWidgets import QPushButton as _QPBld

        self.btn_test_live_diff = _QPBld("Test live-diff (5 edits)")
        self.btn_test_live_diff.setToolTip(
            "Fires 5 staged animate_edit calls on the open editor buffer, "
            "agent-free. Open a file in the Monaco editor first."
        )
        self.btn_test_live_diff.clicked.connect(self._run_live_diff_selftest)
        from PySide6.QtWidgets import QSpinBox as _QSpnLd, QLabel as _QLblLd, QHBoxLayout as _QHBLd, QWidget as _QWLd

        self._lbl_live_cap = _QLblLd("Live-diff cap (regions):")
        self.spn_live_cap = _QSpnLd()
        self.spn_live_cap.setRange(5, 500)
        self.spn_live_cap.setValue(int(self.app_config.settings.get("live_diff_cap", 60)))
        self.spn_live_cap.setToolTip("Edits with more changed regions than this skip the typewriter (plain reload).")
        self.spn_live_cap.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"live_diff_cap": int(v)}), self.app_config.save()]
        )
        self._row_live_cap = _QWLd()
        _hb_cap = _QHBLd(self._row_live_cap)
        _hb_cap.setContentsMargins(0, 0, 0, 0)
        _hb_cap.addWidget(self._lbl_live_cap)
        _hb_cap.addWidget(self.spn_live_cap)
        _hb_cap.addStretch()
        self.cb_monaco.toggled.connect(self._toggle_monaco)

        self.cb_explorer_icons = QCheckBox("Show Explorer icons")
        self.cb_explorer_icons.setChecked(self.app_config.settings.get("show_explorer_icons", True))
        self.cb_explorer_icons.toggled.connect(self._on_explorer_icons_toggled)

        self.cb_dim_term = QCheckBox("Dim terminal font")
        self.cb_term_echo = QCheckBox("Show input in terminal output")
        self.cb_term_echo.setChecked(self.app_config.settings.get("echo_terminal_commands", False))
        self.cb_term_echo.toggled.connect(
            lambda v: (self.app_config.settings.__setitem__("echo_terminal_commands", v), self.app_config.save())
        )
        self.cb_dim_term.setChecked(self.app_config.settings.get("dim_terminal_font", False))
        self.cb_dim_term.toggled.connect(self._on_dim_terminal_toggled)

        self.cb_context_icons = QCheckBox("Show Context icons")
        self.cb_context_icons.setChecked(self.app_config.settings.get("show_context_icons", True))
        self.cb_context_icons.toggled.connect(self._on_context_icons_toggled)

        self.cb_minimap = QCheckBox("Show Minimap")
        self.cb_minimap.setChecked(self.app_config.settings.get("editor_minimap", True))
        self.cb_minimap.toggled.connect(self._on_minimap_toggled)

        grid.addWidget(self.cb_auto)
        grid.addWidget(self.cb_monaco)
        grid.addWidget(self.cb_live_diff)
        grid.addWidget(self.cb_explorer_icons)
        grid.addWidget(self.cb_dim_term)
        grid.addWidget(self.cb_live_hl)
        grid.addWidget(self.cb_context_icons)
        grid.addWidget(self.cb_minimap)
        grid.addWidget(self.cb_export_ext)
        grid.addWidget(self.cb_term_echo)
        self.cb_pp_gauge = QCheckBox("Show PP gauge")
        self.cb_pp_gauge.setChecked(self.app_config.settings.get("pp_show_gauge", True))
        self.cb_pp_gauge.toggled.connect(
            lambda v: [
                self.app_config.settings.update({"pp_show_gauge": bool(v)}),
                self.app_config.save(),
                (
                    self.window.chat_panel.set_pp_show_gauge(bool(v))
                    if getattr(getattr(self, "window", None), "chat_panel", None)
                    else None
                ),
            ]
        )
        grid.addWidget(self.cb_pp_gauge)
        _speed_row = QHBoxLayout()  # the live-diff speed: its label, then the slider
        _speed_row.addWidget(self._lbl_live_speed)
        _speed_row.addWidget(self.sld_live_speed, 1)
        # restore all suppressed confirmation dialogs.
        from craftwerk.ui_qt.shared.confirm import reset_suppressed as _reset_dlg
        from PySide6.QtWidgets import QPushButton as _QPB, QMessageBox as _QMB

        self.btn_reset_dlg = _QPB("Reset dialog warnings")
        self.btn_reset_dlg.clicked.connect(
            lambda: [
                _reset_dlg(self.app_config),
                _QMB.information(self, "Dialogs", "All confirmation dialogs restored."),
            ]
        )

        # restore-selection-after-export toggle
        self.cb_revert_sel = QCheckBox("Restore file selection after export")
        self.cb_revert_sel.setToolTip(
            "After exporting, re-check the files that were selected before the "
            "export. Turn off to let the selection clear on export."
        )
        self.cb_revert_sel.setChecked(self.app_config.settings.get("revert_selection_after_export", True))
        self.cb_revert_sel.toggled.connect(
            lambda v: [self.app_config.settings.update({"revert_selection_after_export": v}), self.app_config.save()]
        )

        lbl_search = QLabel("Search Delay (ms):")
        spin_search = QSpinBox()
        spin_search.setRange(0, 2000)
        spin_search.setSingleStep(50)
        spin_search.setValue(self.app_config.settings.get("search_delay_ms", 300))
        spin_search.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"search_delay_ms": v}), self.app_config.save()]
        )

        lbl_scroll = QLabel("Scroll Hover Delay (ms):")
        spin_scroll = QSpinBox()
        spin_scroll.setRange(0, 1000)
        spin_scroll.setSingleStep(50)
        spin_scroll.setValue(self.app_config.settings.get("scroll_delay_ms", 150))
        spin_scroll.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"scroll_delay_ms": v}), self.app_config.save()]
        )

        _d_holder = QWidget()  # the three delays wrap like the checkboxes above
        dgrid = FlowGrid(_d_holder, max_columns=3, hspacing=10, vspacing=6)
        dgrid.setContentsMargins(0, 0, 0, 0)
        d_lay1 = QHBoxLayout()
        d_lay1.addWidget(lbl_search)
        d_lay1.addWidget(spin_search)
        d_lay2 = QHBoxLayout()
        d_lay2.addWidget(lbl_scroll)
        d_lay2.addWidget(spin_scroll)
        dgrid.add_layout(d_lay1)
        dgrid.add_layout(d_lay2)

        lbl_tt = QLabel("Tooltip Delay (ms):")
        spin_tt = QSpinBox()
        spin_tt.setRange(0, 3000)
        spin_tt.setSingleStep(50)
        spin_tt.setValue(self.app_config.settings.get("tooltip_delay_ms", 700))
        spin_tt.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"tooltip_delay_ms": v}), self.app_config.save()]
        )
        d_lay3 = QHBoxLayout()
        d_lay3.addWidget(lbl_tt)
        d_lay3.addWidget(spin_tt)
        dgrid.add_layout(d_lay3)

        sec.addWidget(_ui_holder)
        sec.addWidget(_d_holder)
        sec.addLayout(_speed_row)

        self.btn_update_monaco = QPushButton("⬇ Download Offline Monaco")
        self.btn_update_monaco.setStyleSheet(
            f"background: transparent; border: none; color: {theme.GOOD}; font-weight: bold; font-size: 11px; padding: 4px 8px;"
        )
        self.btn_update_monaco.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update_monaco.clicked.connect(self.download_monaco)
        sec.addWidget(self._row_live_cap)
        sec.addWidget(self.btn_test_live_diff)
        sec.addWidget(self.btn_reset_dlg)

    def _build_monaco_row(self, sec):
        """The Monaco status, its help text and the download, reset and wipe buttons."""
        self.monaco_status = QLabel("")
        self.monaco_status.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        sec.addWidget(self.monaco_status)

        # [polish-r2] collapsible help + reset buttons under Download Monaco
        _help_toggle = QPushButton("▶ When do I need to re-download Monaco?")
        _help_toggle.setCheckable(True)
        _help_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        _help_toggle.setStyleSheet(
            f"QPushButton {{ text-align: left; color: {theme.FG_MUTE}; font-size: 10px; background: transparent; border: none; padding: 4px 0; }} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}"
        )
        _help_body = QLabel(
            "The offline Monaco bundle is cached on disk and won't pick up new "
            "defaults until refreshed. Re-download when:\n\n"
            "  - Craftwerk updates to a new Monaco version\n"
            "  - A new editor option is added to the bundled template "
            "(word-wrap, minimap polish, scroll behavior, font defaults)\n"
            "  - The editor renders incorrectly on first open of a session\n"
            "  - You see stale theming, missing language support, or layout glitches\n\n"
            "The diff viewer regenerates its HTML on every open and does NOT "
            "require a re-download. Only the main editor panel uses the cached file.\n\n"
            "If a re-download alone doesn't fix the issue, click 'Reset Monaco "
            "Cache' below to also clear the generated HTML files, or 'Wipe Offline "
            "Bundle' to remove the downloaded Monaco source and force a full re-fetch."
        )
        _help_body.setWordWrap(True)
        _help_body.setStyleSheet(
            f"color: {theme.FG_FAINT}; font-size: 10px; padding: 4px 12px 8px 12px; background: {theme.BG_HEADER}; border-left: 2px solid {theme.HAIRLINE};"
        )
        _help_body.setVisible(False)

        def _on_help_toggled(checked, btn=_help_toggle, body=_help_body):
            self._fold_guarded(body, checked, btn, "When do I need to re-download Monaco?")

        _help_toggle.toggled.connect(_on_help_toggled)
        # persist in the SAME settings_collapsed dict (one home)
        _hk = "monaco_redownload_help"
        if self.app_config and self.app_config.settings.get("settings_collapsed", {}).get(_hk, False):
            _help_toggle.setChecked(True)  # fires _on_help_toggled -> shows body

        def _save_help_state(v, _k=_hk):
            if self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(_k) != v:
                    d[_k] = v
                    self.app_config.save()

        _help_toggle.toggled.connect(_save_help_state)
        sec.addWidget(_help_toggle)
        sec.addWidget(_help_body)

        # Reset buttons row
        _reset_row = QHBoxLayout()
        _reset_row.setContentsMargins(0, 4, 0, 0)
        _reset_row.setSpacing(8)

        btn_reset_cache = QPushButton("Reset Monaco Cache")
        btn_reset_cache.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_cache.setToolTip(
            "Delete the generated monaco.html and diff.html files. "
            "Forces both to regenerate from the current templates on next open. "
            "Fast - the offline bundle itself is kept."
        )
        btn_reset_cache.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {theme.EDITOR_FG}; font-size: 11px; padding: 4px 8px; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}"
        )
        btn_reset_cache.clicked.connect(self._reset_monaco_cache)

        btn_wipe_bundle = QPushButton("Wipe Offline Bundle")
        btn_wipe_bundle.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_wipe_bundle.setToolTip(
            "Delete the entire offline Monaco directory. "
            "Requires a full re-download (~12MB) afterward. "
            "Use only when the cache reset doesn't fix the issue."
        )
        btn_wipe_bundle.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {theme.WARN_HOVER}; font-size: 11px; padding: 4px 8px; }} QPushButton:hover {{ color: {theme.WARN_HOVER}; }}"
        )
        btn_wipe_bundle.clicked.connect(self._wipe_monaco_bundle)

        _reset_row.addWidget(self.btn_update_monaco)
        _reset_row.addWidget(btn_reset_cache)
        _reset_row.addWidget(btn_wipe_bundle)
        _reset_row.addStretch()

        _row_widget = QWidget()
        _row_widget.setLayout(_reset_row)
        sec.addWidget(_row_widget)
        # [/polish-r2]

    def _build_fonts(self, sec):
        """The Fonts fold: the family, a size per surface, element sizes and the highlight colour."""
        font_btn = QPushButton("▼ Fonts")
        font_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        font_btn.setStyleSheet(
            f"text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 13px; padding-top: 10px;"
        )
        font_btn.setCheckable(True)
        font_btn.setChecked(True)
        # persist Fonts state in settings_collapsed. Restore is
        # DEFERRED (singleShot 0) so the app's own toggled handler - wired
        # later in this builder - is connected before the state applies.
        _fk = "fonts_subsection"
        if self.app_config and not self.app_config.settings.get("settings_collapsed", {}).get(_fk, True):
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, lambda b=font_btn: b.setChecked(False))

        def _save_fonts_state(v, _k=_fk):
            if self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(_k) != v:
                    d[_k] = v
                    self.app_config.save()

        font_btn.toggled.connect(_save_fonts_state)
        sec.addWidget(font_btn)

        font_container = QWidget()
        font_layout = QVBoxLayout(font_container)
        font_layout.setContentsMargins(10, 0, 0, 0)

        row = QHBoxLayout()
        row.addWidget(QLabel("Family:"))
        self.font_combo = QFontComboBox()
        self.font_combo.setMinimumWidth(150)
        self.font_combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.font_combo.setCurrentFont(QFont(self.app_config.settings.get("app_font_family", "DejaVu Sans")))
        self.font_combo.currentFontChanged.connect(self.save_fonts)
        row.addWidget(self.font_combo)
        row.addStretch()
        font_layout.addLayout(row)

        # grouped by SURFACE, not by leftover. Every row is an
        # absolute px; the relative shape IS the numbers. `linked` = the global
        # stepper moves this role. The old `pairs` list carried its own defaults
        # (chat 13, code 11, table 12, titles 10, editor 13, term 13, input 12)
        # - a 3rd home disagreeing with agentkern.config's _REGISTRY. Gone.
        _FONT_GROUPS = [
            (
                "Interface",
                [
                    ("Base (labels, inputs, menus)", "ui_font_size"),
                    ("Buttons", "button_font_size"),
                    ("Tabs", "tabs_font_size"),
                    ("Titles & headers", "titles_font_size"),
                    ("Trees & lists", "tree_font_size"),
                    ("Dropdowns", "dropdown_font_size"),
                    ("Checkboxes", "checkbox_font_size"),
                ],
            ),
            (
                "Code surfaces",
                [
                    ("Editor", "editor_font_size"),
                    ("Terminal", "term_font_size"),
                    ("Chat input", "input_font_size"),
                ],
            ),
            (
                "Chat render",
                [
                    ("Chat body", "chat_font_size"),
                    ("Code bubbles", "code_font_size"),
                    ("Md. tables", "table_font_size"),
                ],
            ),
        ]
        _unlinked = set(self.app_config.settings.get("font_unlinked") or [])
        grid2 = QGridLayout()
        grid2.setContentsMargins(0, 0, 0, 0)
        grid2.setHorizontalSpacing(8)
        grid2.setVerticalSpacing(2)
        self.spins = {}
        self._font_link_cbs = {}
        _r = 0
        for _gname, _grows in _FONT_GROUPS:
            _h = QLabel(_gname)
            _h.setStyleSheet(f"color: {theme.FG_MUTE}; font-weight: bold; padding-top: 8px;")
            grid2.addWidget(_h, _r, 0, 1, 3)
            _r += 1
            for _lbl, _key in _grows:
                grid2.addWidget(QLabel(_lbl), _r, 0)
                spin = QSpinBox()
                spin.setRange(theme.FONT_MIN, theme.FONT_MAX)
                spin.setValue(theme.px_for(_key, self.app_config.settings))
                spin.setFixedWidth(50)
                spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                spin.lineEdit().setReadOnly(True)
                spin.lineEdit().selectionChanged.connect(lambda w=spin: w.lineEdit().deselect())
                spin.valueChanged.connect(self.save_fonts)
                grid2.addWidget(spin, _r, 1)
                self.spins[_key] = spin
                cb = QCheckBox("linked")
                cb.setToolTip(
                    "Ticked: the +/- stepper moves this role with the others.\nUnticked: this role holds its own size."
                )
                cb.setChecked(_key not in _unlinked)
                cb.toggled.connect(lambda v, k=_key: self._set_font_linked(k, v))
                grid2.addWidget(cb, _r, 2)
                self._font_link_cbs[_key] = cb
                _r += 1
        grid2.setColumnStretch(3, 1)
        font_layout.addLayout(grid2)

        _steprow = QHBoxLayout()
        _steprow.setContentsMargins(0, 8, 0, 0)
        _steprow.addWidget(QLabel("All linked:"))
        for _d, _t in ((-1, "\u2212"), (1, "+")):
            _sb = QPushButton(_t)
            _sb.setFixedWidth(26)
            _sb.setCursor(Qt.CursorShape.PointingHandCursor)
            _sb.setToolTip("%s 1px on every LINKED role, in one step." % ("Add" if _d > 0 else "Remove"))
            _sb.clicked.connect(lambda _=False, d=_d: self._step_fonts(d))
            _steprow.addWidget(_sb)
        self._font_step_msg = QLabel("")
        self._font_step_msg.setStyleSheet(f"color: {theme.FG_MUTE};")
        _steprow.addWidget(self._font_step_msg)
        _steprow.addStretch()
        font_layout.addLayout(_steprow)

        # element sizes (theme.elem_px): a floor for buttons, tabs, headers and tree rows, 0 = the font decides;
        # the scrollbar width is absolute
        _eh = QLabel("Element sizes")
        _eh.setStyleSheet(f"color: {theme.FG_MUTE}; font-weight: bold; padding-top: 8px;")
        font_layout.addWidget(_eh)
        _egrid = QGridLayout()
        _egrid.setContentsMargins(0, 0, 0, 0)
        _egrid.setHorizontalSpacing(8)
        self.elem_spins = {}
        for _i, (_lbl, _key, _lo) in enumerate(
            (
                ("Buttons", "button_size", 0),
                ("Tabs", "tab_size", 0),
                ("Headers", "header_size", 0),
                ("Tree rows", "tree_row_size", 0),
                ("Scrollbar width", "scrollbar_size", 4),
            )
        ):
            _sp = QSpinBox()
            _sp.setRange(_lo, theme.ELEM_MAX)
            if _lo == 0:
                _sp.setSpecialValueText("auto")
                _sp.setToolTip("Minimum height in px; auto lets the font decide.")
            else:
                _sp.setToolTip("Scrollbar width in px.")
            _sp.setValue(theme.elem_px(_key, self.app_config.settings) or (9 if _lo else 0))
            _sp.setFixedWidth(64)
            _sp.valueChanged.connect(lambda v, k=_key: self._save_elem_size(k, v))
            _egrid.addWidget(QLabel(_lbl), _i // 3, (_i % 3) * 2)
            _egrid.addWidget(_sp, _i // 3, (_i % 3) * 2 + 1)
            self.elem_spins[_key] = _sp
        _egrid.setColumnStretch(6, 1)
        font_layout.addLayout(_egrid)

        # the selection colour of every list, tree and text field (theme.highlight_color)
        _hrow = QHBoxLayout()
        _hrow.addWidget(QLabel("Highlight colour"))
        self.highlight_btn = QPushButton()
        self.highlight_btn.setFixedSize(48, 20)
        self.highlight_btn.setToolTip("The background of selected rows and selected text, everywhere at once.")
        self.highlight_btn.clicked.connect(self._pick_highlight)
        _hrow.addWidget(self.highlight_btn)
        _hreset = QPushButton("default")
        _hreset.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.LINK_ALT}; }}")
        _hreset.clicked.connect(lambda: self._set_highlight(""))
        _hrow.addWidget(_hreset)
        _hrow.addStretch(1)
        font_layout.addLayout(_hrow)
        self._show_highlight()

        sec.addWidget(font_container)
        font_btn.toggled.connect(
            lambda checked, w=font_container, btn=font_btn: self._fold_guarded(w, checked, btn, "Fonts")
        )

    def _toggle_monaco(self, v):
        self.app_config.settings["use_monaco_editor"] = v
        self.app_config.save()
        ws = self.window().workspace
        if v:
            txt = ws.editor_native.toPlainText()
            ws.stack.setCurrentWidget(ws.editor_monaco)

            b64_text = base64.b64encode(txt.encode("utf-8")).decode("ascii")
            js = f"""
            (function() {{
                var attempts = 0;
                function trySet() {{
                    if (typeof window.setCode === 'function') {{
                        try {{
                            var bin = window.atob("{b64_text}");
                            var bytes = new Uint8Array(bin.length);
                            for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
                            window.setCode(new TextDecoder().decode(bytes));
                        }} catch(e) {{ console.error("Decode fail: " + e); }}
                    }} else if (attempts < 50) {{
                        attempts++; setTimeout(trySet, 100);
                    }} else {{ console.error("setCode missing."); }}
                }}
                trySet();
            }})();
            """
            if ws.editor_monaco.url().isEmpty():
                ws._pending_js = js
                ws.check_monaco_url()
            else:
                ws.editor_monaco.page().runJavaScript(js)
            ws.editor_monaco.setFocus()
        else:

            def _set_native(text):
                ws.editor_native.setPlainText(text)
                ws.stack.setCurrentWidget(ws.editor_native)
                ws.editor_native.setFocus()

            ws.editor_monaco.page().runJavaScript("window.getCode ? window.getCode() : ''", 0, _set_native)

    def _run_live_diff_selftest(self):
        """Agent-free probe. Stages 5 small edits to the open buffer
        with QTimer pauses so you can watch the animation."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        ws = None
        for w in QApplication.topLevelWidgets():
            cand = getattr(w, "workspace", None)
            if cand is not None and hasattr(cand, "animate_edit"):
                ws = cand
                break
        if ws is None:
            self.monaco_status.setText("No workspace editor available.")
            return
        cur = getattr(ws, "_current_path", "") or ""
        # bigger blocks showing distinct behaviors
        p1 = (
            "The context engine assembles every prompt turn from an append-only "
            "event log. Each reduction is a reversible overlay rather than a "
            "destructive edit, so no information is ever silently discarded."
        )
        swaps = [
            # 1. single word swapped mid-paragraph
            (p1, p1.replace("reversible overlay", "fully reversible overlay")),
            # 2. delete a clause from the middle of a sentence
            (
                "Load the file, parse the headers, validate the schema against the "
                "registry, normalize the rows, and finally commit them to the store.",
                "Load the file, normalize the rows, and finally commit them to the store.",
            ),
            # 3. insert a new clause mid-text
            (
                "A snapshot records the chat ceiling and restores the view on demand.",
                "A snapshot records the chat ceiling, captures the git SHA, stores a "
                "manifest, and restores the view on demand.",
            ),
            # 4. several scattered word replacements in one pass
            (
                "The agent reads the file, extracts the matching span, scores its "
                "relevance, and drops the rest from the working context window.",
                "The agent OPENS the file, extracts the relevant span, RANKS its "
                "usefulness, and EVICTS the rest from the active context window.",
            ),
            # 5. replace a whole paragraph wholesale
            (
                p1,
                "Knowledge is durable long-term memory; context is curated short-term "
                "memory. Both are shaped by agent and user alike. Every fold, eviction, "
                "and drop is an appended flag the assembler honors -- losslessly, and "
                "every token remains visible and reclaimable in the inspector.",
            ),
        ]

        def fire(i):
            if i >= len(swaps):
                self.monaco_status.setText("Live-diff self-test done (5 edits).")
                return
            old, new = swaps[i]
            try:
                ws.animate_edit(cur, old, new)
            except Exception as e:
                self.monaco_status.setText(f"self-test edit {i} failed: {e}")
            QTimer.singleShot(3200, lambda: fire(i + 1))

        self.monaco_status.setText("Running live-diff self-test...")
        fire(0)

    def download_monaco(self):
        """Download Monaco on a worker thread; _on_monaco_download_result reloads the editor on the GUI thread."""
        self.monaco_status.setText("Downloading ~12MB... Please wait.")
        if not getattr(self, "_monaco_result_connected", False):
            self._monaco_download_result.connect(self._on_monaco_download_result)
            self._monaco_result_connected = True
        s = self.app_config.settings  # read here: the worker thread touches no Qt object and no settings
        opts = {
            "wrap_initial": "'on'" if s.get("editor_word_wrap", True) else "'off'",
            "minimap_initial": str(s.get("editor_minimap", True)).lower(),
            "font_size": s.get("editor_font_size", 14),
        }
        asset_dir = Path.home() / ".config" / "craftwerk" / "cache"
        import threading

        def task():
            try:
                self._monaco_download_result.emit(str(install_monaco(asset_dir, **opts)), "")
            except Exception as e:
                self._monaco_download_result.emit("", str(e))

        threading.Thread(target=task, daemon=True).start()

    def _on_monaco_download_result(self, html_path, error):
        """GUI thread: show the outcome and reload the editor on the new cache."""
        if error:
            self.monaco_status.setText(f"Download failed: {error}")
            return
        self.monaco_status.setText("Offline Monaco installed and reloaded.")
        self._reload_monaco_after_download(Path(html_path))

    def _reload_monaco_after_download(self, html_path):
        """Re-navigate the Monaco webview to the freshly-written cache (GUI thread).
        Replaces the manual untick/tick of 'Use Monaco Editor'."""
        try:
            from PySide6.QtCore import QUrl

            ws = self.window().workspace
            if self.app_config.settings.get("use_monaco_editor", True):
                ws.editor_monaco.setUrl(QUrl.fromLocalFile(str(html_path.resolve())))
                ws.editor_monaco.reload()
        except Exception as e:
            self.monaco_status.setText("Reload failed: " + str(e))

    # [polish-r2] cache management for Monaco files
    def _reset_monaco_cache(self):
        from pathlib import Path

        asset_dir = Path.home() / ".config" / "craftwerk" / "cache"
        targets = [asset_dir / "monaco.html", asset_dir / "diff.html"]
        deleted = []
        for t in targets:
            try:
                if t.exists():
                    t.unlink()
                    deleted.append(t.name)
            except Exception as e:
                self.monaco_status.setText("Reset failed for " + t.name + ": " + str(e))
                return
        if deleted:
            self.monaco_status.setText("Cleared: " + ", ".join(deleted) + ". Next open will regenerate them.")
            global_logs.append("System Log", "[MONACO] Cache reset: " + ", ".join(deleted))  # [polish-r3-settings]
        else:
            self.monaco_status.setText("No generated HTML files to clear.")

    def _wipe_monaco_bundle(self):
        from pathlib import Path
        import shutil

        asset_dir = Path.home() / ".config" / "craftwerk" / "cache"
        monaco_dir = asset_dir / "monaco"
        try:
            if monaco_dir.exists():
                shutil.rmtree(monaco_dir)
                self.monaco_status.setText("Wiped offline bundle. Click 'Download Offline Monaco' to re-fetch.")
                global_logs.append(
                    "System Log", "[MONACO] Offline bundle wiped: " + str(monaco_dir)
                )  # [polish-r3-settings]
            else:
                self.monaco_status.setText("No offline bundle to wipe.")
        except Exception as e:
            self.monaco_status.setText("Wipe failed: " + str(e))

    # [/polish-r2]

    def save_fonts(self):
        self.app_config.settings["app_font_family"] = self.font_combo.currentFont().family()
        for k, spin in self.spins.items():
            self.app_config.settings[k] = spin.value()
        self.app_config.save()
        self.apply_style_cb()
        self._push_chat_font_vars()

    def _show_highlight(self):
        c = theme.highlight_color(self.app_config.settings)
        self.highlight_btn.setStyleSheet(f"background: {c}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px;")

    def _pick_highlight(self):
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog

        c = QColorDialog.getColor(QColor(theme.highlight_color(self.app_config.settings)), self, "Highlight colour")
        if c.isValid():
            self._set_highlight(c.name())

    def _set_highlight(self, value):
        """Store the selection colour (empty = the theme default) and restyle the window."""
        self.app_config.settings["highlight_color"] = value
        self.app_config.save()
        self.apply_style_cb()
        self._show_highlight()

    def _save_elem_size(self, key, value):
        """Store one element size and restyle the window; the floors and the scrollbar width are elem_qss."""
        self.app_config.settings[key] = int(value)
        self.app_config.save()
        self.apply_style_cb()

    def _set_font_linked(self, key, linked):
        """font_unlinked (a list of role names) IS the checkbox state. Membership,
        never a parallel boolean, so no flag can disagree with a value."""
        cur = list(self.app_config.settings.get("font_unlinked") or [])
        if linked and key in cur:
            cur.remove(key)
        elif not linked and key not in cur:
            cur.append(key)
        else:
            return
        self.app_config.settings["font_unlinked"] = cur
        self.app_config.save()

    def _step_fonts(self, delta):
        """Global +/-: theme.step_fonts adds the same integer to every linked role, refusing the whole step at the
        bound: one stalled role while its peers move destroys the relative shape the reverse step cannot restore."""
        try:
            new = theme.step_fonts(self.app_config.settings, delta)
        except ValueError as e:
            self._font_step_msg.setText(str(e))
            self._font_step_msg.setStyleSheet(f"color: {theme.BAD};")
            return
        for k, v in new.items():
            sp = self.spins.get(k)
            if sp is None:
                continue
            sp.blockSignals(True)  # else 14 setValue -> 14 save_fonts
            sp.setValue(v)
            sp.blockSignals(False)
        self._font_step_msg.setText("%+dpx on %d role(s)" % (delta, len(new)))
        self._font_step_msg.setStyleSheet(f"color: {theme.FG_MUTE};")
        self.save_fonts()  # writes every spin, saves once, re-applies

    def _push_chat_font_vars(self):
        """Push the chat page's CSS font vars live, so tables and code bubbles update without a reload.
        Without a chat_panel on the top-level window it does nothing, and the on-load push in chat.py stays."""
        try:
            s = self.app_config.settings
            # was the 4th defaults home - 13/11/12 against the
            # registry's 11/10/10. px_for clamps too, so a corrupt stored
            # value reaches the web view bounded.
            chat_px = theme.px_for("chat_font_size", s)
            code_px = theme.px_for("code_font_size", s)
            table_px = theme.px_for("table_font_size", s)
            win = self.window()
            panel = getattr(win, "chat_panel", None) if win else None
            wv = getattr(panel, "web_view", None) if panel else None
            if wv is None:
                return
            js = (
                "document.documentElement.style.setProperty('--chat-font-size','%dpx');"
                "document.documentElement.style.setProperty('--code-font-size','%dpx');"
                "document.documentElement.style.setProperty('--table-font-size','%dpx');" % (chat_px, code_px, table_px)
            )
            wv.page().runJavaScript(js)
        except Exception:
            pass

    def _on_explorer_icons_toggled(self, v):
        self.app_config.settings["show_explorer_icons"] = v
        self.app_config.save()
        # Force a reload of the explorer's tree model so icons appear/disappear.
        try:
            win = self.window()
            if hasattr(win, "explorer_panel"):
                win.explorer_panel.file_model.show_icons = v
                win.explorer_panel.file_model.load()
        except Exception as e:
            global_logs.append("System Log", f"[SETTINGS] icon toggle failed: {e}")

    def _on_minimap_toggled(self, v):
        self.app_config.settings["editor_minimap"] = v
        self.app_config.save()
        try:
            win = self.window()
            if hasattr(win, "workspace") and hasattr(win.workspace, "editor_monaco"):
                win.workspace.editor_monaco.page().runJavaScript(
                    f"if(window.editor) window.editor.updateOptions({{minimap: {{enabled: {str(v).lower()}}}}});"
                )
            if hasattr(win, "diff_panel") and hasattr(win.diff_panel, "editor"):
                win.diff_panel.editor.page().runJavaScript(
                    f"if(window.editor) window.editor.updateOptions({{minimap: {{enabled: {str(v).lower()}}}}});"
                )
        except Exception:
            pass

    def _on_context_icons_toggled(self, v):
        self.app_config.settings["show_context_icons"] = v
        self.app_config.save()
        try:
            win = self.window()
            if hasattr(win, "context_panel") and hasattr(win.context_panel, "refresh"):
                win.context_panel.refresh()
        except Exception as e:
            global_logs.append("System Log", f"[SETTINGS] icon toggle failed: {e}")

    def _on_dim_terminal_toggled(self, v):
        self.app_config.settings["dim_terminal_font"] = v
        self.app_config.save()
        try:
            win = self.window()
            if hasattr(win, "apply_global_styles"):
                win.apply_global_styles()
        except Exception as e:
            global_logs.append("System Log", f"[SETTINGS] dim term failed: {e}")
