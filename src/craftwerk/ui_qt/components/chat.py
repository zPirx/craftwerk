"""Chat panel — web-based agent chat UI.

A QWebEngineView renders ui_qt/assets/index.html.
"""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QCheckBox,
    QLabel,
    QPlainTextEdit,
    QComboBox,
    QApplication,
    QSizePolicy,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT


class _ImageInputFilter(QObject):
    """Takes images dropped on or pasted into the chat input into the panel's pending images; any other
    drop or paste keeps the text input's own behaviour."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QImage, QKeySequence

        t = event.type()
        if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            md = event.mimeData()
            if _image_paths(md) or md.hasImage():
                event.acceptProposedAction()
                return True
            return False
        if t == QEvent.Type.Drop:
            md = event.mimeData()
        elif t == QEvent.Type.KeyPress and event.matches(QKeySequence.StandardKey.Paste):
            md = QApplication.clipboard().mimeData()
        else:
            return False
        paths = _image_paths(md)
        if paths:
            self.panel.add_image_paths(paths)
        elif md is not None and md.hasImage():
            self.panel.add_qimage(QImage(md.imageData()))
        else:
            return False
        if t == QEvent.Type.Drop:
            event.acceptProposedAction()
        return True


def _image_paths(md):
    from craftwerk.ui_qt.shared.attachments import is_image

    if md is None or not md.hasUrls():
        return []
    return [u.toLocalFile() for u in md.urls() if u.isLocalFile() and is_image(u.toLocalFile())]


class ChatPage(QWebEnginePage):
    # a callback (set by the controller) invoked with
    # (verb, turn_id) when the chat UI navigates to craftwerk://verb/id.
    turn_action_cb = None

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        try:
            if url.scheme() == "craftwerk":
                verb = url.host() or ""
                # path is /<id>; strip the leading slash
                turn_id = (url.path() or "").lstrip("/")
                from urllib.parse import unquote

                turn_id = unquote(turn_id)
                if callable(ChatPage.turn_action_cb) and verb and turn_id:
                    try:
                        ChatPage.turn_action_cb(verb, turn_id)
                    except Exception as _e:
                        from craftwerk.ui_qt.shared import global_logs

                        global_logs.append("System Log", f"[CHAT] turn action failed: {_e}")
                return False  # cancel the navigation
        except Exception:
            pass
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):
        level_name = "INFO"
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.WarningMessageLevel:
            level_name = "WARN"
        elif level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            level_name = "ERROR"
        global_logs.append("System Log", f"[Chat UI JS {level_name}] {message} (Line {lineNumber})")


class ChatPanel(QWidget):
    """Agent chat panel with action bar, Send/Stop controls, and a token/tok-s status strip.
    Signals: copy_requested, save_requested, stop_requested, thinking_toggled(bool), auto_expand_toggled(bool)."""

    copy_requested = Signal()
    save_requested = Signal()
    stop_requested = Signal()
    thinking_toggled = Signal(bool)
    auto_expand_toggled = Signal(bool)
    clear_requested = Signal()
    new_chat_requested = Signal()  # a chat is a session
    switch_chat_requested = Signal(str)

    def __init__(self, app_config, send_cb, project_root=None):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.app_config = app_config
        self.send_cb = send_cb
        self.project_root = project_root
        self._stream_start_t = None
        self._stream_chars = 0
        self._total_tokens = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.web_view = QWebEngineView()
        from PySide6.QtWebEngineCore import QWebEngineProfile  # shared context

        self.web_view.setPage(ChatPage(QWebEngineProfile.defaultProfile(), self.web_view))
        # import QtWebChannel eagerly so a missing module fails
        # loudly at panel construction, not silently at first compaction.
        try:
            from PySide6.QtWebChannel import QWebChannel  # noqa: F401
        except Exception as _e:
            global_logs.append("System Log", f"[CHAT] QtWebChannel unavailable: {_e}")
        self.web_view.setStyleSheet(f"background: {theme.BG};")
        self.web_view.page().setBackgroundColor(QColor(theme.BG))
        # Inject a dark placeholder so the WebEngine never paints white
        # before the real index.html finishes parsing.
        self.web_view.setHtml(f'<html><body style="background:{theme.BG};margin:0"></body></html>')
        html_path = Path(__file__).parent.parent / "assets" / "index.html"
        if html_path.exists():
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, lambda: self.web_view.setUrl(QUrl.fromLocalFile(str(html_path.resolve()))))
        self.web_view.loadFinished.connect(self._sync_initial_js_state)
        layout.addWidget(self.web_view, 1)

        action_bar = QWidget()
        action_bar.setObjectName("chatActionBar")
        action_bar.setStyleSheet(
            f"QWidget#chatActionBar {{ background: {theme.BG_DEEP}; border-top: 1px solid {theme.HAIRLINE}; }}"
        )
        ab_layout = QVBoxLayout(action_bar)
        ab_layout.setContentsMargins(8, 6, 8, 6)
        ab_layout.setSpacing(6)

        link_btn = f"QPushButton {{ background: transparent; color: {theme.LINK_ALT}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }}"
        self._build_button_rows(ab_layout, link_btn)
        self._build_toggle_rows(layout, action_bar, ab_layout)
        self._build_input(layout)

    def _build_button_rows(self, ab_layout, link_btn):
        """The first action row: copy, copy all, save, new chat, chats and compact now; the second row starts empty."""
        # WHY: qtflex consumer #4 - row degrades via tiers instead of clipping.
        from qtflex.responsive_bar import ResponsiveBar

        row1 = ResponsiveBar(min_spacing=2, max_spacing=6, margins=(0, 0, 0, 0), spill=False)

        def _copy_click():
            self.copy_requested.emit()
            self._do_copy()

        self.btn_copy = row1.add_button(
            ["copy", "cp"],
            tooltip="Copy what's rendered in the chat (collapsed tools stay collapsed)",
            on_click=_copy_click,
            style=link_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        self.btn_copy_all = row1.add_button(
            ["copy all", "all"],
            tooltip="Copy everything including expanded tool args/output and thinking",
            on_click=self._do_copy_all,
            style=link_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )

        def _save_click():
            self.save_requested.emit()
            self._do_save()

        self.btn_save = row1.add_button(
            ["save", "sv"],
            tooltip="Save transcript",
            on_click=_save_click,
            style=link_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        # New chat starts a fresh session and keeps this one; chats lists them to switch back
        self.chats_provider = list
        self.new_chat_btn = row1.add_button(
            ["new chat", "new"],
            tooltip="Start a fresh chat. This one is kept: switch back under chats.",
            on_click=lambda *_: self.new_chat_requested.emit(),
            style=link_btn,
        )
        self.btn_chats = row1.add_button(
            ["chats \u25be", "chats"],
            tooltip="Switch to an earlier chat of this project",
            on_click=lambda *_: self._show_chats_menu(),
            style=link_btn,
        )
        # clear button removed - session lifecycle ops (new/clear) move to the
        # snapshot panel design pass (s8.5 new-chat item); clear_requested signal +
        # main_window.clear_chat stay wired for that consumer.

        # 'expand all' button retired; the master 'expand' checkbox
        # in row2 now drives toggleAllBlocks (see _on_expand_master_toggled).

        # WHY: btn_compact_now built below - appended there; stretch added then too.
        self._row1 = row1

        cb_style = f"QCheckBox {{ color: {theme.FG_MUTE}; font-size: 11px; spacing: 4px; border: none; outline: none; }} QCheckBox:hover {{ color: {theme.EDITOR_FG}; }}"
        row1b = ResponsiveBar(min_spacing=2, max_spacing=6, margins=(0, 0, 0, 0), spill=False)
        self.cb_suspend = QCheckBox("suspend")
        self.cb_suspend.setToolTip(
            "Suspend automatic compaction until turned off (a computed floor still protects the context)."
        )
        self.cb_suspend.setStyleSheet(cb_style)
        self.cb_suspend.toggled.connect(self._on_suspend_toggled)
        self.btn_jump_compaction = QPushButton("\u2913")
        self.btn_jump_compaction.setToolTip("Jump to the most recent compaction.")
        self.btn_jump_compaction.setStyleSheet(link_btn)
        self.btn_jump_compaction.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_jump_compaction.clicked.connect(self._on_jump_compaction)
        # finish row2 (spec): compact now TIERED (a pass-through ate the row at min width, 752)
        _orange = f"QPushButton {{ background: transparent; color: {theme.WARN}; font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.WARN_HOVER}; }} QPushButton:disabled {{ color: {theme.FG_DIM}; }}"
        self.btn_compact_now = self._row1.add_button(
            ["compact now", "compact", "cmp"],
            tooltip="Fold the conversation now.",
            on_click=self._on_compact_now,
            style=_orange,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        self._row1.add_stretch()
        ab_layout.addWidget(self._row1)
        # WHY: row3 spec = thinking/suspend/exp/coll; cb_thinking built below,
        # row populated in the row2 block (user req 2026-07-04).
        self._row1b = row1b

    def _build_toggle_rows(self, layout, action_bar, ab_layout):
        """The second row's buttons, the toggle rows and the hidden settings block the arrow opens."""

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(6)

        cb_style = f"QCheckBox {{ color: {theme.FG_MUTE}; font-size: 11px; spacing: 4px; border: none; outline: none; }} QCheckBox:hover {{ color: {theme.EDITOR_FG}; }}"

        # arrow that opens the hidden settings block (row3a/row3b).
        from PySide6.QtWidgets import QToolButton

        self.btn_settings_row = QToolButton()
        self.btn_settings_row.setCheckable(True)
        self.btn_settings_row.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings_row.setStyleSheet(
            f"QToolButton {{ color: {theme.FG_MUTE}; font-size: 12px; border: none; padding: 0 2px; }}QToolButton:hover {{ color: {theme.LINK_ALT}; }}"
        )
        self.btn_settings_row.setToolTip("More chat settings")
        _row_open = bool(self.app_config.settings.get("chat_settings_row_open", False))
        self.btn_settings_row.setChecked(_row_open)
        self.btn_settings_row.setText(("settings \u25b4") if _row_open else ("settings \u25be"))  # unfolds upward
        self.btn_settings_row.toggled.connect(self._on_settings_row_toggled)

        self.cb_thinking = QCheckBox("thinking")
        self.cb_thinking.setStyleSheet(cb_style)
        self.cb_thinking.setChecked(self.app_config.settings.get("enable_thinking", True))
        self.cb_thinking.toggled.connect(self._on_thinking_toggled)

        _exp_t = bool(self.app_config.settings.get("exp_tools", True))
        _exp_s = bool(self.app_config.settings.get("exp_summaries", True))
        _exp_k = bool(self.app_config.settings.get("exp_thinking", True))

        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["agent", "ask", "plan", "review"])
        current_mode = self.app_config.settings.get("agent_mode", "agent")
        if current_mode in ("agent", "ask", "plan", "review"):
            self.cmb_mode.setCurrentText(current_mode)
        self.cmb_mode.setStyleSheet(
            f"QComboBox {{ background: transparent; color: {theme.FG_MUTE}; font-size: 11px; border: none; padding: 1px 4px; }} QComboBox:hover {{ color: {theme.LINK_ALT}; }} QComboBox::drop-down {{ border: none; width: 14px; }}"
        )
        self.cmb_mode.currentTextChanged.connect(self._on_mode_changed)
        # curation eagerness - how eagerly the agent defers/pins/evicts.
        self.cmb_curation = QComboBox()
        self.cmb_curation.addItems(["conservative", "balanced", "eager", "auto"])
        _cur = self.app_config.settings.get("curation_eagerness", "balanced")
        if _cur in ("conservative", "balanced", "eager", "auto"):
            self.cmb_curation.setCurrentText(_cur)
        self.cmb_curation.setToolTip(
            "Curation eagerness: how readily the agent defers compaction, pins results, and evicts consumed files."
        )
        self.cmb_curation.setStyleSheet(self.cmb_mode.styleSheet())
        self.cmb_curation.currentTextChanged.connect(self._on_curation_changed)
        # no width floor -> text clipped. Size to the longest item.
        from PySide6.QtWidgets import QComboBox as _QCB

        self.cmb_mode.setMinimumContentsLength(7)
        self.cmb_mode.setSizeAdjustPolicy(_QCB.SizeAdjustPolicy.AdjustToContents)
        self.cmb_curation.setMinimumContentsLength(14)
        self.cmb_curation.setSizeAdjustPolicy(_QCB.SizeAdjustPolicy.AdjustToContents)
        self.cmb_curation.setMinimumWidth(110)
        self.cb_allow_delete = QCheckBox("allow delete")
        self.cb_allow_delete.setChecked(bool(self.app_config.settings.get("allow_agent_delete", False)))
        self.cb_allow_delete.setStyleSheet(cb_style)  # matches settings container; moved to row3c
        self.cb_allow_delete.setToolTip(
            "Permit the agent to PERMANENTLY delete turns this session (unrecoverable; each call still asks)."
        )
        self.cb_allow_delete.toggled.connect(self._on_allow_delete)

        # row3: thinking, suspend (fixed), expand/collapse (tiered), jump right
        self._row1b.add_widget(self.cb_thinking)
        self._row1b.add_widget(self.cb_suspend)
        _grey_btn = f"QPushButton {{ background: transparent; color: {theme.FG_MUTE}; font-size: 11px; border: none; padding: 2px 4px; }} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}"
        self.btn_exp_all = self._row1b.add_button(
            ["expand", "exp", "e"],
            tooltip="Expand all containers now.",
            on_click=lambda: self._fire_toggle(None, True),
            style=_grey_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        self.btn_coll_all = self._row1b.add_button(
            ["collapse", "coll", "c"],
            tooltip="Collapse all containers now.",
            on_click=lambda: self._fire_toggle(None, False),
            style=_grey_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        self.btn_think_drop = self._row1b.add_button(
            ["drop thinking", "drop thk", "dt"],
            tooltip="Drop ALL thinking blocks from context (reversible).",
            on_click=lambda: self._fire_all_thinking(True),
            style=_grey_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        self.btn_think_restore = self._row1b.add_button(
            ["restore thinking", "rest thk", "rt"],
            tooltip="Restore ALL thinking blocks into context.",
            on_click=lambda: self._fire_all_thinking(False),
            style=_grey_btn,
            cursor=Qt.CursorShape.PointingHandCursor,
        )
        self._row1b.add_stretch()
        self._row1b.add_widget(self.btn_jump_compaction)
        ab_layout.addWidget(self._row1b)

        # row4: settings toggle + agent mode (bold purple title)
        row2.addWidget(self.btn_settings_row)
        row2.addStretch()
        lbl_mode = QLabel("mode:")
        lbl_mode.setStyleSheet(f"color: {theme.ACCENT_PURPLE}; font-size: 11px; font-weight: bold;")
        row2.addWidget(lbl_mode)
        row2.addWidget(self.cmb_mode)
        lbl_curation = QLabel("curation:")
        lbl_curation.setStyleSheet(f"color: {theme.GOOD}; font-size: 11px; font-weight: bold;")
        row2.addWidget(lbl_curation)
        row2.addWidget(self.cmb_curation)
        ab_layout.addLayout(row2)

        # hidden settings block — TWO lines, opened by the arrow.
        from PySide6.QtWidgets import QVBoxLayout as _QVB

        self.settings_row = QWidget()
        _sv = _QVB(self.settings_row)
        _sv.setContentsMargins(0, 0, 0, 0)
        _sv.setSpacing(2)

        row3a = QHBoxLayout()
        row3a.setContentsMargins(0, 0, 0, 0)
        row3a.setSpacing(6)
        row3b = QHBoxLayout()
        row3b.setContentsMargins(0, 0, 0, 0)
        row3b.setSpacing(6)
        row3c = QHBoxLayout()
        row3c.setContentsMargins(0, 0, 0, 0)
        row3c.setSpacing(6)

        lbl_expand = QLabel("expand:")
        lbl_expand.setToolTip(
            "Which container kinds spawn EXPANDED while streaming. Does not change containers already shown."
        )
        lbl_expand.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 11px;")

        self.cb_exp_tools = QCheckBox("tools")
        self.cb_exp_tools.setStyleSheet(cb_style)
        self.cb_exp_tools.setChecked(_exp_t)
        self.cb_exp_tools.toggled.connect(lambda v: self._on_exp_type_toggled("tool", "exp_tools", v))

        self.cb_exp_sum = QCheckBox("summaries")
        self.cb_exp_sum.setStyleSheet(cb_style)
        self.cb_exp_sum.setChecked(_exp_s)
        self.cb_exp_sum.toggled.connect(lambda v: self._on_exp_type_toggled("compaction", "exp_summaries", v))

        self.cb_exp_think = QCheckBox("thinking")
        self.cb_exp_think.setStyleSheet(cb_style)
        self.cb_exp_think.setChecked(_exp_k)
        self.cb_exp_think.toggled.connect(lambda v: self._on_exp_type_toggled("think", "exp_thinking", v))

        self.cb_output = QCheckBox("render markdown")
        self.cb_output.setToolTip("Render Markdown and HTML in the output. When off, raw text is shown.")
        self.cb_output.setStyleSheet(cb_style)
        self.cb_output.setChecked(self.app_config.settings.get("chat_output_preview", True))
        self.cb_output.toggled.connect(self._on_output_toggled)

        self.cb_autoexp = QCheckBox("autoscroll")
        self.cb_autoexp.setToolTip("Automatically follow the chat to the bottom as new text is generated.")
        self.cb_autoexp.setStyleSheet(cb_style)
        self.cb_autoexp.setChecked(self.app_config.settings.get("chat_auto_expand", True))
        self.cb_autoexp.toggled.connect(self._on_autoexp_toggled)

        self.cb_auto_collapse = QCheckBox("auto-collapse containers")
        self.cb_auto_collapse.setToolTip(
            "Auto-collapse thinking, tool, and summary containers after "
            "each turn finishes. Independent of the expand settings."
        )
        self.cb_auto_collapse.setStyleSheet(cb_style)
        self.cb_auto_collapse.setChecked(self.app_config.settings.get("auto_collapse", False))
        self.cb_auto_collapse.toggled.connect(self._on_auto_collapse_toggled)
        # scroll to a fold's bar when it starts (matters for automatic folds)
        self.cb_auto_jump = QCheckBox("auto-jump to compaction")
        self.cb_auto_jump.setToolTip("When a compaction starts, scroll the chat to its bar.")
        self.cb_auto_jump.setStyleSheet(cb_style)
        self.cb_auto_jump.setChecked(bool(self.app_config.settings.get("auto_jump_compaction", False)))
        self.cb_auto_jump.toggled.connect(self._on_auto_jump_toggled)

        row3a.addWidget(lbl_expand)
        row3a.addWidget(self.cb_exp_tools)
        row3a.addWidget(self.cb_exp_sum)
        row3a.addWidget(self.cb_exp_think)
        row3a.addStretch()
        row3b.addWidget(self.cb_output)
        row3b.addWidget(self.cb_autoexp)
        row3b.addStretch()
        row3c.addWidget(self.cb_auto_collapse)
        row3c.addWidget(self.cb_auto_jump)
        row3c.addWidget(self.cb_allow_delete)  # moved from row2
        row3c.addStretch()
        _sv.addLayout(row3a)
        _sv.addLayout(row3b)
        _sv.addLayout(row3c)
        self.settings_row.setVisible(_row_open)
        # WHY: unfold UPWARD - settings block inserted at top of the action bar,
        # so toggling never moves the settings button under the cursor.
        ab_layout.insertWidget(0, self.settings_row)

        action_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        action_bar.customContextMenuRequested.connect(self._show_scope_menu)
        layout.addWidget(action_bar)

    def _build_input(self, layout):
        """The input area: the text box, image strip, send and stop buttons and the progress strips below."""
        in_wrap = QWidget()
        in_layout = QVBoxLayout(in_wrap)
        in_layout.setContentsMargins(5, 5, 5, 5)
        in_layout.setSpacing(4)

        self.input_box = QPlainTextEdit()
        lines = self.app_config.settings.get("chat_input_lines", 3)
        input_font_size = self.app_config.settings.get("input_font_size", 12)
        self.input_box.setFixedHeight(max(30, (lines * (input_font_size + 6)) + 12))
        self.input_box.setStyleSheet(
            f"background-color: {theme.EDITOR_BG}; border: 1px solid {theme.HAIRLINE}; border-radius: 4px; font-size: {input_font_size}px;"
        )

        outer = self

        class EnterFilter(QObject):
            def eventFilter(self, obj, event):
                if event.type() == event.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                        return False
                    outer.send_cb()
                    return True
                return False

        self.input_filter = EnterFilter()
        self.input_box.installEventFilter(self.input_filter)
        # images ride the next message - dropped on the input, pasted or picked; a thumbnail click removes one
        self.pending_images = []
        self.attach_strip = QWidget()
        self._attach_layout = QHBoxLayout(self.attach_strip)
        self._attach_layout.setContentsMargins(0, 0, 0, 0)
        self._attach_layout.setSpacing(4)
        self._attach_layout.addStretch()
        self.attach_strip.setVisible(False)
        self.attach_btn = QPushButton("\U0001f5bc image")
        self.attach_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_btn.setToolTip("Attach images to the next message - or drop them on the input, or paste one.")
        self.attach_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme.FG_MUTE}; border: none; "
            f"font-size: 11px; padding: 2px 6px; }}"
        )
        self.attach_btn.clicked.connect(self._pick_images)
        self.image_filter = _ImageInputFilter(self)
        self.input_box.installEventFilter(self.image_filter)
        self.input_box.viewport().installEventFilter(self.image_filter)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(5, 4, 0, 0)

        self.lbl_tokens = QLabel("~ 0 tok")
        self.lbl_tokens.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 10px;")
        self.lbl_tps = QLabel("0.0 t/s")  # [polish-r3-tps]
        self.lbl_tps.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 10px;")

        from PySide6.QtWidgets import QProgressBar

        self.compaction_bar = QProgressBar()
        self.compaction_bar.setMinimum(0)
        self.compaction_bar.setMaximum(1000)
        self.compaction_bar.setValue(0)
        self.compaction_bar.setTextVisible(False)
        self.compaction_bar.setFixedHeight(4)
        self.compaction_bar.setMinimumWidth(60)
        self.compaction_bar.setMaximumWidth(100)
        self.compaction_bar.setToolTip("Context fill toward the next compaction.")
        self.compaction_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._style_compaction_bar(theme.GOOD)

        btn_row.addWidget(self.lbl_tokens)
        btn_row.addWidget(self.lbl_tps)
        btn_row.addWidget(self.compaction_bar, 1)
        btn_row.addStretch()

        self.stop_btn = QPushButton("⏹ stop")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme.WARN}; font-weight: bold; border: none; font-size: 11px; padding: 2px 6px; }} QPushButton:hover {{ color: {theme.WARN_HOVER}; }} QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}"
        )
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_requested.emit)

        self.send_btn = QPushButton("send ➤")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme.LINK_ALT}; font-weight: bold; border: none; font-size: 11px; padding: 2px 6px; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }} QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}"
        )
        self.send_btn.clicked.connect(self.send_cb)

        btn_row.addWidget(self.attach_btn)
        btn_row.addWidget(self.stop_btn)
        btn_row.addWidget(self.send_btn)
        in_layout.addWidget(self.attach_strip)
        in_layout.addWidget(self.input_box)
        in_layout.addLayout(btn_row)
        # pp-ETA strip below the counter - reserved height, no jump.
        pp_row = QHBoxLayout()
        pp_row.setContentsMargins(5, 0, 5, 0)
        pp_row.setSpacing(6)
        self.lbl_pp = QLabel("")
        self.lbl_pp.setStyleSheet(f"color: {theme.LINK}; font-size: 10px;")
        self.lbl_pp.setFixedHeight(14)
        self.pp_bar = QProgressBar()
        self.pp_bar.setMinimum(0)
        self.pp_bar.setMaximum(1000)
        self.pp_bar.setValue(0)
        self.pp_bar.setTextVisible(False)
        self.pp_bar.setFixedHeight(4)
        self.pp_bar.setMinimumWidth(80)
        self.pp_bar.setMaximumWidth(160)
        self.pp_bar.setStyleSheet(self.compaction_bar.styleSheet().replace(theme.GOOD, theme.LINK))
        self.pp_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.lbl_eta = QLabel("")
        self.lbl_eta.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 10px;")
        self.lbl_eta.setFixedHeight(14)
        pp_row.addWidget(self.lbl_pp)
        pp_row.addWidget(self.pp_bar)
        pp_row.addWidget(self.lbl_eta)
        # live input token estimate (chars/4), soft=orange hard=red
        self.lbl_input_tok = QLabel("")
        self.lbl_input_tok.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 10px;")
        self.lbl_input_tok.setFixedHeight(14)
        pp_row.addWidget(self.lbl_input_tok)
        pp_row.addStretch()
        from PySide6.QtCore import QTimer

        self._input_tok_timer = QTimer(self)
        self._input_tok_timer.setSingleShot(True)
        self._input_tok_timer.setInterval(300)
        self._input_tok_timer.timeout.connect(self._update_input_tokens)
        self.input_box.textChanged.connect(lambda: self._input_tok_timer.start())
        self._pp_show_gauge = bool(self.app_config.settings.get("pp_show_gauge", True))
        in_layout.addLayout(pp_row)
        self.lbl_pp.setText("prompt processing idle")
        self.lbl_pp.show()
        self.pp_bar.setVisible(self._pp_show_gauge)
        layout.addWidget(in_wrap)

    # ── Public API ───────────────────────────────────────────────────

    def add_image_paths(self, paths):
        """Queue image files for the next message."""
        for p in paths:
            self.pending_images.append({"path": str(p), "name": Path(str(p)).name})
        self._refresh_attach_strip()

    def add_qimage(self, img):
        """Queue a pasted or dropped image that has no file."""
        if img is None or img.isNull():
            return
        self.pending_images.append({"qimage": img, "name": datetime.now().strftime("pasted-%H%M%S.png")})
        self._refresh_attach_strip()

    def take_pending_images(self):
        """Hand the queued images to a send and clear the strip."""
        out, self.pending_images = self.pending_images, []
        self._refresh_attach_strip()
        return out

    def _pick_images(self):
        from PySide6.QtWidgets import QFileDialog

        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Attach images",
            str(self.project_root or Path.home()),
            "Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)",
        )
        if paths:
            self.add_image_paths(paths)

    def _refresh_attach_strip(self):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QIcon, QImage, QPixmap
        from PySide6.QtWidgets import QToolButton

        while self._attach_layout.count() > 1:
            w = self._attach_layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for i, item in enumerate(self.pending_images):
            img = item["qimage"] if item.get("qimage") is not None else QImage(item["path"])
            b = QToolButton()
            if not img.isNull():
                b.setIcon(
                    QIcon(
                        QPixmap.fromImage(
                            img.scaled(
                                48, 48, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                            )
                        )
                    )
                )
                b.setIconSize(QSize(48, 48))
            b.setToolTip(item["name"] + " - click to remove")
            b.clicked.connect(lambda _=False, k=i: self._remove_image(k))
            self._attach_layout.insertWidget(i, b)
        self.attach_strip.setVisible(bool(self.pending_images))

    def _remove_image(self, k):
        if 0 <= k < len(self.pending_images):
            del self.pending_images[k]
        self._refresh_attach_strip()

    def set_running(self, running: bool):
        """Toggle Send/Stop button enabled state and start/stop the tok/s timer."""
        self.send_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        if running:
            import time
            from collections import deque

            self._stream_start_t = time.monotonic()
            self._stream_chars = 0
            self._chunk_window = deque()  # [polish-r3-tps]
            self.lbl_tps.setText("0.0 t/s")
        else:
            self._stream_start_t = None

    def on_stream_chunk(self, text: str):
        # [polish-r3-tps] rolling 2s window for live tok/s
        if not text:
            return
        import time
        from collections import deque

        if not hasattr(self, "_chunk_window"):
            self._chunk_window = deque()
        now = time.monotonic()
        self._chunk_window.append((now, len(text)))
        cutoff = now - 2.0
        while self._chunk_window and self._chunk_window[0][0] < cutoff:
            self._chunk_window.popleft()

        self._stream_chars += len(text)
        self._total_tokens += len(text) / 4.0
        self.lbl_tokens.setText(f"~ {int(self._total_tokens):,} tok")

        if not self._chunk_window:
            self.lbl_tps.setText("0.0 t/s")
            return
        window_chars = sum(n for _, n in self._chunk_window)
        window_secs = max(now - self._chunk_window[0][0], 0.001)
        if window_secs < 0.3:
            return  # too few samples to be meaningful
        tps = (window_chars / 4.0) / window_secs
        self.lbl_tps.setText(f"{tps:.1f} t/s")

    def _update_input_tokens(self):
        """~len/4 estimate of the typed prompt, coloured against the soft trigger and hard limit the window derives,
        never a baked constant."""
        try:
            n = len(self.input_box.toPlainText()) // 4
            if n <= 0:
                self.lbl_input_tok.setText("")
                return
            cur = int(getattr(self, "_total_tokens", 0) or 0)
            hard = int(getattr(self, "_hard_limit", 0) or 0)
            soft = int(hard * 0.85) if hard else 0
            proj = cur + n
            color = theme.FG_FAINT
            if hard and proj >= hard:
                color = theme.BAD
            elif soft and proj >= soft:
                color = theme.WARN
            txt = f"~{n / 1000:.1f}k tok" if n >= 1000 else f"~{n} tok"
            self.lbl_input_tok.setStyleSheet(f"color: {color}; font-size: 10px;")
            self.lbl_input_tok.setText(txt)
        except Exception:
            pass

    def update_pp(self, pp):
        total = pp.get("total", 0)
        processed = pp.get("processed", 0)
        cache = pp.get("cache", 0)
        tms = pp.get("time_ms", 0)
        if not total or processed >= total:
            self.lbl_pp.setText("prompt processing idle")
            self.lbl_eta.setText("")
            self.pp_bar.setVisible(self._pp_show_gauge)
            self.pp_bar.setValue(0)
            return
        pct = int(processed / total * 100)
        done = processed - cache
        remain = total - processed
        self.lbl_pp.setText(f"prompt processing {pct}%")
        if done > 0 and tms > 0:
            eta = (tms / done) * remain / 1000.0
            tps = done / (tms / 1000.0)
            self.lbl_eta.setText(f"ETA {eta:.0f}s, {tps:.0f} tok/s")
        else:
            self.lbl_eta.setText("")
        if self._pp_show_gauge:
            self.pp_bar.setValue(int(processed / total * 1000))
            self.pp_bar.show()
        else:
            self.pp_bar.hide()

    def set_pp_show_gauge(self, on):
        self._pp_show_gauge = bool(on)
        self.pp_bar.setVisible(self._pp_show_gauge)

    def _style_compaction_bar(self, color):
        self.compaction_bar.setStyleSheet(
            f"QProgressBar {{ background: {theme.BG_HEADER}; border: 1px solid {theme.SCROLL}; border-radius: 2px; }} QProgressBar::chunk {{ background: "
            + color
            + "; border-radius: 2px; }"
        )

    def set_compaction_status(self, info):
        try:
            info = info or {}
            cur = float(info.get("current_tokens") or 0)
            thr = float(info.get("threshold") or 0)
            hard = float(info.get("hard") or 0)
            suspended = bool(info.get("suspended"))
            over = bool(info.get("over_soft"))
            # enable 'compact now' only when context exceeds
            # the manual keep-tail (a click below it would compaction_noop).
            try:
                _keep = float(info.get("manual_keep_tail") or 0)
                if hasattr(self, "btn_compact_now") and _keep > 0:
                    # +2000 headroom — below this the fold
                    # finds no cut (boundary snapping), so a click would
                    # no-op. Gate reflects 'a fold will do work'.
                    self.btn_compact_now.setEnabled(cur > _keep + 2000)
                    # tooltip present ONLY while muted.
                    if cur > _keep + 2000:
                        self.btn_compact_now.setToolTip("Fold the conversation now.")
                    else:
                        self.btn_compact_now.setToolTip(
                            "Nothing to compact yet — the recent "
                            "turns are within the keep-tail. The button "
                            "enables once there is older context to fold."
                        )
            except Exception:
                pass
            denom = thr if thr > 0 else (hard if hard > 0 else 1)
            frac = max(0.0, min(cur / denom, 1.0)) if denom else 0.0
            self.compaction_bar.setValue(int(frac * 1000))
            if suspended:
                color = theme.ACCENT_PURPLE
            elif over:
                color = theme.BAD
            elif frac >= 0.85:
                color = theme.WARN
            else:
                color = theme.GOOD
            self._style_compaction_bar(color)
            pct = int(frac * 100)
            if hard:
                self.compaction_bar.setToolTip(
                    f"Context {int(cur):,} tok \u2192 fold at {int(thr):,} "
                    f"(hard {int(hard):,}). {pct}% to compaction" + (" \u00b7 suspended" if suspended else "")
                )
        except Exception:
            pass

    def set_total_tokens(self, n: int):
        self._total_tokens = int(n)
        self.lbl_tokens.setText(f"~ {self._total_tokens:,} tok")

    # ── Internals ────────────────────────────────────────────────────

    def _sync_initial_js_state(self, ok=True):
        """Once index.html finishes loading, push the current checkbox
        state into the JS so render-mode flags match the UI."""
        if not ok:
            return
        s = self.app_config.settings
        auto_expand = bool(s.get("chat_auto_expand", True))
        output_preview = bool(s.get("chat_output_preview", True))
        page = self.web_view.page()
        for js in (
            f"if (window.setAutoExpand)    window.setAutoExpand({str(auto_expand).lower()});",
            f"if (window.setOutputPreview) window.setOutputPreview({str(output_preview).lower()});",
            # push the expand defaults at STARTUP so tools spawn
            # with the correct collapsed state from the first message — no
            # more check-uncheck dance. (Previously only sent on toggle.)
            (
                "if (window.setInstrConfig) window.setInstrConfig({"
                f"exp_tools:{str(bool(s.get('exp_tools', True))).lower()},"
                f"exp_summaries:{str(bool(s.get('exp_summaries', True))).lower()},"
                f"exp_thinking:{str(bool(s.get('exp_thinking', True))).lower()},"
                f"auto_collapse:{str(bool(s.get('auto_collapse', False))).lower()},"
                f"auto_jump_compaction:{str(bool(s.get('auto_jump_compaction', False))).lower()}"
                "});"
            ),
            # push the timer/token instrumentation flags
            (
                "if (window.setInstrConfig) window.setInstrConfig({"
                f"timer_thinking:{str(bool(s.get('show_timer_thinking', True))).lower()},"
                f"timer_tools:{str(bool(s.get('show_timer_tools', True))).lower()},"
                f"timer_compaction:{str(bool(s.get('show_timer_compaction', True))).lower()},"
                f"tokens_thinking:{str(bool(s.get('show_tokens_thinking', True))).lower()},"
                f"tokens_compaction:{str(bool(s.get('show_tokens_compaction', True))).lower()},"
                f"strip_thinking:{str(bool(s.get('strip_thinking_from_history', STRIP_THINKING_DEFAULT))).lower()}"
                "});"
            ),
        ):
            try:
                page.runJavaScript(js)
            except Exception:
                pass

        # Also propagate the configured chat font size now that the page exists
        try:
            s_ch = s.get("chat_font_size", 13)
            page.runJavaScript(f"document.body.style.fontSize = '{s_ch}px';")
            # also expose it as a CSS var so elements with an
            # explicit font-size (tables) can opt back into the setting
            # instead of being stranded at a hardcoded size.
            page.runJavaScript(f"document.documentElement.style.setProperty('--chat-font-size', '{s_ch}px');")
        except Exception:
            pass

        # dedicated code-bubble font size via a CSS custom property.
        # One :root var updates every <pre><code> live and survives the
        # innerHTML rewrites in renderContent (var lives on :root, not on
        # the wiped content nodes).
        try:
            s_code = int(s.get("code_font_size", 11))
            page.runJavaScript(f"document.documentElement.style.setProperty('--code-font-size', '{s_code}px');")
        except Exception:
            pass

        # markdown tables get their own font var, independent of
        # chat prose. Pushed live by SettingsPanel.save_fonts too.
        try:
            s_table = int(s.get("table_font_size", 12))
            page.runJavaScript(f"document.documentElement.style.setProperty('--table-font-size', '{s_table}px');")
        except Exception:
            pass

    def _on_compact_now(self):
        try:
            self.web_view.page().runJavaScript("if(window._bridgeCall) window._bridgeCall('compact_now', []);")
        except Exception:
            pass

    def _on_skip_next_toggled(self, v):
        try:
            self.web_view.page().runJavaScript(
                f"if(window._bridgeCall) window._bridgeCall('set_skip_next_compaction', [{str(bool(v)).lower()}]);"
            )
        except Exception:
            pass

    def _on_suspend_toggled(self, v):
        try:
            self.web_view.page().runJavaScript(
                f"if(window._bridgeCall) window._bridgeCall('set_compaction_suspended', [{str(bool(v)).lower()}]);"
            )
        except Exception:
            pass

    def _on_jump_compaction(self):
        try:
            self.web_view.page().runJavaScript("if(window.jumpToLastCompaction) window.jumpToLastCompaction();")
        except Exception:
            pass

    def _on_thinking_toggled(self, v):
        """Toggle whether the model thinks; the next run reads app_config.settings['enable_thinking'].
        Thinking containers always render when produced; this decides only whether they are produced."""
        self.app_config.settings["enable_thinking"] = v
        self.app_config.save()
        self.thinking_toggled.emit(v)
        _ac = getattr(self.window(), "agent_controller", None)
        if _ac is not None:
            _ac.refresh_thinking_label()

    def _on_output_toggled(self, v):
        self.app_config.settings["chat_output_preview"] = v
        self.app_config.save()
        try:
            self.web_view.page().runJavaScript(
                f"if (window.rerenderMarkdown) window.rerenderMarkdown({str(v).lower()});"
            )
        except Exception:
            pass

    def _on_autoexp_toggled(self, v):
        self.app_config.settings["chat_auto_expand"] = v
        self.app_config.save()
        self.auto_expand_toggled.emit(v)
        try:
            self.web_view.page().runJavaScript(f"if (window.setAutoExpand) window.setAutoExpand({str(v).lower()});")
        except Exception:
            pass

    def chats_menu(self):
        """The chats menu: one action per chat from chats_provider, the current one checked."""
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        current = getattr(self, "current_chat_id", lambda: "")()
        for c in self.chats_provider():
            act = menu.addAction(f"{c['label']}  \u00b7 {c['turns']} turns")
            act.setCheckable(True)
            act.setChecked(c["id"] == current)
            act.setToolTip(c["id"])
            act.triggered.connect(lambda _=False, sid=c["id"]: self.switch_chat_requested.emit(sid))
        if menu.isEmpty():
            menu.addAction("no chats yet").setEnabled(False)
        return menu

    def _show_chats_menu(self):
        self.chats_menu().exec(self.btn_chats.mapToGlobal(self.btn_chats.rect().bottomLeft()))

    def _on_auto_jump_toggled(self, v):
        self.app_config.settings["auto_jump_compaction"] = bool(v)
        self.app_config.save()
        try:
            self.web_view.page().runJavaScript(
                f"if (window.setInstrConfig) window.setInstrConfig({{auto_jump_compaction:{str(bool(v)).lower()}}});"
            )
        except Exception:
            pass

    def _on_auto_collapse_toggled(self, v):
        # persist + push the auto-collapse flag live.
        self.app_config.settings["auto_collapse"] = bool(v)
        self.app_config.save()
        try:
            self.web_view.page().runJavaScript(
                f"if (window.setInstrConfig) window.setInstrConfig({{auto_collapse:{str(bool(v)).lower()}}});"
            )
        except Exception:
            pass

    def _do_copy(self):
        """Copy the visible-state transcript (collapsed tools stay collapsed)."""

        def _cb(text):
            if text:
                _txt = str(text)
                QApplication.clipboard().setText(_txt)
                global_logs.append(
                    "System Log",
                    f"[COPY visible] {_txt.count(chr(10)) + 1} lines, "
                    f"{len(_txt):,} chars (collapsed containers omitted).",
                )

        try:
            self.web_view.page().runJavaScript("window.getTranscript ? window.getTranscript() : ''", 0, _cb)
        except Exception:
            pass

    def _do_copy_all(self):
        """Copy the full transcript with all tool args/output expanded."""

        def _cb(text):
            if text:
                _txt = str(text)
                QApplication.clipboard().setText(_txt)
                global_logs.append(
                    "System Log",
                    f"[COPY all] {_txt.count(chr(10)) + 1} lines, {len(_txt):,} chars (everything expanded).",
                )

        try:
            self.web_view.page().runJavaScript("window.getFullTranscript ? window.getFullTranscript() : ''", 0, _cb)
        except Exception:
            pass

    def _on_settings_row_toggled(self, v):
        """Arrow opens/closes the hidden settings block."""
        self.btn_settings_row.setText(("settings \u25b4") if v else ("settings \u25be"))
        if hasattr(self, "settings_row"):
            self.settings_row.setVisible(bool(v))
        self.app_config.settings["chat_settings_row_open"] = bool(v)
        self.app_config.save()

    def _push_expand_config(self):
        """Push per-type expand defaults so NEW containers open correctly."""
        s = self.app_config.settings
        cfg = (
            "{"
            + f"exp_tools:{str(bool(s.get('exp_tools', True))).lower()},"
            + f"exp_summaries:{str(bool(s.get('exp_summaries', True))).lower()},"
            + f"exp_thinking:{str(bool(s.get('exp_thinking', True))).lower()}"
            + "}"
        )
        try:
            self.web_view.page().runJavaScript(f"if (window.setInstrConfig) window.setInstrConfig({cfg});")
        except Exception:
            pass

    _SCOPE_KINDS = [("think", "thinking"), ("tool", "tools"), ("compaction", "summaries"), ("batch", "batches")]

    def _toggle_scope(self):
        s = self.app_config.settings.get("chat_toggle_scope")
        if not isinstance(s, list) or not s:
            return [k for k, _ in self._SCOPE_KINDS]
        return s

    def _show_scope_menu(self, pos):
        from PySide6.QtWidgets import QMenu

        scope = set(self._toggle_scope())
        m = QMenu(self)
        m.addAction("expand / collapse affects:").setEnabled(False)
        for kind, label in self._SCOPE_KINDS:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(kind in scope)
            a.toggled.connect(lambda v, k=kind: self._set_scope_kind(k, v))
        m.exec(self.sender().mapToGlobal(pos))

    def _set_scope_kind(self, kind, on):
        scope = set(self._toggle_scope())
        scope.add(kind) if on else scope.discard(kind)
        self.app_config.settings["chat_toggle_scope"] = list(scope)
        self.app_config.save()

    def _fire_toggle(self, types, expand):
        if types is None:
            types = self._toggle_scope()
        mode = "'expand'" if expand else "'collapse'"
        arr = "[" + ",".join(f"'{t}'" for t in types) + "]"
        try:
            self.web_view.page().runJavaScript(f"if (window.toggleAllBlocks) window.toggleAllBlocks({mode}, {arr});")
        except Exception:
            pass

    def _fire_all_thinking(self, dropped):
        try:
            self.web_view.page().runJavaScript(
                f"if (window.setAllThinking) window.setAllThinking({'true' if dropped else 'false'});"
            )
        except Exception:
            pass

    def _on_exp_type_toggled(self, kind, key, v):
        """Per-type toggle: persist + push creation-default. No retroactive
        change to containers already rendered."""
        v = bool(v)
        self.app_config.settings[key] = v
        self.app_config.save()
        self._push_expand_config()

    def _do_save(self):
        """Save the chat transcript to ~/.config/craftwerk/logs/chat_<ts>.md"""

        def _cb(text):
            if not text:
                return
            # Project-scoped logs are the right home for chat transcripts —
            # they reference project files and travel with the project.
            if getattr(self, "project_root", None):
                log_dir = Path(self.project_root) / ".craftwerk" / "logs"
            else:
                # Fallback for code paths that haven't been migrated yet
                log_dir = Path.home() / ".config" / "craftwerk" / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out = log_dir / f"chat_{ts}.md"
            try:
                out.write_text(str(text), encoding="utf-8")
                global_logs.append("System Log", f"[CHAT] Saved transcript to {out}")
            except Exception as e:
                global_logs.append("System Log", f"[CHAT] Save failed: {e}")

        try:
            self.web_view.page().runJavaScript("window.getTranscript ? window.getTranscript() : ''", 0, _cb)
        except Exception:
            pass

    def _on_allow_delete(self, on):
        self.app_config.settings["allow_agent_delete"] = bool(on)
        self.app_config.save()

    def _on_mode_changed(self, mode):
        self.app_config.settings["agent_mode"] = mode
        self.app_config.save()
        # Visual cue in the chat header would be nicer, but the dropdown
        # itself shows the active mode at a glance. Logging it makes it
        # discoverable when reading back through the system log.
        global_logs.append("System Log", f"[CHAT] Agent set to: {mode}")

    def _on_curation_changed(self, level):
        self.app_config.settings["curation_eagerness"] = level
        self.app_config.save()
        global_logs.append("System Log", f"[CHAT] Curation eagerness: {level}")
