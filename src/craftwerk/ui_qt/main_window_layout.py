"""Window layout persistence + the architect dock titlebar.

Extracted from main_window.py in patch 16. Free functions taking the
window instance. Layout save/restore use Qt's QSettings; the titlebar
builder constructs the custom architect-dock title widget with inline
LLM server controls. All imports deferred inside functions, as in the
originals.

global_logs is imported at module level here (these functions are not
import-time-critical and global_logs is already initialized by the time
main_window imports this).
"""

from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared.swallowed import swallowed

def save_layout(window):
    from PySide6.QtCore import QSettings
    ini_path = str(Path.home() / ".config" / "craftwerk" / "layout.ini")
    Path(ini_path).parent.mkdir(parents=True, exist_ok=True)
    qs = QSettings(ini_path, QSettings.Format.IniFormat)
    qs.setValue("main_window_geometry", window.saveGeometry())
    qs.setValue("main_window_state", window.saveState())
    import json
    qs.setValue("logs_panel_state", json.dumps(window.logs_panel.get_state()))
    qs.setValue("context_panel_state", json.dumps(window.context_panel.get_state()))
    try:  # patch1005: settings-panel scroll position (close-only save, no clobber)
        qs.setValue("settings_scroll_pos", int(
            window.settings_panel.scroll_area.verticalScrollBar().value()))
    except Exception:
        pass
    global_logs.append("System Log", "[SYSTEM] Window layout saved to layout.ini")

def restore_layout(window):
    from PySide6.QtCore import QSettings
    import shutil
    global_ini = Path.home() / ".config" / "craftwerk" / "layout.ini"
    proj_ini = window.project_path / ".craftwerk" / "layout.ini"
    if not global_ini.exists() and proj_ini.exists():
        global_ini.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(proj_ini, global_ini)
    ini_path = str(global_ini)
    qs = QSettings(ini_path, QSettings.Format.IniFormat)
    geom = qs.value("main_window_geometry")
    if geom: window.restoreGeometry(geom)
    state = qs.value("main_window_state")
    if state: window.restoreState(state)
    logs_state = qs.value("logs_panel_state")
    if logs_state:
        import json
        try: window.logs_panel.restore_state(json.loads(logs_state))
        except Exception as e: swallowed("logs panel state restore", e)
    _sv = qs.value("settings_scroll_pos")
    if _sv is not None:
        try:  # patch1005: restore after geometry (bar_max>0 by here - probe 1004)
            from PySide6.QtCore import QTimer as _QTsl
            _val = int(_sv)
            _QTsl.singleShot(0, lambda: window.settings_panel.scroll_area
                             .verticalScrollBar().setValue(_val))
        except Exception:
            pass
    ctx_state = qs.value("context_panel_state")
    if ctx_state:
        import json
        try:
            window.context_panel._startup_state = json.loads(ctx_state)
            window.context_panel.restore_state(window.context_panel._startup_state)
        except Exception as e: swallowed("context panel state restore", e)

def make_agent_titlebar(window):
    """Custom title bar for the Architect chat dock. Includes the dock
    title and inline start/stop/restart server controls so the user
    doesn't have to dive into Settings. The duplicate LED that lived
    here was removed once the central StatusLedRow started working —
    having both was redundant."""
    from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton
    from craftwerk.ui_qt.shared import llm_manager

    from qtflex import FloorCap

    class _TitleBar(FloorCap, QWidget):
        # WHY: QDockWidget floors at titleBarWidget().minimumSizeHint(); the
        # button row reported ~298 and blocked window-edge shrink (sim 741).
        FLOOR_W = 60
    bar = _TitleBar()
    bar.setStyleSheet("background: transparent;")
    lay = QHBoxLayout(bar)
    lay.setContentsMargins(4, 2, 4, 2)
    lay.setSpacing(4)

    title = QLabel("✨ agent")
    title.setStyleSheet(f'color: {theme.FG_MUTE}; font-weight: bold; font-size: 11px;')
    lay.addWidget(title)

    # the thinking state a send uses, shown while the thinking debug channel is on (refresh_thinking_label)
    from agentkern import debug as _dbg
    _dbg.register_channel("thinking", "agent titlebar line: thinking on/off, history stripped or sent, overrides")
    window.thinking_lbl = QLabel("")
    window.thinking_lbl.setStyleSheet(f'color: {theme.FG_FAINT}; font-size: 10px;')
    window.thinking_lbl.setVisible(False)
    lay.addWidget(window.thinking_lbl)

    lay.addStretch()

    def update_state():
        is_tabbed = len(window.tabifiedDockWidgets(window.dock_chat)) > 0
        if title.isVisible() == is_tabbed:
            title.setVisible(not is_tabbed)
            if is_tabbed:
                lay.setContentsMargins(0, 0, 4, 0)
            else:
                lay.setContentsMargins(4, 2, 4, 2)

    bar.update_state = update_state
    if not hasattr(window, '_title_bars'): window._title_bars = []
    window._title_bars.append(bar)

    def link_qss(color_idle, color_hover):
        return (
            f"QPushButton {{ background: transparent; border: none; "
            f"                font-size: 11px; padding: 2px 4px; "
            f"                color: {color_idle}; }} "
            f"QPushButton:hover  {{ color: {color_hover}; }} "
            f"QPushButton:pressed{{ padding-top: 3px; padding-bottom: 1px; }} "
            f"QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}"
        )

    from PySide6.QtCore import QTimer
    from qtflex.responsive_bar import ResponsiveBar
    # WHY: qtflex consumer #6 - server controls tier down instead of clipping (753).
    rbar = ResponsiveBar(min_spacing=2, max_spacing=4, margins=(0, 0, 0, 0), spill=False)
    # the server preset dropdown shares this row: it takes the free room and elides; the settings combo stays the owner
    from craftwerk.ui_qt.components.preset_combo import PresetCombo
    _sp = getattr(window, "settings_panel", None)

    def _preset_names():
        c = getattr(_sp, "model_combo", None)
        return [c.itemText(i).removesuffix(" *") for i in range(c.count())] if c is not None else []

    def _pick_preset(name):
        c = getattr(_sp, "model_combo", None)
        i = next((k for k in range(c.count()) if c.itemText(k).removesuffix(" *") == name), -1) if c else -1
        if i >= 0:
            c.setCurrentIndex(i)  # the settings combo saves llm_model and redraws its command preview
    window.preset_combo = PresetCombo(_preset_names)
    window.preset_combo.refresh(window.app_config.settings.get("llm_model", ""))
    window.preset_combo.textActivated.connect(_pick_preset)
    if getattr(_sp, "model_combo", None) is not None:
        _sp.model_combo.currentTextChanged.connect(lambda t: window.preset_combo.refresh(t.removesuffix(" *")))
    rbar.add_widget(window.preset_combo)
    rbar.layout().setStretchFactor(window.preset_combo, 1)
    if getattr(_sp, "model_combo", None) is not None:  # the active preset's vision switch, beside its dropdown
        from craftwerk.ui_qt.components.vision_toggle import VisionToggle
        window.vision_toggle = rbar.add_widget(VisionToggle(_sp))
    def _do_start():
        model = window.app_config.settings.get("llm_model", "")
        if not model:
            global_logs.append("System Log",
                "[CHAT] No active model selected — pick one in Settings → LLM Server.")
            return
        llm_manager.start_server(model)
    btn_start = rbar.add_button(["start", "st"], tooltip="Start the LLM server using the active model", on_click=_do_start, style=link_qss(theme.GOOD, theme.GOOD_HOVER), cursor=Qt.CursorShape.PointingHandCursor)
    btn_stop = rbar.add_button(["stop", "sp"], tooltip="Stop the LLM server", on_click=llm_manager.stop_server, style=link_qss(theme.BAD, theme.BAD_HOVER), cursor=Qt.CursorShape.PointingHandCursor)
    def _do_restart():
        llm_manager.stop_server()
        QTimer.singleShot(500, _do_start)
    btn_restart = rbar.add_button(["restart", "re"], tooltip="Stop then start the LLM server", on_click=_do_restart, style=link_qss("{theme.LINK_ALT}", "{theme.HIGHLIGHT}"), cursor=Qt.CursorShape.PointingHandCursor)

    btn_float = QPushButton("⤢")
    btn_float.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_float.setToolTip("Float / dock")
    btn_float.setStyleSheet(link_qss(theme.FG_MUTE, theme.EDITOR_FG))
    btn_float.clicked.connect(
        lambda: window.dock_chat.setFloating(not window.dock_chat.isFloating()))

    btn_close = QPushButton("✕")
    btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_close.setToolTip("Hide panel (re-show from the toolbar)")
    btn_close.setStyleSheet(link_qss(theme.FG_MUTE, theme.BAD))
    btn_close.clicked.connect(window.dock_chat.close)

    rbar.add_stretch()          # 896: qtflex INNER stretch (the working chat-bar pattern)
    lay.addWidget(rbar, 1)
    lay.addSpacing(8)
    for b in (btn_float, btn_close):
        lay.addWidget(b)

    return bar


class SlimDockTitleBar(QWidget):
    """Compact dock titlebar with float/close buttons that auto-hides its
    label when the dock is tabbed. Extracted from main_window.setup_ui in
    patch 19 (was a class nested inside the method)."""

    def __init__(self, dock, main_win):
        super().__init__()
        from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton
        self.dock = dock
        self.main_win = main_win
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(4, 2, 4, 2)
        self.lay.setSpacing(4)

        title_text = dock.windowTitle()
        self.title_lbl = QLabel(title_text)
        self.title_lbl.setStyleSheet(
            f'color: {theme.FG_MUTE}; font-size: 11px; font-weight: bold;')
        self.lay.addWidget(self.title_lbl)
        self.lay.addStretch()

        f_btn = QPushButton("⤢")
        f_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        f_btn.setStyleSheet(f'QPushButton {{ color: {theme.FG_MUTE}; font-size: 11px; padding: 0px; border: none; }} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}')
        f_btn.setFixedSize(16, 16)
        f_btn.clicked.connect(lambda: dock.setFloating(not dock.isFloating()))

        c_btn = QPushButton("✕")
        c_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        c_btn.setStyleSheet(f'QPushButton {{ color: {theme.FG_MUTE}; font-size: 11px; padding: 0px; border: none; }} QPushButton:hover {{ color: {theme.BAD}; }}')
        c_btn.setFixedSize(16, 16)
        c_btn.clicked.connect(dock.close)

        self.lay.addWidget(f_btn)
        self.lay.addWidget(c_btn)

    def update_state(self):
        is_tabbed = len(self.main_win.tabifiedDockWidgets(self.dock)) > 0
        if self.title_lbl.isVisible() == is_tabbed:
            self.title_lbl.setVisible(not is_tabbed)
            if is_tabbed:
                self.lay.setContentsMargins(0, 0, 4, 0)
            else:
                self.lay.setContentsMargins(4, 2, 4, 2)
