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
        except: pass
    ctx_state = qs.value("context_panel_state")
    if ctx_state:
        import json
        try:
            window.context_panel._startup_state = json.loads(ctx_state)
            window.context_panel.restore_state(window.context_panel._startup_state)
        except: pass

def make_agent_titlebar(window):
    """Custom title bar for the Architect chat dock. Includes the dock
    title and inline start/stop/restart server controls so the user
    doesn't have to dive into Settings. The duplicate LED that lived
    here was removed once the central StatusLedRow started working —
    having both was redundant."""
    from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton
    from craftwerk.ui_qt.shared import llm_manager

    from PySide6.QtCore import QSize
    class _TitleBar(QWidget):
        # WHY: QDockWidget floors at titleBarWidget().minimumSizeHint(); the
        # button row reported ~298 and blocked window-edge shrink (sim 741).
        def minimumSizeHint(self):
            h = super().minimumSizeHint().height()
            return QSize(60, h)
    bar = _TitleBar()
    bar.setStyleSheet("background: transparent;")
    lay = QHBoxLayout(bar)
    lay.setContentsMargins(4, 2, 4, 2)
    lay.setSpacing(4)

    title = QLabel("✨ agent")
    title.setStyleSheet("color: #8b949e; font-weight: bold; font-size: 11px;")
    lay.addWidget(title)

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
            f"QPushButton:disabled {{ color: #4a4a4a; }}"
        )

    from PySide6.QtCore import QTimer
    btn_start = QPushButton("▶ start")
    btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_start.setToolTip("Start the LLM server using the active model")
    btn_start.setStyleSheet(link_qss("#3fb950", "#7ee787"))
    def _do_start():
        model = window.app_config.settings.get("llm_model", "")
        if not model:
            global_logs.append("System Log",
                "[CHAT] No active model selected — pick one in Settings → LLM Server.")
            return
        llm_manager.start_server(model)
    btn_start.clicked.connect(_do_start)

    btn_stop = QPushButton("⏹ stop")
    btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_stop.setToolTip("Stop the LLM server")
    btn_stop.setStyleSheet(link_qss("#f85149", "#ffa198"))
    btn_stop.clicked.connect(llm_manager.stop_server)

    btn_restart = QPushButton("↻ restart")
    btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_restart.setToolTip("Stop then start the LLM server")
    btn_restart.setStyleSheet(link_qss("#79c0ff", "#a5d6ff"))
    def _do_restart():
        llm_manager.stop_server()
        QTimer.singleShot(500, _do_start)
    btn_restart.clicked.connect(_do_restart)

    btn_float = QPushButton("⤢")
    btn_float.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_float.setToolTip("Float / dock")
    btn_float.setStyleSheet(link_qss("#8b949e", "#d4d4d4"))
    btn_float.clicked.connect(
        lambda: window.dock_chat.setFloating(not window.dock_chat.isFloating()))

    btn_close = QPushButton("✕")
    btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_close.setToolTip("Hide panel (re-show from the toolbar)")
    btn_close.setStyleSheet(link_qss("#8b949e", "#f85149"))
    btn_close.clicked.connect(window.dock_chat.close)

    for b in (btn_start, btn_stop, btn_restart):
        lay.addWidget(b)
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
            "color: #8b949e; font-size: 11px; font-weight: bold;")
        self.lay.addWidget(self.title_lbl)
        self.lay.addStretch()

        f_btn = QPushButton("⤢")
        f_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        f_btn.setStyleSheet("QPushButton { color: #8b949e; font-size: 11px; padding: 0px; border: none; } QPushButton:hover { color: #d4d4d4; }")
        f_btn.setFixedSize(16, 16)
        f_btn.clicked.connect(lambda: dock.setFloating(not dock.isFloating()))

        c_btn = QPushButton("✕")
        c_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        c_btn.setStyleSheet("QPushButton { color: #8b949e; font-size: 11px; padding: 0px; border: none; } QPushButton:hover { color: #f85149; }")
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
