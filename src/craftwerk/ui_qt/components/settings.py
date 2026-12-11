"""Settings panel — global preferences UI.

Extracted from components/__init__.py in patch 11.
"""

import base64
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt as _Qt372
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox,
    QLabel, QPushButton, QCheckBox, QComboBox, QSpinBox,
    QFontComboBox, QPlainTextEdit, QScrollArea, QSlider,
    QSizePolicy, QApplication, QInputDialog,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared.swallowed import swallowed
from .monaco import MONACO_EDITOR_TEMPLATE, WheelDelayFilter
from qtflex import FlowGrid, cap_widths


class _FlowCells(FlowGrid):
    """A launch-parameter group: cells wrap from three columns down to one as the panel narrows."""

    def addLayout(self, layout, *_position):  # the old grid's call shape; the flow decides row and column
        return self.add_layout(layout)

from craftwerk.monaco_assets import MONACO_TIMEOUT_S, MONACO_URL, install_monaco  # noqa: F401 - one fetch, shared


class SettingsPanel(QWidget):
    # Result of an async GPU apply. (ok: bool, msg: str)
    # Used to marshal subprocess outcomes back to the UI thread.
    _gpu_apply_result = Signal(bool, str)
    _monaco_download_result = Signal(str, str)  # (html path, error) from the download thread

    def _build_debug_channels_group(self, sec):
        """One checkbox per registered debug channel. Persists the whole
        {channel: bool} dict under app_config['debug_channels'] and mirrors
        each toggle into the live debug._ENABLED set so it takes effect now.
        Attaches via sec.addWidget (matching the other debug widgets)."""
        from agentkern import debug as _dbg
        chans = _dbg.registered_channels()
        if not chans:
            return
        saved = self.app_config.settings.get("debug_channels", {}) or {}
        box = QGroupBox("Debug channels")
        grid = QGridLayout(box)
        row = 0
        for name in sorted(chans):
            cb = QCheckBox(name)
            cb.setToolTip(chans.get(name, ""))
            on = bool(saved.get(name, False))
            cb.setChecked(on)
            _dbg.set_enabled(name, on)

            def _mk(n):
                def _h(v):
                    _dbg.set_enabled(n, bool(v))
                    d = dict(self.app_config.settings.get("debug_channels", {}) or {})
                    d[n] = bool(v)
                    self.app_config.settings.update({"debug_channels": d})
                    self.app_config.save()
                return _h
            cb.toggled.connect(_mk(name))
            grid.addWidget(cb, row // 2, row % 2)
            row += 1
        sec.addWidget(box)

    def __init__(self, app_config, apply_style_cb):
        super().__init__()
        self.app_config = app_config
        self.apply_style_cb = apply_style_cb

        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet(f'QScrollArea {{ border: none; background: {theme.EDITOR_BG}; }}')

        self.container = QWidget()
        self.container.setObjectName("settingsContainer")
        self.container.setStyleSheet(f'#settingsContainer {{ background: {theme.EDITOR_BG}; }}')
        self.layout = QVBoxLayout(self.container)
        self.layout.setSpacing(15)
        self.layout.setContentsMargins(20, 20, 20, 20)

        self.scroll_area.setWidget(self.container)
        main_layout.addWidget(self.scroll_area)

        self.build_user_interface_section()
        self.build_llm_server_section()
        self.build_agent_section()
        self.build_gpu_section()
        self.build_shutdown_section()
        self.build_debug_section()

        self.layout.addStretch()
        self._fit_widths()
        # patch432: guard EVERY wheel-hijacking child (the old two-class
        # whitelist missed sliders + the command preview). StrongFocus =
        # the wheel can never grab focus; a click engages the widget.
        from PySide6.QtWidgets import (QComboBox, QSpinBox, QDoubleSpinBox,
                                       QSlider, QPlainTextEdit, QAbstractScrollArea)
        from PySide6.QtCore import Qt as _Qt
        _guard = (self.findChildren(QComboBox) + self.findChildren(QSpinBox)
                  + self.findChildren(QDoubleSpinBox) + self.findChildren(QSlider)
                  + self.findChildren(QPlainTextEdit))
        for widget in _guard:
            widget.setFocusPolicy(_Qt.FocusPolicy.StrongFocus)
            widget.installEventFilter(self.wheel_filter)
            if isinstance(widget, QAbstractScrollArea):
                widget.viewport().installEventFilter(self.wheel_filter)


    def create_section(self, title):
        box = QWidget()
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0,0,0,0)

        toggle_btn = QPushButton(f"▼ {title}")
        toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle_btn.setStyleSheet(f'text-align: left; font-weight: normal; color: {theme.LINK_ALT}; border: none; font-size: 12px; padding: 5px 0;')
        toggle_btn.setCheckable(True)
        # patch436: restore persisted collapse state (keyed by section title)
        _coll = self.app_config.settings.get("settings_collapsed", {}) if self.app_config else {}
        _open = bool(_coll.get(title, True)) if isinstance(_coll, dict) else True
        toggle_btn.setChecked(_open)

        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(15, 5, 5, 15)

        box_layout.addWidget(toggle_btn)
        box_layout.addWidget(content_widget)

        def _on_toggle(checked, w=content_widget, btn=toggle_btn, t=title):
            self._fold_guarded(w, checked, btn, t, key=t)
        toggle_btn.toggled.connect(_on_toggle)
        self._fold_guarded(content_widget, _open, toggle_btn, title)  # apply restored state; only a click saves it
        self.layout.addWidget(box)

        line = QWidget(); line.setFixedHeight(1); line.setStyleSheet(f'background-color: {theme.HAIRLINE};')
        self.layout.addWidget(line)

        return content_layout

    def _restore_scroll_pos(self):
        try:
            v = int(self.app_config.settings.get("settings_scroll_pos", 0)) if self.app_config else 0
            self.scroll_area.verticalScrollBar().setValue(v)
        except Exception:
            pass

    def _save_scroll_pos(self):
        try:
            if self.app_config:
                self.app_config.settings["settings_scroll_pos"] = int(
                    self.scroll_area.verticalScrollBar().value())
                self.app_config.save()
        except Exception:
            pass

    def _fit_widths(self):
        """Cap inputs so none stretches across a wide panel, wrap long notes, and let the preset combo shrink below
        its longest preset name: the panel then narrows to its narrowest grid instead of its widest row."""
        from PySide6.QtWidgets import QComboBox, QSlider, QAbstractSpinBox, QLineEdit
        cap_widths(self.container, {QComboBox: 380, QSlider: 360, QAbstractSpinBox: 150, QLineEdit: 480})
        for cls, floor in ((QSlider, 180), (QLineEdit, 240)):  # aligned left, a widget takes its own size hint
            for w in self.container.findChildren(cls):
                if isinstance(w.parentWidget(), (QAbstractSpinBox, QComboBox)):
                    continue  # the editor inside a spin box or a combo follows its control
                if w.minimumWidth() < floor <= w.maximumWidth():
                    w.setMinimumWidth(floor)
        self.model_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setMinimumContentsLength(20)
        for lab in self.container.findChildren(QLabel):
            if len(lab.text()) > 60 and not lab.wordWrap():
                lab.setWordWrap(True)

    def build_user_interface_section(self):
        sec = self.create_section("User Interface")
        self.wheel_filter = WheelDelayFilter(self.app_config)

        _ui_holder = QWidget()  # the checkboxes wrap to fewer columns as the panel narrows
        grid = FlowGrid(_ui_holder, max_columns=3, hspacing=10, vspacing=10)
        grid.setContentsMargins(0, 0, 0, 0)

        self.cb_auto = QCheckBox("Auto expand folders")
        self.cb_auto.setChecked(self.app_config.settings.get("auto_expand_presets", True))
        self.cb_auto.toggled.connect(lambda v: [self.app_config.settings.update({"auto_expand_presets": v}), self.app_config.save()])

        self.cb_export_ext = QCheckBox("Open exports externally")
        self.cb_export_ext.setChecked(self.app_config.settings.get("export_open_external", False))
        self.cb_export_ext.toggled.connect(lambda v: [self.app_config.settings.update({"export_open_external": v}), self.app_config.save()])

        self.cb_monaco = QCheckBox("Use Monaco Editor")
        self.cb_monaco.setChecked(self.app_config.settings.get("use_monaco_editor", False))
        self.cb_live_diff = QCheckBox("Diff animation")
        self.cb_live_diff.setChecked(self.app_config.settings.get("live_diff_view", True))
        self.cb_live_diff.toggled.connect(
            lambda v: [self.app_config.settings.update({"live_diff_view": bool(v)}), self.app_config.save()])
        self.cb_live_hl = QCheckBox("Highlight live-diff edits")
        self.cb_live_hl.setChecked(self.app_config.settings.get("live_diff_highlight", True))
        self.cb_live_hl.toggled.connect(
            lambda v: [self.app_config.settings.update({"live_diff_highlight": bool(v)}), self.app_config.save()])
        self._lbl_live_speed = QLabel("Live-diff speed: %d ms/char" % int(self.app_config.settings.get("live_diff_speed", 22)))
        self.sld_live_speed = QSlider()
        self.sld_live_speed.setOrientation(Qt.Horizontal)
        self.sld_live_speed.setMinimum(0)
        self.sld_live_speed.setMaximum(120)
        self.sld_live_speed.setValue(int(self.app_config.settings.get("live_diff_speed", 22)))
        self.sld_live_speed.setToolTip("0 = instant replace; higher = slower typing")
        self.sld_live_speed.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"live_diff_speed": int(v)}), self.app_config.save(),
                       self._lbl_live_speed.setText("Live-diff speed: %d ms/char" % int(v))])
        from PySide6.QtWidgets import QPushButton as _QPBld
        self.btn_test_live_diff = _QPBld("Test live-diff (5 edits)")
        self.btn_test_live_diff.setToolTip(
            "Fires 5 staged animate_edit calls on the open editor buffer, "
            "agent-free. Open a file in the Monaco editor first.")
        self.btn_test_live_diff.clicked.connect(self._run_live_diff_selftest)
        from PySide6.QtWidgets import QSpinBox as _QSpnLd, QLabel as _QLblLd, QHBoxLayout as _QHBLd, QWidget as _QWLd
        self._lbl_live_cap = _QLblLd("Live-diff cap (regions):")
        self.spn_live_cap = _QSpnLd()
        self.spn_live_cap.setRange(5, 500)
        self.spn_live_cap.setValue(int(self.app_config.settings.get("live_diff_cap", 60)))
        self.spn_live_cap.setToolTip("Edits with more changed regions than this skip the typewriter (plain reload).")
        self.spn_live_cap.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"live_diff_cap": int(v)}), self.app_config.save()])
        self._row_live_cap = _QWLd()
        _hb_cap = _QHBLd(self._row_live_cap); _hb_cap.setContentsMargins(0, 0, 0, 0)
        _hb_cap.addWidget(self._lbl_live_cap); _hb_cap.addWidget(self.spn_live_cap); _hb_cap.addStretch()
        self.cb_monaco.toggled.connect(self._toggle_monaco)

        self.cb_explorer_icons = QCheckBox("Show Explorer icons")
        self.cb_explorer_icons.setChecked(self.app_config.settings.get("show_explorer_icons", True))
        self.cb_explorer_icons.toggled.connect(self._on_explorer_icons_toggled)

        self.cb_dim_term = QCheckBox("Dim terminal font")
        self.cb_term_echo = QCheckBox("Show input in terminal output")
        self.cb_term_echo.setChecked(self.app_config.settings.get("echo_terminal_commands", False))
        self.cb_term_echo.toggled.connect(lambda v: (self.app_config.settings.__setitem__("echo_terminal_commands", v), self.app_config.save()))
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
        self.cb_pp_gauge.toggled.connect(lambda v: [
            self.app_config.settings.update({"pp_show_gauge": bool(v)}),
            self.app_config.save(),
            (self.window.chat_panel.set_pp_show_gauge(bool(v))
             if getattr(getattr(self, "window", None), "chat_panel", None) else None)])
        grid.addWidget(self.cb_pp_gauge)
        _speed_row = QHBoxLayout()  # the live-diff speed: its label, then the slider
        _speed_row.addWidget(self._lbl_live_speed)
        _speed_row.addWidget(self.sld_live_speed, 1)
        # patch350: restore all suppressed confirmation dialogs.
        from craftwerk.ui_qt.shared.confirm import reset_suppressed as _reset_dlg
        from PySide6.QtWidgets import QPushButton as _QPB, QMessageBox as _QMB
        self.btn_reset_dlg = _QPB('Reset dialog warnings')
        self.btn_reset_dlg.clicked.connect(
            lambda: [_reset_dlg(self.app_config),
                     _QMB.information(self, 'Dialogs', 'All confirmation dialogs restored.')])

        # patch33: restore-selection-after-export toggle
        self.cb_revert_sel = QCheckBox("Restore file selection after export")
        self.cb_revert_sel.setToolTip(
            "After exporting, re-check the files that were selected before the "
            "export. Turn off to let the selection clear on export.")
        self.cb_revert_sel.setChecked(
            self.app_config.settings.get("revert_selection_after_export", True))
        self.cb_revert_sel.toggled.connect(
            lambda v: [self.app_config.settings.update(
                {"revert_selection_after_export": v}), self.app_config.save()])

        lbl_search = QLabel("Search Delay (ms):")
        spin_search = QSpinBox()
        spin_search.setRange(0, 2000)
        spin_search.setSingleStep(50)
        spin_search.setValue(self.app_config.settings.get("search_delay_ms", 300))
        spin_search.valueChanged.connect(lambda v: [self.app_config.settings.update({"search_delay_ms": v}), self.app_config.save()])

        lbl_scroll = QLabel("Scroll Hover Delay (ms):")
        spin_scroll = QSpinBox()
        spin_scroll.setRange(0, 1000)
        spin_scroll.setSingleStep(50)
        spin_scroll.setValue(self.app_config.settings.get("scroll_delay_ms", 150))
        spin_scroll.valueChanged.connect(lambda v: [self.app_config.settings.update({"scroll_delay_ms": v}), self.app_config.save()])

        _d_holder = QWidget()  # the three delays wrap like the checkboxes above
        dgrid = FlowGrid(_d_holder, max_columns=3, hspacing=10, vspacing=6)
        dgrid.setContentsMargins(0, 0, 0, 0)
        d_lay1 = QHBoxLayout(); d_lay1.addWidget(lbl_search); d_lay1.addWidget(spin_search)
        d_lay2 = QHBoxLayout(); d_lay2.addWidget(lbl_scroll); d_lay2.addWidget(spin_scroll)
        dgrid.add_layout(d_lay1)
        dgrid.add_layout(d_lay2)

        lbl_tt = QLabel("Tooltip Delay (ms):")  # patch621
        spin_tt = QSpinBox()
        spin_tt.setRange(0, 3000)
        spin_tt.setSingleStep(50)
        spin_tt.setValue(self.app_config.settings.get("tooltip_delay_ms", 700))
        spin_tt.valueChanged.connect(lambda v: [self.app_config.settings.update({"tooltip_delay_ms": v}), self.app_config.save()])
        d_lay3 = QHBoxLayout(); d_lay3.addWidget(lbl_tt); d_lay3.addWidget(spin_tt)
        dgrid.add_layout(d_lay3)

        sec.addWidget(_ui_holder)
        sec.addWidget(_d_holder)
        sec.addLayout(_speed_row)

        self.btn_update_monaco = QPushButton("⬇ Download Offline Monaco")
        self.btn_update_monaco.setStyleSheet(f'background: transparent; border: none; color: {theme.GOOD}; font-weight: bold; font-size: 11px; padding: 4px 8px;')
        self.btn_update_monaco.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update_monaco.clicked.connect(self.download_monaco)
        sec.addWidget(self._row_live_cap)
        sec.addWidget(self.btn_test_live_diff)
        sec.addWidget(self.btn_reset_dlg)

        self.monaco_status = QLabel("")
        self.monaco_status.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 11px;')
        sec.addWidget(self.monaco_status)

        # [polish-r2] collapsible help + reset buttons under Download Monaco
        _help_toggle = QPushButton("▶ When do I need to re-download Monaco?")
        _help_toggle.setCheckable(True)
        _help_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        _help_toggle.setStyleSheet(
            f'QPushButton {{ text-align: left; color: {theme.FG_MUTE}; font-size: 10px; background: transparent; border: none; padding: 4px 0; }} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}'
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
            f'color: {theme.FG_FAINT}; font-size: 10px; padding: 4px 12px 8px 12px; background: {theme.BG_HEADER}; border-left: 2px solid {theme.HAIRLINE};'
        )
        _help_body.setVisible(False)
        def _on_help_toggled(checked, btn=_help_toggle, body=_help_body):
            self._fold_guarded(body, checked, btn, "When do I need to re-download Monaco?")
        _help_toggle.toggled.connect(_on_help_toggled)
        # patch438: persist in the SAME settings_collapsed dict (one home)
        _hk = "monaco_redownload_help"
        if self.app_config and self.app_config.settings.get(
                "settings_collapsed", {}).get(_hk, False):
            _help_toggle.setChecked(True)   # fires _on_help_toggled -> shows body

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
            f'QPushButton {{ background: transparent; border: none; color: {theme.EDITOR_FG}; font-size: 11px; padding: 4px 8px; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}'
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
            f'QPushButton {{ background: transparent; border: none; color: {theme.WARN_HOVER}; font-size: 11px; padding: 4px 8px; }} QPushButton:hover {{ color: {theme.WARN_HOVER}; }}'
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


        font_btn = QPushButton("▼ Fonts")
        font_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        font_btn.setStyleSheet(f'text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 13px; padding-top: 10px;')
        font_btn.setCheckable(True)
        font_btn.setChecked(True)
        # patch439: persist Fonts state in settings_collapsed. Restore is
        # DEFERRED (singleShot 0) so the app's own toggled handler - wired
        # later in this builder - is connected before the state applies.
        _fk = "fonts_subsection"
        if self.app_config and not self.app_config.settings.get(
                "settings_collapsed", {}).get(_fk, True):
            from PySide6.QtCore import QTimer as _QT439
            _QT439.singleShot(0, lambda b=font_btn: b.setChecked(False))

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

        # 1159: grouped by SURFACE, not by leftover. Every row is an
        # absolute px; the relative shape IS the numbers. `linked` = the global
        # stepper moves this role. The old `pairs` list carried its own defaults
        # (chat 13, code 11, table 12, titles 10, editor 13, term 13, input 12)
        # - a 3rd home disagreeing with agentkern.config's _REGISTRY. Gone.
        _FONT_GROUPS = [
            ("Interface", [
                ("Base (labels, inputs, menus)", "ui_font_size"),
                ("Buttons", "button_font_size"),
                ("Tabs", "tabs_font_size"),
                ("Titles & headers", "titles_font_size"),
                ("Trees & lists", "tree_font_size"),
                ("Dropdowns", "dropdown_font_size"),
                ("Checkboxes", "checkbox_font_size"),
            ]),
            ("Code surfaces", [
                ("Editor", "editor_font_size"),
                ("Terminal", "term_font_size"),
                ("Chat input", "input_font_size"),
            ]),
            ("Chat render", [
                ("Chat body", "chat_font_size"),
                ("Code bubbles", "code_font_size"),
                ("Md. tables", "table_font_size"),
            ]),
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
            _h.setStyleSheet(
                f'color: {theme.FG_MUTE}; font-weight: bold; padding-top: 8px;')
            grid2.addWidget(_h, _r, 0, 1, 3)
            _r += 1
            for _lbl, _key in _grows:
                grid2.addWidget(QLabel(_lbl), _r, 0)
                spin = QSpinBox()
                spin.setRange(theme.FONT_MIN, theme.FONT_MAX)
                spin.setValue(theme.px_for(_key, self.app_config.settings))
                spin.setFixedWidth(50); spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                spin.lineEdit().setReadOnly(True)
                spin.lineEdit().selectionChanged.connect(
                    lambda w=spin: w.lineEdit().deselect())
                spin.valueChanged.connect(self.save_fonts)
                grid2.addWidget(spin, _r, 1)
                self.spins[_key] = spin
                cb = QCheckBox("linked")
                cb.setToolTip("Ticked: the +/- stepper moves this role with the "
                              "others.\nUnticked: this role holds its own size.")
                cb.setChecked(_key not in _unlinked)
                cb.toggled.connect(
                    lambda v, k=_key: self._set_font_linked(k, v))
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
            _sb.setToolTip("%s 1px on every LINKED role, in one step."
                           % ("Add" if _d > 0 else "Remove"))
            _sb.clicked.connect(lambda _=False, d=_d: self._step_fonts(d))
            _steprow.addWidget(_sb)
        self._font_step_msg = QLabel("")
        self._font_step_msg.setStyleSheet(f'color: {theme.FG_MUTE};')
        _steprow.addWidget(self._font_step_msg)
        _steprow.addStretch()
        font_layout.addLayout(_steprow)

        # element sizes (theme.elem_px): a floor for buttons, tabs, headers and tree rows, 0 = the font decides;
        # the scrollbar width is absolute
        _eh = QLabel("Element sizes")
        _eh.setStyleSheet(f'color: {theme.FG_MUTE}; font-weight: bold; padding-top: 8px;')
        font_layout.addWidget(_eh)
        _egrid = QGridLayout()
        _egrid.setContentsMargins(0, 0, 0, 0)
        _egrid.setHorizontalSpacing(8)
        self.elem_spins = {}
        for _i, (_lbl, _key, _lo) in enumerate((("Buttons", "button_size", 0), ("Tabs", "tab_size", 0),
                                                ("Headers", "header_size", 0), ("Tree rows", "tree_row_size", 0),
                                                ("Scrollbar width", "scrollbar_size", 4))):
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
        _hreset.setStyleSheet(f'QPushButton {{ background: transparent; border: none; color: {theme.LINK_ALT}; }}')
        _hreset.clicked.connect(lambda: self._set_highlight(""))
        _hrow.addWidget(_hreset)
        _hrow.addStretch(1)
        font_layout.addLayout(_hrow)
        self._show_highlight()

        sec.addWidget(font_container)
        font_btn.toggled.connect(
            lambda checked, w=font_container, btn=font_btn: self._fold_guarded(w, checked, btn, "Fonts"))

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
        """patch361: agent-free probe. Stages 5 small edits to the open buffer
        with QTimer pauses so you can watch the animation."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        ws = None
        for w in QApplication.topLevelWidgets():
            cand = getattr(w, "workspace", None)
            if cand is not None and hasattr(cand, "animate_edit"):
                ws = cand; break
        if ws is None:
            self.monaco_status.setText("No workspace editor available.")
            return
        cur = getattr(ws, "_current_path", "") or ""
        # patch379: bigger blocks showing distinct behaviors
        p1 = ("The context engine assembles every prompt turn from an append-only "
              "event log. Each reduction is a reversible overlay rather than a "
              "destructive edit, so no information is ever silently discarded.")
        swaps = [
            # 1. single word swapped mid-paragraph
            (p1, p1.replace("reversible overlay", "fully reversible overlay")),
            # 2. delete a clause from the middle of a sentence
            ("Load the file, parse the headers, validate the schema against the "
             "registry, normalize the rows, and finally commit them to the store.",
             "Load the file, normalize the rows, and finally commit them to the store."),
            # 3. insert a new clause mid-text
            ("A snapshot records the chat ceiling and restores the view on demand.",
             "A snapshot records the chat ceiling, captures the git SHA, stores a "
             "manifest, and restores the view on demand."),
            # 4. several scattered word replacements in one pass
            ("The agent reads the file, extracts the matching span, scores its "
             "relevance, and drops the rest from the working context window.",
             "The agent OPENS the file, extracts the relevant span, RANKS its "
             "usefulness, and EVICTS the rest from the active context window."),
            # 5. replace a whole paragraph wholesale
            (p1,
             "Knowledge is durable long-term memory; context is curated short-term "
             "memory. Both are shaped by agent and user alike. Every fold, eviction, "
             "and drop is an appended flag the assembler honors -- losslessly, and "
             "every token remains visible and reclaimable in the inspector."),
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
        opts = {"wrap_initial": "'on'" if s.get("editor_word_wrap", True) else "'off'",
                "minimap_initial": str(s.get("editor_minimap", True)).lower(),
                "font_size": s.get("editor_font_size", 14)}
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
            self.monaco_status.setText("Cleared: " + ", ".join(deleted) +
                                       ". Next open will regenerate them.")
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
                self.monaco_status.setText(
                    "Wiped offline bundle. Click 'Download Offline Monaco' to re-fetch."
                )
                global_logs.append("System Log", "[MONACO] Offline bundle wiped: " + str(monaco_dir))  # [polish-r3-settings]
            else:
                self.monaco_status.setText("No offline bundle to wipe.")
        except Exception as e:
            self.monaco_status.setText("Wipe failed: " + str(e))
    # [/polish-r2]

    def save_fonts(self):
        self.app_config.settings["app_font_family"] = self.font_combo.currentFont().family()
        for k, spin in self.spins.items(): self.app_config.settings[k] = spin.value()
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
        """Global +/-: theme.step_fonts adds the SAME integer to every linked
        role, and BLOCKS WHOLE at the 8..32 bound rather than stalling one role
        while its peers move - a stalled role destroys the relative shape and the
        reverse step cannot restore it."""
        try:
            new = theme.step_fonts(self.app_config.settings, delta)
        except ValueError as e:
            self._font_step_msg.setText(str(e))
            self._font_step_msg.setStyleSheet(f'color: {theme.BAD};')
            return
        for k, v in new.items():
            sp = self.spins.get(k)
            if sp is None:
                continue
            sp.blockSignals(True)   # else 14 setValue -> 14 save_fonts
            sp.setValue(v)
            sp.blockSignals(False)
        self._font_step_msg.setText("%+dpx on %d role(s)" % (delta, len(new)))
        self._font_step_msg.setStyleSheet(f'color: {theme.FG_MUTE};')
        self.save_fonts()   # writes every spin, saves once, re-applies

    def _push_chat_font_vars(self):
        """patch85: push the chat-page CSS font vars live so tables / code
        bubbles update without a chat reload, matching the other fonts.
        Guarded: self.window() is the top-level widget and may not expose
        chat_panel — on any miss this silently no-ops and the on-load push
        (chat.py _sync_initial_js_state) stays the fallback."""
        try:
            s = self.app_config.settings
            # 1159: was the 4th defaults home - 13/11/12 against the
            # registry's 11/10/10. px_for clamps too, so a corrupt stored
            # value reaches the web view bounded.
            chat_px  = theme.px_for("chat_font_size", s)
            code_px  = theme.px_for("code_font_size", s)
            table_px = theme.px_for("table_font_size", s)
            win = self.window()
            panel = getattr(win, "chat_panel", None) if win else None
            wv = getattr(panel, "web_view", None) if panel else None
            if wv is None:
                return
            js = ("document.documentElement.style.setProperty('--chat-font-size','%dpx');"
                  "document.documentElement.style.setProperty('--code-font-size','%dpx');"
                  "document.documentElement.style.setProperty('--table-font-size','%dpx');"
                  % (chat_px, code_px, table_px))
            wv.page().runJavaScript(js)
        except Exception:
            pass

    def build_llm_server_section(self):
        sec = self.create_section("LLM Server")
        _hint = QLabel("All settings auto-save the moment you change them - no save button needed. "
                       "\n\nThe server log follows ~/.config/craftwerk/logs/llama-server.log, "
                       "so a server left running survives app restarts WITH its log view.")
        _hint.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 10px;')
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
                if data and "model_name" in data: model_names.append(data["model_name"])
            except Exception as e: swallowed(f"preset {f.name}", e)
        self.model_combo.addItems(model_names)
        saved_model = self.app_config.settings.get("llm_model", "")
        if saved_model in model_names: self.model_combo.setCurrentText(saved_model)
        self.model_combo.currentTextChanged.connect(self.on_model_changed)
        # a preset change reloads the parameter controls, so an edit never saves the previous preset's values
        self.model_combo.currentTextChanged.connect(
            lambda t: self._load_params_1041(t.removesuffix(" *")) if getattr(self, "_p1041", None) else None)
        row.addWidget(self.model_combo)
        from craftwerk.ui_qt.components.vision_toggle import VisionToggle
        self.vision_toggle = VisionToggle(self)  # mirrors Launch parameters > vision, bound once that is built
        row.addWidget(self.vision_toggle)
        _acts_w = QWidget()  # the preset actions flow onto a second line when the panel narrows
        _acts = FlowGrid(_acts_w, hspacing=6, vspacing=2, uniform=False)
        _acts.setContentsMargins(0, 0, 0, 0)
        from PySide6.QtCore import QTimer as _QT777
        _QT777.singleShot(0, self._ensure_models_watcher)  # patch777 (s16: never at import time)

        btn_open = QPushButton("open in editor")
        btn_open.setStyleSheet(f'background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.WARN_HOVER};')
        btn_open.setStyleSheet(f'background: transparent; color: {theme.LINK_ALT}; font-weight: bold; border: none; font-size: 11px;')
        btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open.clicked.connect(self._open_model_yaml)

        btn_save1041 = QPushButton("save")
        btn_save1041.setStyleSheet(f'background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.GOOD_HOVER};')
        btn_save1041.clicked.connect(self._save_preset_1041)
        _acts.addWidget(btn_save1041)
        btn_load1041 = QPushButton("load")
        btn_load1041.setStyleSheet(f'background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.LINK_ALT};')
        btn_load1041.setToolTip("restore preset defaults (discard edits)")
        btn_load1041.clicked.connect(self._restore_preset_1041)
        _acts.addWidget(btn_load1041)
        btn_del1041 = QPushButton("delete")
        btn_del1041.setStyleSheet(f'background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.BAD};')
        btn_del1041.clicked.connect(self._delete_preset_1041)
        _acts.addWidget(btn_del1041)
        btn_save_as = QPushButton("save as")
        btn_save_as.setStyleSheet(f'background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {theme.GOOD_HOVER};')
        btn_save_as.setStyleSheet(f'background: transparent; color: {theme.LINK_ALT}; font-weight: bold; border: none; font-size: 11px;')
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
        start_qss = (
            f'QPushButton {{ background: transparent; border: none;                 font-weight: bold; padding: 4px 8px;                 font-size: 12px; color: {theme.GOOD}; }} QPushButton:hover   {{ color: {theme.GOOD_HOVER}; }} QPushButton:pressed {{ color: {theme.GOOD_HOVER}; }} QPushButton:disabled {{ color: {theme.GOOD_DIM}; }}'
        )
        stop_qss = (
            f'QPushButton {{ background: transparent; border: none;                 font-weight: bold; padding: 4px 8px;                 font-size: 12px; color: {theme.BAD}; }} QPushButton:hover   {{ color: {theme.BAD_HOVER}; }} QPushButton:pressed {{ color: {theme.BAD_HOVER}; }} QPushButton:disabled {{ color: {theme.BAD_DIM}; }}'
        )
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

        # 1044: label removed (fold header owns the title)

        # --- 1041: launch parameters (grouped controls, live preview) ---
        from PySide6.QtWidgets import QDoubleSpinBox, QSlider, QGridLayout
        from PySide6.QtCore import Qt as _Qt
        from craftwerk.ui_qt.shared import model_overrides as _mo
        self._p1041 = {}
        params_box = QWidget()  # 1044: frameless, house fold

        params_v = QVBoxLayout(params_box); params_v.setContentsMargins(15, 0, 5, 5)
        _groups = {}
        # 1044: fold handled by _mini_fold_1044 at addWidget site

        for _grp, _key, _wt, _cfg in _mo.PARAM_SPECS:
            if _grp not in _groups:
                _gb = QGroupBox(_grp); _gl = _FlowCells(_gb, max_columns=3, hspacing=16, vspacing=6)
                _gb.setStyleSheet(f'QGroupBox{{border:none; margin-top:14px; color:{theme.FG_MUTE}; font-size:12px;}} QGroupBox::title{{subcontrol-origin: margin; left:0;}}')  # 1044 frameless
                _groups[_grp] = (_gl, [0]); params_v.addWidget(_gb)
            _gl, _cnt = _groups[_grp]
            _r, _c = divmod(_cnt[0], 3); _cnt[0] += 1
            _cell = QHBoxLayout(); _klbl = QLabel(_key); _klbl.setToolTip(_mo.PARAM_TIPS.get(_key, ""))
            _cell.addWidget(_klbl)
            if _wt == "flag":
                _w = QCheckBox(); _w.stateChanged.connect(lambda *_: self._on_param_edit_1041())
            elif _wt == "spin":
                _w = QSpinBox(); _w.setRange(_cfg[0], _cfg[1]); _w.setSingleStep(_cfg[2])
                _w.valueChanged.connect(lambda *_: self._on_param_edit_1041())
            elif _wt == "dspin":
                _w = QDoubleSpinBox(); _w.setRange(_cfg[0], _cfg[1]); _w.setSingleStep(_cfg[2]); _w.setDecimals(2)
                _w.valueChanged.connect(lambda *_: self._on_param_edit_1041())
            elif _wt == "combo":
                _w = QComboBox(); _w.addItems(_cfg)
                _w.currentTextChanged.connect(lambda *_: self._on_param_edit_1041())
            else:  # slider
                _w = QSlider(_Qt.Orientation.Horizontal)
                _w.setRange(_cfg[0], _cfg[1]); _w.setSingleStep(_cfg[2]); _w.setMinimumWidth(120)
                _lbl = QLabel("0"); _cell.addWidget(_lbl)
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
        _mgl, _mcnt = _groups['Model and Runtime']
        _ccell = QHBoxLayout(); _ccell.addWidget(QLabel('compact at'))
        self.compaction_limit_pct = QSlider(_Qt.Orientation.Horizontal)
        self.compaction_limit_pct.setRange(50, 95)
        self.compaction_limit_pct.setSingleStep(5)
        self.compaction_limit_pct.setMinimumWidth(120)
        self.compaction_limit_pct.setToolTip('Compact the chat once the context reaches this share of n_ctx.<br>'
                                             'Unset, the engine compacts at the window less its reserve, at most 85%.')
        self.compaction_limit_lbl = QLabel()

        def _show_compaction_limit():
            pct = int(self.app_config.settings.get('compaction_limit_pct') or 0)
            _nw = self._p1041.get('n_ctx')
            n = int(_nw[1].value()) if _nw else 8192
            tok = compaction_trigger(n, pct)
            self.compaction_limit_lbl.setText(
                f"{(str(pct) + '%') if pct else 'default'} \u00b7 {tok / 1000:.1f}k of {n / 1000:.1f}k")

        def _compaction_pct_moved(v):
            self.app_config.settings['compaction_limit_pct'] = int(v)
            self.app_config.save()
            _show_compaction_limit()
        self.compaction_limit_pct.setValue(int(self.app_config.settings.get('compaction_limit_pct') or 85))
        self.compaction_limit_pct.valueChanged.connect(_compaction_pct_moved)
        if 'n_ctx' in self._p1041:
            self._p1041['n_ctx'][1].valueChanged.connect(lambda *_: _show_compaction_limit())
        _ccell.addWidget(self.compaction_limit_pct); _ccell.addWidget(self.compaction_limit_lbl); _ccell.addStretch(1)
        _r, _c = divmod(_mcnt[0], 3); _mcnt[0] += 1
        _mgl.addLayout(_ccell, _r, _c)
        _show_compaction_limit()
        # 1043: template dropdown + strip-thinking into the Reasoning group
        _rgl, _rcnt = _groups['Reasoning']
        _tdir = Path.home() / '.config/craftwerk/models/templates'
        _tdir.mkdir(parents=True, exist_ok=True)
        _tcell = QHBoxLayout(); _tcell.addWidget(QLabel('template'))
        self.tpl_combo_1043 = QComboBox()
        self.tpl_combo_1043.addItem('(model default)')
        for _f in sorted(_tdir.glob('*.jinja')): self.tpl_combo_1043.addItem(_f.name)
        def _tpl_changed(txt):
            if getattr(self, '_p1041_loading', False): return
            vals = self._param_values_1041()
            if txt != '(model default)': vals['chat_template_file'] = str(_tdir / txt)
            edited = _mo.save_override(self._combo_base_name_1041(), vals)
            self._mark_edited_1041(edited)
            self.on_model_changed(self._combo_base_name_1041())
        self.tpl_combo_1043.currentTextChanged.connect(_tpl_changed)
        _tcell.addWidget(self.tpl_combo_1043); _tcell.addStretch(1)
        _r, _c = divmod(_rcnt[0], 3); _rcnt[0] += 1
        _rgl.addLayout(_tcell, _r, _c)
        # 1045: reasoning-preserve flag checkbox (bare template flag via flags_off)
        _pcell = QHBoxLayout(); _pcell.addWidget(QLabel('reasoning preserve'))
        cb_rp = QCheckBox()
        cb_rp.setToolTip('llama-server --reasoning-preserve.<br>OFF is required for strip-thinking to fully work (server restart needed).')
        def _rp_state():
            return '--reasoning-preserve' not in (_mo.load_override(self._combo_base_name_1041()).get('flags_off') or [])
        cb_rp.setChecked(_rp_state())
        def _rp_toggled(v):
            if getattr(self, '_p1041_loading', False): return
            name = self._combo_base_name_1041()
            o = _mo.load_override(name); fo = set(o.get('flags_off') or [])
            (fo.discard if v else fo.add)('--reasoning-preserve')
            vals = self._param_values_1041(); vals['flags_off'] = fo
            self._mark_edited_1041(_mo.save_override(name, vals) or bool(fo))
            self.on_model_changed(name)
        cb_rp.toggled.connect(_rp_toggled)
        _pcell.addWidget(cb_rp); _pcell.addStretch(1)
        _r, _c = divmod(_rcnt[0], 3); _rcnt[0] += 1
        _rgl.addLayout(_pcell, _r, _c)
        _scell = QHBoxLayout(); _scell.addWidget(QLabel('strip thinking from prompt'))
        cb_strip = QCheckBox()
        cb_strip.setToolTip('Prior-turn thinking is never sent back to the server.<br>'
                            'Flipping mid-session reprocesses the prefix ONCE.')
        from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT
        cb_strip.setChecked(bool(self.app_config.settings.get('strip_thinking_from_history', STRIP_THINKING_DEFAULT)))
        def _strip_toggled_1045(v):
            self.app_config.settings.update({'strip_thinking_from_history': v})
            self.app_config.save()
            _ac = getattr(self.window(), "agent_controller", None)
            if _ac is not None:
                _ac.refresh_thinking_label()
            try:  # 1066: live push - containers re-render without restart/send
                _pg = self.window().chat_panel.web_view.page()  # 1066b: settings reaches top-level via QWidget.window()
                _pg.runJavaScript(f"if (window.setStripThinking) window.setStripThinking({str(bool(v)).lower()});")
            except Exception:
                pass
            if v and cb_rp.isChecked():
                from PySide6.QtWidgets import QMessageBox as _MB
                _MB.information(self, 'strip thinking',
                    'Full effect needs reasoning-preserve OFF + a server restart.\n'
                    'Flipping mid-session reprocesses the prefix once.')
        cb_strip.toggled.connect(_strip_toggled_1045)
        _scell.addWidget(cb_strip); _scell.addStretch(1)
        _r, _c = divmod(_rcnt[0], 3); _rcnt[0] += 1
        _rgl.addLayout(_scell, _r, _c)
        sec.addWidget(self._mini_fold_1044("Launch parameters", "launch_params", params_box))
        sec.addWidget(params_box)
        prev_box = QWidget()  # 1044: frameless, house fold
        prev_v = QVBoxLayout(prev_box); prev_v.setContentsMargins(15, 0, 5, 5)
        self.cmd_preview = QPlainTextEdit()

        self.cmd_preview.setReadOnly(True)
        self.cmd_preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.cmd_preview.setMinimumHeight(120)
        self.cmd_preview.setStyleSheet(f"font-family: 'DejaVu Sans Mono', monospace; background-color: {theme.BG}; color: {theme.HIGHLIGHT}; border: 1px solid {theme.HAIRLINE};")
        prev_v.addWidget(self.cmd_preview)
        sec.addWidget(self._mini_fold_1044("Command preview", "cmd_preview", prev_box))
        sec.addWidget(prev_box)
        from craftwerk.ui_qt.components.bench_section import BenchSection
        self.bench_section = BenchSection(self)
        sec.addWidget(self._mini_fold_1044("Measured on this machine", "bench", self.bench_section))
        sec.addWidget(self.bench_section)
        # patch434: drag handle to resize the preview vertically
        from PySide6.QtWidgets import QFrame
        _grip = QFrame(self.cmd_preview)   # patch436: lives ON the bottom border
        _grip.setFixedSize(64, 5)
        _grip.setCursor(Qt.CursorShape.SizeVerCursor)
        _grip.setStyleSheet(f'QFrame {{ background: {theme.HAIRLINE}; border-radius: 2px; }}QFrame:hover {{ background: {theme.LINK_ALT}; }}')
        _state = {"y": None, "h": None}

        def _gp(e):
            _state["y"] = e.globalPosition().y()
            _state["h"] = self.cmd_preview.height()

        def _gm(e):
            if _state["y"] is not None:
                _nh = int(_state["h"] + e.globalPosition().y() - _state["y"])
                self.cmd_preview.setFixedHeight(max(60, min(800, _nh)))
                self.app_config.settings["cmd_preview_height"] = self.cmd_preview.height()  # 1044
                self.app_config.save()

        def _gr(e):
            _state["y"] = None
        _grip.mousePressEvent = _gp
        _grip.mouseMoveEvent = _gm
        _grip.mouseReleaseEvent = _gr

        def _place_grip(_e=None, _orig=self.cmd_preview.resizeEvent):
            if _e is not None:
                _orig(_e)
            _grip.move((self.cmd_preview.width() - 64) // 2,
                       self.cmd_preview.height() - 5)
            _grip.raise_()
        self.cmd_preview.resizeEvent = _place_grip
        _place_grip()
        self._load_params_1041(self._combo_base_name_1041())
        self.on_model_changed(self.model_combo.currentText())

    def _get_active_yaml_path(self):
        from pathlib import Path
        models_dir = Path.home() / ".config" / "craftwerk" / "models"
        model_name = self.model_combo.currentText()
        if not model_name: return None
        for f in models_dir.glob("*.yaml"):
            try:
                import yaml
                data = yaml.safe_load(f.read_text())
                if data and data.get("model_name") == model_name: return f
            except Exception as e: swallowed(f"preset {f.name}", e)
        return None

    def _open_model_yaml(self):
        p = self._get_active_yaml_path()
        if p and hasattr(self.window(), 'workspace'):
            self.window().workspace.load_script(p)
            self.window().central_tabs.setCurrentWidget(self.window().workspace)

    def _save_as_model_yaml(self):
        p = self._get_active_yaml_path()
        if not p: return
        new_name, ok = QInputDialog.getText(self, "Save As", "New Model Name:")
        if ok and new_name:
            import yaml
            data = yaml.safe_load(p.read_text())
            data['model_name'] = new_name
            new_file = p.with_name(new_name.replace(" ", "_").lower() + ".yaml")
            new_file.write_text(yaml.dump(data), encoding="utf-8")
            self.model_combo.addItem(new_name)
            self.model_combo.setCurrentText(new_name)
            self.app_config.settings["llm_model"] = new_name
            self.app_config.save()


    def _ensure_models_watcher(self):  # patch777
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

    def _on_models_dir_changed(self, _path=None):  # patch777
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
        model_name = str(model_name).removesuffix(' *')  # 1042 marker-strip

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
                        if isinstance(v, (str, int, float)): cmd = cmd.replace(f"{{{k}}}", str(v))
                    for k, v in data.get("server_parameters", {}).items():
                        if isinstance(v, dict) and "default" in v: cmd = cmd.replace(f"{{{k}}}", str(v["default"]))
                    _toks = _re.split(r"\s+(?=-{1,2}[a-zA-Z])", cmd)
                    _head, _flags = _toks[0], [t.strip() for t in _toks[1:]]
                    _long = [t for t in _flags if len(t) > 40]
                    _short = [t for t in _flags if len(t) <= 40]
                    _w = max((len(t) for t in _short), default=0) + 2
                    _rows = [_short[i].ljust(_w) + (_short[i + 1] if i + 1 < len(_short) else "")
                             for i in range(0, len(_short), 2)]
                    cmd_text = "\n".join([_head] + _long + _rows)
                    break
            except Exception as e: swallowed("command preview", e)
        from craftwerk.ui_qt.shared import model_overrides as _mo1043
        cmd_text = _mo1043.render_command(model_name)  # 1043 merged view
        _toks = _re.split(r'\s+(?=-{1,2}[a-zA-Z])', cmd_text)
        _head = _toks[0] if _toks else cmd_text
        _long = [t for t in _toks[1:] if len(t) > 44]
        _short = [t for t in _toks[1:] if len(t) <= 44]
        _rows = ['%-44s %s' % (_short[j], _short[j+1] if j+1 < len(_short) else '')
                 for j in range(0, len(_short), 2)]
        cmd_text = '\n'.join([_head] + _long + _rows)
        self.cmd_preview.setPlainText(cmd_text)
        _n = cmd_text.count('\n') + 1  # 1043 auto-height (1044: manual size wins)
        _mh = self.app_config.settings.get("cmd_preview_height")
        self.cmd_preview.setFixedHeight(int(_mh) if _mh else min(620, _n * self.cmd_preview.fontMetrics().lineSpacing() + 24))
        if getattr(self, "bench_section", None) is not None:
            self.bench_section.refresh()

    def build_agent_section(self):
        sec = self.create_section("Agent")
        b_row = QHBoxLayout()
        b_row.addWidget(QLabel("Thinking budget:"))  # llama-server ends thinking after this many tokens
        self.bgt_lbl = QLabel()
        self.bgt_lbl.setStyleSheet(f'color: {theme.LINK_ALT}; font-weight: bold;')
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
        _agrid1043 = QGridLayout()  # 1043 2x2 sliders
        _agrid1043.addLayout(b_row, 0, 0); _agrid1043.addWidget(self.bgt_slider, 1, 0)
        c_row = QHBoxLayout()  # patch779
        c_row.addWidget(QLabel("Compaction keep-tail:"))
        self.cmp_lbl = QLabel()
        self.cmp_lbl.setStyleSheet(f'color: {theme.LINK_ALT}; font-weight: bold;')
        self.cmp_slider = QSlider(Qt.Orientation.Horizontal)
        _mctx = 96000  # patch780: scale max with active model n_ctx
        try:
            import yaml as _y780
            _md = Path.home() / ".config" / "craftwerk" / "models"
            _sel = self.app_config.settings.get("llm_model", "")
            for _f in _md.glob("*.yaml"):
                _d = _y780.safe_load(_f.read_text())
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
        _agrid1043.addLayout(c_row, 2, 0); _agrid1043.addWidget(self.cmp_slider, 3, 0)
        sec.addLayout(_agrid1043)

        grid = _agrid1043  # 1043: one grid, 2 cols
        lbl_read = QLabel("Max tokens per file:")
        lbl_read.setToolTip("Maximum characters the agent reads from a single file into context.<br>Larger files are truncated to this cap.<br>Shown in tokens beside the field — your per-file context budget.")
        self.read_lbl = QLabel(); self.read_lbl.setStyleSheet(f'color: {theme.LINK_ALT}; font-weight: bold;')
        spin_read = QSlider(Qt.Orientation.Horizontal)  # 1043 slider
        spin_read.setRange(1000, 125000); spin_read.setSingleStep(1000)
        from craftwerk.ui_qt.shared import read_cap as _read_cap
        self.read_auto_btn = QPushButton("auto")
        self.read_auto_btn.setToolTip("Clear the dial: read up to half the active model's context window.")
        self.read_slider = spin_read

        def _show_read():  # r-084: opening the panel shows the cap and writes nothing
            v = _read_cap.cap_tokens(self.app_config.settings)
            spin_read.blockSignals(True); spin_read.setValue(int(v)); spin_read.blockSignals(False)
            dial = self.app_config.settings.get("max_read_tokens")
            self.read_lbl.setText(f"{v:,} tok" if dial else f"auto · {v:,} tok")
            self.read_auto_btn.setVisible(bool(dial))

        def _upd_read(v):
            self.app_config.settings["max_read_tokens"] = v; self.app_config.save(); _show_read()

        def _auto_read():
            self.app_config.unset("max_read_tokens"); _show_read()
        spin_read.valueChanged.connect(_upd_read); self.read_auto_btn.clicked.connect(_auto_read); _show_read()
        _rr = QHBoxLayout(); _rr.addWidget(lbl_read); _rr.addWidget(self.read_lbl); _rr.addWidget(self.read_auto_btn)
        grid.addLayout(_rr, 0, 2); grid.addWidget(spin_read, 1, 2)

        lbl_tools = QLabel("Max Tools/Loop:")
        spin_tools = QSpinBox()
        spin_tools.setRange(1, 100); spin_tools.setFixedWidth(80)
        spin_tools.setValue(self.app_config.settings.get("agent_tool_call_limit", 25))
        spin_tools.valueChanged.connect(lambda v: [self.app_config.settings.update({"agent_tool_call_limit": v}), self.app_config.save()])
        # 1051 tools-spinner row: moved to the backup/docker row below

        lbl_conf = QLabel("Confirm Timeout (s):")
        self.conf_lbl = QLabel(); self.conf_lbl.setStyleSheet(f'color: {theme.LINK_ALT}; font-weight: bold;')
        spin_conf = QSlider(Qt.Orientation.Horizontal)  # 1043 slider
        spin_conf.setRange(30, 1200); spin_conf.setSingleStep(30)
        spin_conf.setValue(self.app_config.settings.get("confirmation_timeout", 300))
        def _upd_conf(v):
            self.conf_lbl.setText(f"{v} s")
            self.app_config.settings["confirmation_timeout"] = v; self.app_config.save()
        spin_conf.valueChanged.connect(_upd_conf)
        self.conf_lbl.setText(f"{spin_conf.value()} s")  # opening writes nothing
        _cr = QHBoxLayout(); _cr.addWidget(lbl_conf); _cr.addWidget(self.conf_lbl)
        grid.addLayout(_cr, 2, 2); grid.addWidget(spin_conf, 3, 2)

        cb_backup = QCheckBox("Backup before edit (SQLite)")
        cb_backup.setChecked(self.app_config.settings.get("agent_backup", True))
        cb_backup.toggled.connect(lambda v: [self.app_config.settings.update({"agent_backup": v}), self.app_config.save()])

        cb_docker = QCheckBox("Sandbox uses Docker")
        cb_docker.setChecked(self.app_config.settings.get("sandbox_use_docker", False))
        cb_docker.toggled.connect(lambda v: [self.app_config.settings.update({"sandbox_use_docker": v}), self.app_config.save()])

        _bd_row = QHBoxLayout()  # 1051 tools-spinner row: backup | docker | Max Tools/Loop
        _bd_row.addWidget(cb_backup)
        _bd_row.addStretch()
        _bd_row.addWidget(cb_docker)
        _bd_row.addStretch()
        _bd_row.addWidget(lbl_tools)
        _bd_row.addWidget(spin_tools)
        _bd_row.addStretch()
        sec.addLayout(_bd_row)

        # which files the agent may change in this project: jail_roots in .agentkern/agent.json, the user's choice
        from craftwerk.ui_qt.shared import write_scope as _ws
        _ws_row = QHBoxLayout()
        _ws_row.addWidget(QLabel("Agent may write:"))
        self.write_scope_editor = _ws.WriteScopeEditor()
        _ws_row.addWidget(self.write_scope_editor, 1)
        sec.addLayout(_ws_row)
        self.write_scope_status = QLabel("")
        self.write_scope_status.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 11px;')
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


        # Live Docker daemon status — polled when the section first opens
        # and after the user clicks 'Start daemon'.
        docker_row = QWidget()
        docker_row.setStyleSheet(f'background: {theme.BG_HEADER}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px;')
        dr_layout = QHBoxLayout(docker_row)
        dr_layout.setContentsMargins(4, 4, 4, 4)
        dr_layout.setSpacing(8)
        self._docker_status_lbl = QLabel("● Checking Docker…")
        self._docker_status_lbl.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 11px; padding: 4px 6px;')
        dr_layout.addWidget(self._docker_status_lbl, 1)

        def _btn(text, c1, c2):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {c1}; font-size: 11px; border: none; padding: 4px 8px; }} QPushButton:hover {{ color: {c2}; }}")
            return b

        self._docker_start_btn = _btn("▶ Start Daemon", theme.GOOD, theme.GOOD_HOVER)
        self._docker_stop_btn = _btn("⏹ Stop Daemon", theme.BAD, theme.BAD_HOVER)
        self._docker_build_btn = _btn("🔨 Build Image", theme.WARN, theme.WARN_HOVER)
        self._docker_remove_btn = _btn("🗑 Remove Image", theme.BAD, theme.BAD_HOVER)

        self._docker_build_btn.setToolTip("Builds the 'craftwerk-sandbox' docker image required for execution.\nRebuild this if project requirements change or you need fresh dependencies.")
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

        # K6(1002r): curation matrix - foldable, below docker. Presets + per-kind
        # {thinking, autonomy} + session grant + legend. _detect_preset re-selects a
        # preset when the grid matches it (revert an edit -> the preset returns).
        # The autonomy column gates the agent's tool for each kind (save_finding, evict_context, apply_supersede,
        # delete_turns); confirm asks in the approval queue. Distill is no tool call, so only its Thinking box acts.
        _KIND_ROWS = [
            ("save_finding", "Save finding",
             "The agent records a durable fact it learned. Additive and reversible - safe unattended."),
            ("distill", "Distill",
             "The agent compresses a stretch of old conversation into one dense summary, freeing context while keeping the knowledge. Reversible."),
            ("evict", "Evict",
             "The agent drops a bulky item (usually a large file it read) out of live context to reclaim space. Content stays recoverable."),
            ("supersede", "Supersede finding",
             "The agent replaces an older finding with a newer, better one. The old version is kept in history."),
            ("delete", "Delete turns",
             "The agent permanently removes turns from the database. Unrecoverable - the only destructive action, defaults to human-only."),
        ]
        _AUT = ["autonomous", "confirm", "suggest", "human-only"]
        _AUT_HELP = ("<b>autonomous</b>: the agent just does it.<br>"
                     "<b>confirm</b>: the agent asks you first, each time.<br>"
                     "<b>suggest</b>: the agent proposes it but never runs it.<br>"
                     "<b>human-only</b>: only you can do it; the agent never proposes it.")
        _PRESETS = {
            "Paranoid": {k: ("human-only", True) for k, _, _ in _KIND_ROWS},
            "Safe": {"save_finding": ("confirm", False), "distill": ("confirm", False),
                     "evict": ("confirm", True), "supersede": ("confirm", True), "delete": ("human-only", True)},
            "Balanced": {"save_finding": ("autonomous", False), "distill": ("autonomous", False),
                         "evict": ("confirm", False), "supersede": ("confirm", True), "delete": ("human-only", True)},
            "Smart": {"save_finding": ("autonomous", False), "distill": ("autonomous", False),
                      "evict": ("confirm", True), "supersede": ("confirm", True), "delete": ("human-only", True)},
            "Autonomous": {"save_finding": ("autonomous", False), "distill": ("autonomous", False),
                           "evict": ("autonomous", False), "supersede": ("autonomous", False), "delete": ("confirm", True)},
        }
        _BUILTIN = list(_PRESETS.keys())
        _DEF_AUT = {"save_finding": "autonomous", "distill": "autonomous",
                    "evict": "autonomous", "supersede": "confirm", "delete": "human-only"}

        # -- fold toggle --
        cur_btn = QPushButton("▼ Curation matrix")
        cur_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cur_btn.setStyleSheet(f'text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 13px; padding-top: 10px;')
        cur_btn.setCheckable(True); cur_btn.setChecked(True)
        _ck = "curation_matrix_subsection"
        if self.app_config and not self.app_config.settings.get("settings_collapsed", {}).get(_ck, True):
            from PySide6.QtCore import QTimer as _QTc
            _QTc.singleShot(0, lambda b=cur_btn: b.setChecked(False))
        def _save_cur_fold(v, _k=_ck):
            if self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(_k) != v: d[_k] = v; self.app_config.save()
        cur_btn.toggled.connect(_save_cur_fold)
        sec.addWidget(cur_btn)

        cur_container = QWidget()
        cur_v = QVBoxLayout(cur_container); cur_v.setContentsMargins(10, 0, 0, 0)

        # -- preset row --
        _pr_row = QHBoxLayout()
        _pr_row.addWidget(QLabel("Preset:"))
        self._cur_preset_dd = QComboBox()
        self._cur_preset_dd.setToolTip("A named set of autonomy + thinking values.<br>Editing a cell switches to 'Custom'; reverting to a preset's values re-selects it.")
        _pr_row.addWidget(self._cur_preset_dd, 1)
        def _txt_btn(t):
            b = QPushButton(t); b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f'QPushButton {{ background: transparent; border: none; color: {theme.EDITOR_FG}; font-size: 11px; padding: 4px 8px; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}')
            return b
        _btn_save = _txt_btn("save"); _btn_remove = _txt_btn("remove")
        _pr_row.addWidget(_btn_save); _pr_row.addWidget(_btn_remove)
        cur_v.addLayout(_pr_row)

        # -- session grant (honest label + spacing) --
        cur_v.addSpacing(10)
        cb_grant = QCheckBox("Let the agent act without asking (this session)")
        cb_grant.setToolTip("A scoped, logged relaxation for this session only. It relaxes confirm/human-only to autonomous, so the agent stops pausing for matrix approval.<br><br>It changes WHO authorizes (agent instead of you), never the mechanism - every action is still logged. Genuinely destructive actions (delete) keep their own per-call confirmation and are NOT silently armed by this.")
        cb_grant.setChecked(bool(self.app_config.settings.get("autonomy_grant", False)))
        cb_grant.toggled.connect(lambda v: [self.app_config.settings.update({"autonomy_grant": bool(v)}), self.app_config.save()])
        cur_v.addWidget(cb_grant)
        cur_v.addSpacing(10)

        # -- the grid --
        _cur_grid = QGridLayout(); _cur_grid.setSpacing(10)
        _h_dec = QLabel("Decision"); _h_dec.setStyleSheet("font-weight: bold;")
        _h_th = QLabel("Thinking"); _h_th.setStyleSheet("font-weight: bold;")
        _h_th.setToolTip("Let the model reason before it writes a Distill. Only Distill runs as a request "
                         "of its own; the other decisions are tool calls inside one reply. Costs latency.")
        _h_au = QLabel("Autonomy"); _h_au.setStyleSheet("font-weight: bold;"); _h_au.setToolTip(_AUT_HELP)
        _cur_grid.addWidget(_h_dec, 0, 0); _cur_grid.addWidget(_h_th, 0, 1); _cur_grid.addWidget(_h_au, 0, 2)
        _cur_matrix = dict(self.app_config.settings.get("curation_matrix", {}) or {})
        _cur_think = dict(self.app_config.settings.get("curation_thinking", {}) or {})
        self._cur_think_cbs = {}; self._cur_aut_dds = {}
        self._cur_applying = False
        for _ri, (_k, _label, _desc) in enumerate(_KIND_ROWS, start=1):
            _kl = QLabel(_label); _kl.setToolTip(_desc)
            _cb_t = QCheckBox(); _cb_t.setChecked(bool(_cur_think.get(_k, False)))
            def _mk_think(kind):
                def _h(v):
                    d = dict(self.app_config.settings.get("curation_thinking", {}) or {})
                    d[kind] = bool(v); self.app_config.settings["curation_thinking"] = d
                    self.app_config.save()
                    if not self._cur_applying: _detect_preset()
                return _h
            _cb_t.toggled.connect(_mk_think(_k))
            _dd = QComboBox(); _dd.addItems(_AUT); _dd.setToolTip(_AUT_HELP)
            _dd.setCurrentText(_cur_matrix.get(_k, _DEF_AUT.get(_k, "autonomous")))
            def _mk_aut(kind):
                def _h(txt):
                    d = dict(self.app_config.settings.get("curation_matrix", {}) or {})
                    d[kind] = txt; self.app_config.settings["curation_matrix"] = d
                    self.app_config.save()
                    if not self._cur_applying: _detect_preset()
                return _h
            _dd.currentTextChanged.connect(_mk_aut(_k))
            self._cur_think_cbs[_k] = _cb_t; self._cur_aut_dds[_k] = _dd
            if _k == "supersede":
                self._supersede_row = _dd  # gates apply_supersede (r-110)
            # only Distill runs as a request of its own; the other kinds are tool calls inside one reply
            _cb_t.setVisible(_k == "distill")
            _cur_grid.addWidget(_kl, _ri, 0); _cur_grid.addWidget(_cb_t, _ri, 1); _cur_grid.addWidget(_dd, _ri, 2)
        cur_v.addLayout(_cur_grid)

        # -- legend (foldable, small font) --
        _leg_btn = QPushButton("▶ What these mean")
        _leg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        _leg_btn.setStyleSheet(f'text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 11px; padding-top: 6px;')
        _leg_btn.setCheckable(True); _leg_btn.setChecked(False)
        _lk = "curation_legend_subsection"
        if self.app_config and self.app_config.settings.get("settings_collapsed", {}).get(_lk, False):
            from PySide6.QtCore import QTimer as _QTl
            _QTl.singleShot(0, lambda b=_leg_btn: b.setChecked(True))
        def _save_leg_fold(v, _k=_lk):
            if self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(_k) != v: d[_k] = v; self.app_config.save()
        _leg_btn.toggled.connect(_save_leg_fold)
        cur_v.addWidget(_leg_btn)
        _legend = QLabel("<br>".join(f"<b>{_lb}</b> - {_ds}" for _k, _lb, _ds in _KIND_ROWS))
        _legend.setWordWrap(True); _legend.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 10px; margin-top: 2px;')
        _leg_box = QWidget(); _leg_vv = QVBoxLayout(_leg_box); _leg_vv.setContentsMargins(10, 2, 0, 0); _leg_vv.addWidget(_legend)
        _leg_box.setVisible(False)
        cur_v.addWidget(_leg_box)
        _leg_btn.toggled.connect(lambda checked, w=_leg_box, b=_leg_btn:
            self._fold_guarded(w, checked, b, "What these mean"))

        sec.addWidget(cur_container)
        cur_btn.toggled.connect(lambda checked, w=cur_container, b=cur_btn:
            self._fold_guarded(w, checked, b, "Curation matrix"))

        # -- preset logic --
        def _user_presets():
            return dict(self.app_config.settings.get("curation_presets", {}) or {})
        def _reload_preset_dd(select=None):
            self._cur_preset_dd.blockSignals(True); self._cur_preset_dd.clear()
            self._cur_preset_dd.addItems(_BUILTIN + list(_user_presets().keys()) + ["Custom"])
            if select: self._cur_preset_dd.setCurrentText(select)
            self._cur_preset_dd.blockSignals(False)
        def _current_grid():
            return {k: (self._cur_aut_dds[k].currentText(), self._cur_think_cbs[k].isChecked())
                    for k, _, _ in _KIND_ROWS}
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
                if len(cur) == len(_spec) and all(
                        cur.get(_k) == (_v[0], bool(_v[1])) for _k, _v in _spec.items()):
                    match = _pn; break
            self.app_config.settings["curation_preset_selected"] = match
            self.app_config.save()
            self._cur_preset_dd.blockSignals(True)
            self._cur_preset_dd.setCurrentText(match)
            self._cur_preset_dd.blockSignals(False)
        def _on_preset_changed(name):
            if name == "Custom": return
            spec = _PRESETS.get(name) or _user_presets().get(name)
            if not spec: return
            _apply_preset(spec)
            self.app_config.settings["curation_preset_selected"] = name
            self.app_config.save()
            self._cur_preset_dd.blockSignals(True)
            self._cur_preset_dd.setCurrentText(name)
            self._cur_preset_dd.blockSignals(False)
        def _on_save():
            nm, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
            nm = (nm or "").strip()
            if not ok or not nm or nm in _BUILTIN: return
            d = _user_presets(); d[nm] = _current_grid()
            self.app_config.settings["curation_presets"] = d
            self.app_config.settings["curation_preset_selected"] = nm
            self.app_config.save(); _reload_preset_dd(select=nm)
        def _on_remove():
            nm = self._cur_preset_dd.currentText()
            if nm in _BUILTIN or nm == "Custom": return
            d = _user_presets(); d.pop(nm, None)
            self.app_config.settings["curation_presets"] = d
            self.app_config.save(); _reload_preset_dd(select="Custom")
        self._cur_preset_dd.currentTextChanged.connect(_on_preset_changed)
        _btn_save.clicked.connect(_on_save); _btn_remove.clicked.connect(_on_remove)
        _reload_preset_dd(select=self.app_config.settings.get("curation_preset_selected", "Balanced"))

    def build_shutdown_section(self):
        sec = self.create_section("App Shutdown Behavior")

        lbl = QLabel("When closing Craftwerk (via Quit or the X button):")
        lbl.setStyleSheet(f'color: {theme.FG_MUTE}; margin-bottom: 5px;')
        sec.addWidget(lbl)

        self.cb_kill_llm = QCheckBox("Shut down LLM Server on exit")
        # patch29b: default OFF so the server survives app restarts; the
        # box still lets you opt back into killing it on exit.
        self.cb_kill_llm.setChecked(self.app_config.settings.get("shutdown_kill_llm", False))
        self.cb_kill_llm.toggled.connect(lambda v: [self.app_config.settings.update({"shutdown_kill_llm": v}), self.app_config.save()])
        sec.addWidget(self.cb_kill_llm)

        self.cb_kill_svc = QCheckBox("Shut down Project Services (backend/frontend)")
        self.cb_kill_svc.setChecked(self.app_config.settings.get("shutdown_kill_services", True))
        self.cb_kill_svc.toggled.connect(lambda v: [self.app_config.settings.update({"shutdown_kill_services": v}), self.app_config.save()])
        sec.addWidget(self.cb_kill_svc)

        self.cb_kill_scripts = QCheckBox("Stop running Scripts")
        self.cb_kill_scripts.setChecked(self.app_config.settings.get("shutdown_kill_scripts", True))
        self.cb_kill_scripts.toggled.connect(lambda v: [self.app_config.settings.update({"shutdown_kill_scripts": v}), self.app_config.save()])
        sec.addWidget(self.cb_kill_scripts)

        note = QLabel("Note: If you choose not to shut them down, they will continue running in the background\n(though logs will no longer be captured). You may see a harmless 'QProcess Destroyed' warning.")
        note.setStyleSheet(f'color: {theme.FG_FAINT}; font-size: 10px; margin-top: 5px;')
        sec.addWidget(note)

    def build_debug_section(self):
        # [polish-r3-settings] cleaned debug section
        sec = self.create_section("Debug Tools")

        self._build_debug_channels_group(sec)

        row = QHBoxLayout()
        btn_reset = QPushButton("↺ Reset Warning Flags")
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset.setStyleSheet(
            f'QPushButton {{ background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; padding: 5px 10px; border-radius: 4px; font-size: 11px; }} QPushButton:hover  {{ background: {theme.BORDER_RAISED}; color: {theme.FG_BRIGHT}; }} QPushButton:pressed{{ background: {theme.EDITOR_BG}; padding-top: 6px; padding-bottom: 4px; }}'
        )
        def do_reset():
            self.app_config.settings["acked_warnings"] = []
            self.app_config.save()
            global_logs.append("System Log", "[SYSTEM] Warning flags reset by user.")
        btn_reset.clicked.connect(do_reset)
        row.addWidget(btn_reset)
        row.addStretch()
        sec.addLayout(row)

    def _refresh_docker_status(self):
        if not hasattr(self, "_docker_status_lbl"):
            return
        from craftwerk.ui_qt.shared.system_ops import check_docker_state
        check_docker_state(self._apply_docker_state)

    def _apply_docker_state(self, state):
        """Show one of 'missing', 'down', 'running' in the label and the buttons."""
        if state == "running":
            self._docker_status_lbl.setText("● Docker daemon is running")
            self._docker_status_lbl.setStyleSheet(f'color: {theme.GOOD}; font-size: 11px; padding: 4px 6px;')
            self._docker_start_btn.setVisible(False)
            self._docker_stop_btn.setVisible(True)
            self._docker_build_btn.setVisible(True)
            self._docker_remove_btn.setVisible(True)
        elif state == "down":
            self._docker_status_lbl.setText("● Docker is installed but the daemon is not running")
            self._docker_status_lbl.setStyleSheet(f'color: {theme.WARN}; font-size: 11px; padding: 4px 6px;')
            self._docker_start_btn.setVisible(True)
            self._docker_stop_btn.setVisible(False)
            self._docker_build_btn.setVisible(False)
            self._docker_remove_btn.setVisible(False)
        else:
            self._docker_status_lbl.setText("● Docker is not installed — agent will run on the host")
            self._docker_status_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 6px;')
            self._docker_start_btn.setVisible(False)
            self._docker_stop_btn.setVisible(False)
            self._docker_build_btn.setVisible(False)
            self._docker_remove_btn.setVisible(False)

    def _start_docker_daemon(self):
        """Start the daemon via pkexec (polkit graphical auth), off the GUI thread while the password is typed."""
        self._run_daemon_op("start")

    def _stop_docker_daemon(self):
        self._run_daemon_op("stop")

    def _run_daemon_op(self, action):
        from craftwerk.ui_qt.shared.system_ops import DAEMON_TIMEOUT_S, docker_daemon_argv, run_system_op
        self._docker_status_lbl.setText(f"● Asking to {action} the daemon…")
        run_system_op(docker_daemon_argv(action), DAEMON_TIMEOUT_S, lambda res: self._on_daemon_op(action, res))

    def _on_daemon_op(self, action, res):
        if res.ok:
            self._docker_status_lbl.setText(f"● Daemon {action} requested — refreshing…")
            QTimer.singleShot(1500, self._refresh_docker_status)
        else:
            self._docker_status_lbl.setText(f"● Failed to {action} daemon: {res.message()}")
            self._docker_status_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 6px;')

    def _build_docker_image(self):
        from craftwerk.ui_qt.shared import system_ops as so
        self._docker_build_btn.setText("Building...")
        self._docker_build_btn.setEnabled(False)
        so.run_system_op(so.docker_build_argv(), so.BUILD_TIMEOUT_S,
                         lambda res: so.show_op_result(self._docker_build_btn, res, "✓ Built", "🔨 Build Image"),
                         stdin=so.DOCKERFILE)

    def _remove_docker_image(self):
        from craftwerk.ui_qt.shared import system_ops as so
        self._docker_remove_btn.setText("Removing...")
        self._docker_remove_btn.setEnabled(False)
        so.run_system_op(so.docker_remove_argv(), so.REMOVE_TIMEOUT_S,
                         lambda res: so.show_op_result(self._docker_remove_btn, res, "✓ Removed", "🗑 Remove Image"))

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
                win.workspace.editor_monaco.page().runJavaScript(f"if(window.editor) window.editor.updateOptions({{minimap: {{enabled: {str(v).lower()}}}}});")
            if hasattr(win, "diff_panel") and hasattr(win.diff_panel, "editor"):
                win.diff_panel.editor.page().runJavaScript(f"if(window.editor) window.editor.updateOptions({{minimap: {{enabled: {str(v).lower()}}}}});")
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

    def build_gpu_section(self):
        sec = self.create_section("GPU")

        # Power-limit spinbox
        row = QHBoxLayout()
        row.addWidget(QLabel("Power limit (W):"))
        self.gpu_pl_spin = QSpinBox()
        self.gpu_pl_spin.setRange(50, 600)
        self.gpu_pl_spin.setSingleStep(10)
        self.gpu_pl_spin.setFixedWidth(80)
        self.gpu_pl_spin.setValue(int(self.app_config.settings.get("gpu_power_limit_w", 350)))
        self.gpu_pl_spin.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"gpu_power_limit_w": int(v)}),
                       self.app_config.save()]
        )
        row.addWidget(self.gpu_pl_spin)
        row.addStretch()
        sec.addLayout(row)

        # Fix fans on/off + target speed spinbox on one row
        self.gpu_cb_fans = QCheckBox("Fix fan speed (target %):")
        self.gpu_cb_fans.setChecked(bool(self.app_config.settings.get("gpu_fix_fans", True)))
        self.gpu_cb_fans.toggled.connect(
            lambda v: [self.app_config.settings.update({"gpu_fix_fans": bool(v)}),
                       self.app_config.save()]
        )
        fan_row = QHBoxLayout()
        fan_row.addWidget(self.gpu_cb_fans)
        self.gpu_fan_spin = QSpinBox()
        self.gpu_fan_spin.setRange(0, 100)
        self.gpu_fan_spin.setSingleStep(1)
        self.gpu_fan_spin.setFixedWidth(60)
        self.gpu_fan_spin.setSuffix(" %")
        self.gpu_fan_spin.setValue(int(self.app_config.settings.get("gpu_fan_speed_pct", 33)))
        self.gpu_fan_spin.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"gpu_fan_speed_pct": int(v)}),
                       self.app_config.save()]
        )
        fan_row.addWidget(self.gpu_fan_spin)
        fan_row.addStretch()
        sec.addLayout(fan_row)

        # Apply-on-startup checkbox
        self.gpu_cb_startup = QCheckBox("Apply on startup")
        self.gpu_cb_startup.setToolTip(
            "Equivalent to passing -gpulimit on the command line. "
            "Applies BOTH the power limit and the fan speed. "
            "If the current power limit already matches, no password is asked.")
        self.gpu_cb_startup.setChecked(bool(self.app_config.settings.get("gpu_apply_on_startup", False)))
        self.gpu_cb_startup.toggled.connect(
            lambda v: [self.app_config.settings.update({"gpu_apply_on_startup": bool(v)}),
                       self.app_config.save()]
        )
        sec.addWidget(self.gpu_cb_startup)

        # Current state readout + Apply button
        state_row = QHBoxLayout()
        self.gpu_state_lbl = QLabel("● Querying…")
        self.gpu_state_lbl.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 11px; padding: 4px 0;')
        state_row.addWidget(self.gpu_state_lbl, 1)

        self.gpu_apply_btn = QPushButton("Apply now")
        self.gpu_apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gpu_apply_btn.setStyleSheet(
            f'QPushButton {{ background: transparent; border: none; font-size: 11px; padding: 2px 8px; color: {theme.LINK_ALT}; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }} QPushButton:pressed {{ color: {theme.LINK_PRESSED}; }} QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}'
        )
        self.gpu_apply_btn.clicked.connect(self._on_gpu_apply_clicked)
        state_row.addWidget(self.gpu_apply_btn)
        sec.addLayout(state_row)

        # Connect the apply-result Signal exactly once. No pre-disconnect:
        # the panel is built once per session, and disconnecting a never-
        # connected signal throws a runtime warning in PySide6.
        self._gpu_apply_result.connect(self._on_gpu_apply_result)

        from PySide6.QtCore import QTimer
        QTimer.singleShot(400, self._refresh_gpu_state)
        # Re-query fan speed every 5s so the readout doesn't lie if the
        # driver/BIOS pulls the fans away from our target.
        self._gpu_state_timer = QTimer(self)
        self._gpu_state_timer.timeout.connect(self._refresh_gpu_state)
        self._gpu_state_timer.start(5000)

    def _refresh_gpu_state(self):
        try:
            from craftwerk.main import _read_current_gpu_state
            state = _read_current_gpu_state()
            # _read_current_gpu_state may return either a 2-tuple (legacy)
            # or a dict (new). Handle both for in-place upgrade safety.
            if isinstance(state, dict):
                cur_power = state.get("power_w")
                cur_fan   = state.get("fan_pct")
            else:
                cur_power = state[0] if state else None
                cur_fan = None

            if cur_power is None:
                self.gpu_state_lbl.setText("● nvidia-smi not available")
                self.gpu_state_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 0;')
                self.gpu_apply_btn.setEnabled(False)
                return

            want_power = int(self.app_config.settings.get("gpu_power_limit_w", 350))
            want_fan   = int(self.app_config.settings.get("gpu_fan_speed_pct", 33))
            fans_on    = bool(self.app_config.settings.get("gpu_fix_fans", True))

            parts = []
            # Power
            if cur_power == want_power:
                parts.append(f"power {cur_power}W ✓")
                color_ok = True
            else:
                parts.append(f"power {cur_power}W (target {want_power}W)")
                color_ok = False
            # Fan
            if cur_fan is not None:
                if fans_on and cur_fan == want_fan:
                    parts.append(f"fan {cur_fan}% ✓")
                elif fans_on:
                    parts.append(f"fan {cur_fan}% (target {want_fan}%)")
                    color_ok = False
                else:
                    parts.append(f"fan {cur_fan}%")
            self.gpu_state_lbl.setText("● " + " · ".join(parts))
            self.gpu_state_lbl.setStyleSheet(
                f"color: {theme.GOOD if color_ok else theme.WARN}; "
                "font-size: 11px; padding: 4px 0;")
            self.gpu_apply_btn.setEnabled(True)
        except Exception as e:
            self.gpu_state_lbl.setText(f"● state query failed: {e}")
            self.gpu_state_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 0;')

    def _on_gpu_apply_clicked(self):
        """Run the GPU apply in a background thread and emit a Signal when
        done. The signal handler runs on the main thread (Qt marshals
        cross-thread automatically), which is what we need to safely touch
        the QLabel + QPushButton.

        The previous version used QTimer.singleShot from inside the worker
        thread, which silently fails because Python threads have no Qt
        event loop. That's why the button got "stuck on Applying…"."""
        from craftwerk.main import _apply_gpu_limit
        power = int(self.gpu_pl_spin.value())
        fans  = bool(self.gpu_cb_fans.isChecked())
        fan_pct = int(self.gpu_fan_spin.value())

        self.gpu_apply_btn.setEnabled(False)
        self.gpu_state_lbl.setText("● Applying…")
        self.gpu_state_lbl.setStyleSheet(f'color: {theme.WARN}; font-size: 11px; padding: 4px 0;')

        import threading
        def task():
            ok, msg = _apply_gpu_limit(power_watts=power, fix_fans=fans,
                                        fan_speed_pct=fan_pct, force=True)
            # Emit the Signal — marshals to the main thread automatically.
            self._gpu_apply_result.emit(bool(ok), str(msg))
        threading.Thread(target=task, daemon=True).start()
    def _on_gpu_apply_result(self, ok: bool, msg: str):
        """Signal handler — runs on the main thread. Safe to touch widgets."""
        from PySide6.QtCore import QTimer
        if ok:
            self.gpu_state_lbl.setText(f"● {msg}")
            self.gpu_state_lbl.setStyleSheet(f'color: {theme.GOOD}; font-size: 11px; padding: 4px 0;')
        else:
            self.gpu_state_lbl.setText(f"● {msg}")
            self.gpu_state_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 0;')
        self.gpu_apply_btn.setEnabled(True)
        QTimer.singleShot(1200, self._refresh_gpu_state)

    # --- 1041: params <-> override plumbing (live/last block only) ---
    def _param_values_1041(self):
        out = {}
        for k, (wt, w) in getattr(self, "_p1041", {}).items():
            if wt == "flag": out[k] = "on" if w.isChecked() else "off"
            elif wt == "combo": out[k] = w.currentText()
            elif wt == "dspin": out[k] = round(w.value(), 4)
            else: out[k] = w.value()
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
                if v is None: continue
                try:
                    if wt == "flag": w.setChecked(str(v).lower() in ("on", "1", "true"))
                    elif wt == "combo": w.setCurrentText(str(v))
                    elif wt == "dspin": w.setValue(float(v))
                    else: w.setValue(int(float(v)))
                except Exception: pass
        finally:
            self._p1041_loading = False
        self._mark_edited_1041(_mo.has_override(model_name))
        if getattr(self, "bench_section", None) is not None:  # the preview compares the values just loaded
            self.bench_section.refresh()

    def _on_param_edit_1041(self):
        if getattr(self, "_p1041_loading", False): return
        from craftwerk.ui_qt.shared import model_overrides as _mo
        name = self._combo_base_name_1041()
        edited = _mo.save_override(name, self._param_values_1041())
        self._mark_edited_1041(edited)   # matrix mechanic: back-at-base -> marker gone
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
        self._mark_edited_1041(_mo.save_override(
            self._combo_base_name_1041(), self._param_values_1041()))

    def _restore_preset_1041(self):
        from craftwerk.ui_qt.shared import model_overrides as _mo
        name = self._combo_base_name_1041()
        _mo.clear_override(name)
        self._load_params_1041(name)     # marker auto-clears (has_override False)
        self.on_model_changed(self._combo_base_name_1041())

    def _delete_preset_1041(self):
        from PySide6.QtWidgets import QMessageBox
        from craftwerk.ui_qt.shared import model_overrides as _mo
        name = self._combo_base_name_1041()
        if QMessageBox.question(self, "Delete preset",
                f"Delete preset '{name}'? This removes the YAML file.") != QMessageBox.StandardButton.Yes:
            return
        _mo.delete_preset(name)
        self.model_combo.removeItem(self.model_combo.currentIndex())

    def _fold_guarded(self, container, checked, btn, title, key=None):
        """Open or close one fold, painting held off until its relayout lands; key saves it in settings_collapsed.

        patch439/443: the layout completes through a POSTED LayoutRequest, so a synchronous re-enable painted children
        at squeezed intermediate geometry; singleShot(0) runs after the posted events and is the fence."""
        top = self.window() or self
        top.setUpdatesEnabled(False)
        try:
            container.setVisible(checked)
            btn.setText(("▼ " if checked else "▶ ") + title)
            if key is not None and self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(key) != checked:
                    d[key] = checked
                    self.app_config.save()
        finally:
            QTimer.singleShot(0, lambda t=top: (t.setUpdatesEnabled(True), t.update()))

    def _mini_fold_1044(self, title, key, content, default=True):
        """house ▶/▼ fold (create_section style, no frame), state in settings_collapsed."""
        btn = QPushButton()
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f'text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 12px; padding: 4px 0;')
        btn.setCheckable(True)
        _c = self.app_config.settings.get("settings_collapsed", {}) if self.app_config else {}
        _open = bool(_c.get(key, default)) if isinstance(_c, dict) else default
        btn.setChecked(_open); content.setVisible(_open)
        btn.setText(("▼ " if _open else "▶ ") + title)
        def _t(checked, w=content, b=btn, t=title, k=key):
            self._fold_guarded(w, checked, b, t, key=k)
        btn.toggled.connect(_t)
        return btn

