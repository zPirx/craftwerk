"""Logs panel — multi-pane scrolling log viewer.

Extracted from components/__init__.py in patch 11.
"""

from PySide6.QtCore import Qt, Slot, Signal, QTimer
from qtflex import FloorCap
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QComboBox, QCheckBox, QLabel,
    QPlainTextEdit, QSplitter, QToolButton, QMenu, QApplication, QSizePolicy,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme

LOG_BUCKETS = [
    # (key, label, regex matched against line; first match wins)
    ("status",  "Status",     r"\[STATUS\]"),
    ("tools",   "Tools",      r"\[TOOL [A-Z]+\]"),
    ("agent",   "Agent",      r"\[(AGENT|ARCHITECT)( [A-Z]+)?\]"),
    ("js",      "JS Console", r"\[(Monaco JS|Chat UI JS)"),
    ("system",  "System",     r"\[(SYSTEM|SETTINGS|CHAT|CLIPBOARD|CONTEXT)\]"),
    ("errors",  "Errors",     r"\[(ERROR|WARNING)\]|Traceback|Uncaught exception"),
    ("other",   "Other",      r".*"),  # catch-all
]


MAX_VIEW_LINES = 20000


class DynamicLogPane(FloorCap, QWidget):
    # WHY: pane header minHint blocks the internal splitter drag (744 twin, patch770)
    FLOOR_W = 60

    close_requested = Signal(QWidget)
    def __init__(self, initial_log="System Log", app_config=None):
        super().__init__()
        self._app_config = app_config
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)

        hdr = QHBoxLayout()
        hdr.setSpacing(4)  # patch599
        self.combo = QComboBox()
        self.combo.addItems(global_logs.buffers.keys())
        self.combo.setCurrentText(initial_log)
        self.combo.currentTextChanged.connect(self.switch)

        # Filter button with a checkable-popup menu. Only visible when the
        # active log source is 'System Log' (other panes are single-stream).
        self.filter_btn = QToolButton()
        self.filter_btn.setText("filters ▾")
        self.filter_btn.setToolTip("Filter visible buckets (System Log only)")
        self.filter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.filter_btn.setStyleSheet(
            f'QToolButton {{ background: transparent; color: {theme.FG_MUTE}; font-size: 11px; border: none; padding: 2px 6px; }} QToolButton:hover {{ color: {theme.LINK_ALT}; }} QToolButton::menu-indicator {{ image: none; width: 0; }}'
        )
        self.filter_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._filter_menu = QMenu(self.filter_btn)
        self._filter_menu.setStyleSheet(
            f'QMenu {{ background: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; }}QMenu::item {{ padding: 4px 18px 4px 8px; }}QMenu::item:selected {{ background: {theme.HAIRLINE}; }}'
        )
        self._filter_actions = {}
        for key, label, _ in LOG_BUCKETS:
            act = self._filter_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(True)  # default: everything visible
            act.toggled.connect(self._on_filter_toggled)
            self._filter_actions[key] = act
        self.filter_btn.setMenu(self._filter_menu)
        self._enabled_buckets = {k for k in self._filter_actions.keys()}

        self.copy_btn = QPushButton("copy")
        self.copy_btn.setToolTip("Copy this terminal's contents to clipboard")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setStyleSheet(
            f'QPushButton {{ background: transparent; border: none; color: {theme.LINK_ALT}; font-weight: bold; font-size: 11px; padding: 2px 6px; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }}'
        )
        self.copy_btn.clicked.connect(self._copy_to_clipboard)
        self.clear_btn = QPushButton("clear")
        self.clear_btn.setToolTip("Empty this log - its buffer and every view of it")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setStyleSheet(self.copy_btn.styleSheet())
        self.clear_btn.clicked.connect(self._clear_current)
        self.autocopy_cb = QCheckBox("auto copy")
        self.autocopy_cb.setToolTip("Auto-copy each execution's output to the clipboard.")
        self.autocopy_cb.setStyleSheet(f'QCheckBox {{ color: {theme.FG_MUTE}; font-size: 11px; spacing: 4px; }} QCheckBox:hover {{ color: {theme.LINK_ALT}; }}')
        self._auto_copy_enabled = bool(self._app_config.settings.get("exec_auto_copy", False)) if self._app_config else False
        self.autocopy_cb.setChecked(self._auto_copy_enabled)
        self.autocopy_cb.setVisible(False)
        self.autocopy_cb.toggled.connect(self._set_auto_copy)
        from PySide6.QtWidgets import QLabel as _QLabel
        # patch595: copy_led removed
        from PySide6.QtCore import QTimer as _QTimer
        self._led_timer = _QTimer(self)
        self._led_timer.setSingleShot(True)
        self._led_timer.timeout.connect(
            lambda: None)  # patch595: copy_led removed

        self.close_btn = QPushButton("✕")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet(
            f'QPushButton {{ background: transparent; border: none; color: {theme.FG_MUTE}; font-size: 13px; padding: 2px 6px; }} QPushButton:hover {{ color: {theme.BAD}; }}'
        )
        self.close_btn.clicked.connect(lambda: self.close_requested.emit(self))

        # patch430: server-log source indicator, LLM channel only
        self.src_lbl = _QLabel("")
        self.src_lbl.setVisible(False)

        def _update_src_lbl(*_a):
            try:
                on_llm = self.combo.currentText() == "LLM Server Log"
            except RuntimeError:
                # patch431: pane closed - the llm_manager singleton outlives
                # it; sever the stale connection and bail.
                try:
                    from craftwerk.ui_qt.shared import llm_manager as _lmx
                    _lmx.status_changed.disconnect(self._update_src_lbl)
                except Exception:
                    pass
                return
            self.src_lbl.setVisible(on_llm)
            if not on_llm:
                return
            try:
                from craftwerk.ui_qt.shared import llm_manager as _lm
                _st = _lm.tail_source_state()
            except Exception:
                _st = "none"
            _txt = {"live": "live stream", "file": "streaming from log file",
                    "none": "no log source yet"}[_st]
            _col = {"live": theme.GOOD, "file": theme.LINK_ALT, "none": theme.FG_FAINT}[_st]
            self.src_lbl.setText(_txt)
            self.src_lbl.setStyleSheet(f"color: {_col}; font-size: 9px; padding: 0 4px;")
        self._update_src_lbl = _update_src_lbl

        hdr.addWidget(self.combo)
        hdr.addWidget(self.src_lbl)
        # --- patch594: Execution Output pager + terminal LED (591 withdrawn redo) ---
        self.term_led = QLabel("\u25cf")
        self.term_led.setToolTip("terminal: green = idle, red = running")
        self.term_led.setStyleSheet(f'color: {theme.GOOD}; font-size: 12px; padding: 0 4px;')
        self.pager_prev = QPushButton("\u2039")
        self.pager_next = QPushButton("\u203a")
        self.pager_lbl = QLabel("live")
        self.pager_lbl.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 10px; padding: 0 2px;')
        for _b in (self.pager_prev, self.pager_next):
            _b.setFixedSize(20, 18)  # patch599
            _b.setStyleSheet(f'QPushButton {{ background: {theme.BG_RAISED}; color: {theme.FG_MUTE}; border: none; padding: 0px; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}')
        self._pager_idx = None  # None = live tail; int = history position
        self.pager_prev.clicked.connect(lambda: self._pager_nav(-1))
        self.pager_next.clicked.connect(lambda: self._pager_nav(+1))
        hdr.addSpacing(8)  # patch597
        from PySide6.QtCore import Qt as _Qt599
        for _w in (self.pager_prev, self.pager_lbl, self.pager_next, self.term_led):
            hdr.addWidget(_w, 0, _Qt599.AlignmentFlag.AlignVCenter)  # patch599
        def _pager_vis():
            _on = self.combo.currentText() == "Execution Output"
            for _w in (self.term_led, self.pager_prev, self.pager_lbl, self.pager_next):
                _w.setVisible(_on)
        self._pager_vis = _pager_vis
        self.combo.currentTextChanged.connect(lambda _t: self._pager_vis())
        self.combo.currentTextChanged.connect(self._update_src_lbl)
        try:
            from craftwerk.ui_qt.shared import llm_manager as _lm0
            _lm0.status_changed.connect(self._update_src_lbl)
        except Exception:
            pass
        self._update_src_lbl()
        hdr.addWidget(self.filter_btn)
        hdr.addStretch()
        hdr.addWidget(self.autocopy_cb)
        hdr.addWidget(self.clear_btn)
        hdr.addWidget(self.copy_btn)
        hdr.addWidget(self.close_btn)
        layout.addLayout(hdr)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(MAX_VIEW_LINES)  # the view drops its oldest lines past the cap
        self.text.setProperty("no_wheel_delay", True)  # [polish-r3-wheel-marks]
        self.text.setStyleSheet(f"font-family: 'DejaVu Sans Mono', monospace; background: {theme.BG};")
        self.text.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.text.customContextMenuRequested.connect(self._show_text_menu)
        self._auto_clear_enabled = True
        from PySide6.QtCore import QTimer
        self._autocopy_timer = QTimer(self)
        self._autocopy_timer.setSingleShot(True)
        self._autocopy_timer.timeout.connect(self._auto_copy_fire)
        layout.addWidget(self.text)

        global_logs.log_updated.connect(self.on_log)
        self.switch(initial_log)
        self._pager_vis()  # patch594: initial visibility

    # --- patch594: pager mechanics (replay = direct text write, NEVER global_logs) ---
    def _term(self):
        try:
            from craftwerk.ui_qt.components import terminal as _t
            return _t._active_terminal
        except Exception:
            return None

    def _pager_nav(self, step):
        t = self._term()
        hist = getattr(t, "_history_ring", None) if t else None
        if not hist:
            return
        cur = len(hist) - 1 if self._pager_idx is None else self._pager_idx
        nxt = cur + step
        if nxt >= len(hist):          # stepped past newest -> back to live
            self._pager_idx = None
            self.pager_lbl.setText("live")
            self.switch("Execution Output")   # re-render the live buffer
            return
        if nxt < 0:
            return
        self._pager_idx = nxt
        e = hist[nxt]
        self.pager_lbl.setText(f"{nxt + 1}/{len(hist)}")
        self.text.setPlainText(
            f"\u2039history {nxt + 1}/{len(hist)}\u203a $ {e['cmd']}\n{e['output']}\n[exit {e['rc']}]")

    def _pager_term_state(self, state):
        # patch596: hist: events carry pager info, NOT run state - skip color
        if state.startswith("hist:"):
            if self._pager_idx is None:
                t = self._term()
                n = len(getattr(t, "_history_ring", []) or []) if t else 0
                self.pager_lbl.setText(f"live ({n})" if n else "live")
            return
        col = {"busy": theme.BAD, "long": theme.WARN}.get(state, theme.GOOD)
        self.term_led.setStyleSheet(f"color: {col}; font-size: 12px; padding: 0 4px;")
        if state == "busy" and self._pager_idx is not None:
            self._pager_idx = None      # new command -> snap back to live
        # 594b: label always reflects reality (live + current ring size)
        if self._pager_idx is None:
            t = self._term()
            n = len(getattr(t, "_history_ring", []) or []) if t else 0
            self.pager_lbl.setText(f"live ({n})" if n else "live")


    def _clear_current(self):
        """Empty the shown log's buffer and this view."""
        global_logs.clear(self.combo.currentText())
        self.text.clear()

    def _copy_to_clipboard(self):
        """Copy the full text of the current pane to the system clipboard."""
        text = self.text.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self._flash_led()
            log_name = self.combo.currentText()
            lines = text.count("\n")
            global_logs.append("System Log",
                f"[CLIPBOARD] Copied '{log_name}' ({lines} lines, {len(text):,} chars).")

    def _set_auto_copy(self, v):
        v = bool(v)
        self._auto_copy_enabled = v
        try:
            if self.autocopy_cb.isChecked() != v:
                self.autocopy_cb.blockSignals(True)
                self.autocopy_cb.setChecked(v)
                self.autocopy_cb.blockSignals(False)
        except Exception:
            pass
        try:
            if self._app_config:
                self._app_config.settings["exec_auto_copy"] = v
                self._app_config.save()
        except Exception:
            pass

    def _flash_led(self):
        try:
            pass  # patch595: copy_led removed
            self._led_timer.start(200)
        except Exception:
            pass

    def _auto_copy_fire(self):
        if not getattr(self, "_auto_copy_enabled", False):
            return
        text = self.text.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self._flash_led()
            global_logs.append("System Log",
                f"[CLIPBOARD] Auto-copied execution output ({len(text):,} chars).")

    def _show_text_menu(self, pos):
        menu = self.text.createStandardContextMenu(pos)
        if self.combo.currentText() == "Execution Output":
            menu.addSeparator()
            act = menu.addAction("Auto Clear on new execution")
            act.setCheckable(True)
            act.setChecked(getattr(self, "_auto_clear_enabled", True))
            act.toggled.connect(lambda v: setattr(self, "_auto_clear_enabled", v))

            actc = menu.addAction("Auto copy to clipboard")
            actc.setCheckable(True)
            actc.setChecked(getattr(self, "_auto_copy_enabled", False))
            actc.toggled.connect(self._set_auto_copy)
            
            try:
                app_cfg = self._app_config
                act2 = menu.addAction("Echo input commands")
                act2.setCheckable(True)
                act2.setChecked(app_cfg.settings.get("echo_terminal_commands", False))
                act2.toggled.connect(lambda v: [app_cfg.settings.update({"echo_terminal_commands": v}), app_cfg.save()])
            except Exception:
                pass
        menu.exec(self.text.mapToGlobal(pos))
    @Slot(str)
    @Slot(str)
    def switch(self, name):
        # Filter UI is only meaningful for the multi-source System Log.
        self.filter_btn.setVisible(name == "System Log")
        _is_exec = (name == "Execution Output")
        self.autocopy_cb.setVisible(_is_exec)
        if _is_exec:
            try:
                _pref = bool(self._app_config.settings.get("exec_auto_copy", False)) if self._app_config else self._auto_copy_enabled
                if _pref != self._auto_copy_enabled:
                    self._auto_copy_enabled = _pref
                    self.autocopy_cb.blockSignals(True)
                    self.autocopy_cb.setChecked(_pref)
                    self.autocopy_cb.blockSignals(False)
            except Exception:
                pass
        raw = global_logs.buffers.get(name, "")
        if _is_exec:
            # a pane not showing Execution Output when a command started kept the whole buffer: show what
            # live clearing would have left, and never the raw marker
            _mk = "\fSTART_EXECUTION\f"
            if getattr(self, "_auto_clear_enabled", True):
                raw = raw.rsplit(_mk, 1)[-1].lstrip("\n")
            raw = raw.replace(_mk, "\n" + "\u2500" * 24 + "\n")
        self.text.setPlainText(self._filter_text(raw))
        # Move both the cursor AND the scrollbar to the end. Setting only
        # the scrollbar leaves the cursor at position 0, which means the
        # next appendPlainText() refuses to autoscroll. The cursor move is
        # what arms autoscroll for future lines.
        cur = self.text.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        self.text.setTextCursor(cur)
        sb = self.text.verticalScrollBar()
        sb.setValue(sb.maximum())

    @Slot(str, str)
    @Slot(str, str)
    def on_log(self, name, txt):
        # patch594: __term_state__ mirror (591d seam) drives the header LED
        if name == "__term_state__":
            try:
                # patch597: buffers are STRINGS (one growing blob), not lists -
                # st[-1] read a single char; parse the last LINE instead.
                buf = global_logs.buffers.get("__term_state__", "")
                lines = buf.strip().splitlines()
                self._pager_term_state(lines[-1] if lines else "idle")
            except Exception:
                pass
            return
        if name == "Execution Output" and self._pager_idx is not None:
            return  # browsing history: do not clobber with live stream
        if txt == "\fSTART_EXECUTION\f":
            if self.combo.currentText() == name and getattr(self, "_auto_clear_enabled", True):
                self.text.clear()
                # patch597b: inner import made global_logs LOCAL for the whole
                # fn -> UnboundLocalError in the __term_state__ branch (swallowed)
                global_logs.buffers[name] = ""
            return
        if self.combo.currentText() == name and self._matches_filter(txt):
            # Snapshot whether the user is already at (or near) the bottom
            # BEFORE we append. If they scrolled up to read earlier lines,
            # we don't yank them down — but if they're at the tail (the
            # normal case), we keep them pinned to the live tail.
            sb = self.text.verticalScrollBar()
            at_bottom = (sb.value() >= sb.maximum() - 4)
            self.text.appendPlainText(txt)
            if name == "Execution Output" and getattr(self, "_auto_copy_enabled", False):
                self._autocopy_timer.start(500)
            if at_bottom:
                sb.setValue(sb.maximum())

    def _on_filter_toggled(self, _checked):
        """Recompute enabled_buckets from the menu and re-render."""
        self._enabled_buckets = {
            k for k, act in self._filter_actions.items() if act.isChecked()
        }
        # Update label so the count is visible
        active = len(self._enabled_buckets)
        total  = len(self._filter_actions)
        if active == total:
            self.filter_btn.setText("filters ▾")
        else:
            self.filter_btn.setText(f"filters ({active}/{total}) ▾")
        # Re-render current buffer through the new filter set
        raw = global_logs.buffers.get(self.combo.currentText(), "")
        self.text.setPlainText(self._filter_text(raw))
        self.text.verticalScrollBar().setValue(self.text.verticalScrollBar().maximum())

    def _bucket_for(self, line):
        """Classify a line into exactly one bucket. The catch-all 'other'
        bucket ensures every line gets a home."""
        import re
        for key, _, pat in LOG_BUCKETS:
            if re.search(pat, line):
                return key
        return "other"

    def _matches_filter(self, line):
        if not getattr(self, "_enabled_buckets", None):
            return True  # never filter if uninitialized
        # Only the System Log applies bucket filtering — other panes
        # are single-stream so 'filtering' makes no sense.
        if self.combo.currentText() != "System Log":
            return True
        return self._bucket_for(line) in self._enabled_buckets

    def _filter_text(self, raw):
        if self.combo.currentText() != "System Log":
            return raw
        if not getattr(self, "_enabled_buckets", None):
            return raw
        return "\n".join(line for line in raw.split("\n")
                          if self._bucket_for(line) in self._enabled_buckets)


class LogsPanel(FloorCap, QWidget):
    # WHY: side-by-side log panes summed minimumSizeHint to ~window width and
    # hard-floored window shrink at 1255 (PROBE743); cap the hint (742 recipe).
    FLOOR_W = 200

    def __init__(self, window):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.window = window
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)

        btn_add = QPushButton("＋")
        btn_add.setFixedWidth(24)
        btn_add.clicked.connect(self.add_pane)
        layout.addWidget(btn_add)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self.splitter, 1)
        self.panes = []
        self.add_pane()

    def add_pane(self):
        from craftwerk.ui_qt.shared import global_logs
        all_logs = list(global_logs.buffers.keys())
        current_logs = [p.combo.currentText() for p in self.panes]
        avail = [l for l in all_logs if l not in current_logs]
        log_name = avail[0] if avail else (all_logs[0] if all_logs else "System Log")
        self.add_pane_with_name(log_name)

    def add_pane_with_name(self, name):
        pane = DynamicLogPane(name, app_config=getattr(self.window, "app_config", None))
        pane.close_requested.connect(self.remove_pane)
        self.panes.append(pane)
        self.splitter.addWidget(pane)

    def remove_pane(self, pane):
        self.panes.remove(pane)
        pane.setParent(None)
        pane.deleteLater()

    def get_state(self):
        return {
            "panes": [p.combo.currentText() for p in self.panes],
            "sizes": self.splitter.sizes()
        }

    def restore_state(self, state):
        if not state: return
        for p in list(self.panes):
            self.remove_pane(p)
        for log_name in state.get("panes", []):
            self.add_pane_with_name(log_name)
        if "sizes" in state:
            QTimer.singleShot(100, lambda: self.splitter.setSizes(state["sizes"]))
