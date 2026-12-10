import os
import sys
import json
from pathlib import Path

import yaml
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QTabWidget, QMainWindow, QDockWidget, QToolBar, QWidget, QSizePolicy, QPushButton, QApplication

from agentkern.config import AppConfig
from agentkern.agent_service import AgentService
from craftwerk.ui_qt.agent_thread import AgentWorkerThread
from craftwerk.ui_qt.shared import ScriptProcessManager, SimpleProjectContext, global_logs
from craftwerk.ui_qt.components import (
    ExplorerPanel,
    ContextPanel,
    ScriptsPanel,
    ExportPanel,
    SettingsPanel,
    ChatPanel,
    ActivityPanel,
    LogsPanel,
    WorkspaceEditor,
    FavoritesPanel,
    ApprovalQueuePanel,
    DiffPanel,
    StatusLedRow,
    ServicesButton,
    TerminalPanel
)

from PySide6.QtCore import QObject, Signal
from craftwerk.ui_qt.shared import theme

# The passage craftwerk adds to the engine's system prompt; craftwerk.engine_host passes it through set_host_prompt.
CRAFTWERK_PROMPT_LINE = ("You are the coding agent in Craftwerk, a desktop IDE: the user reads your replies in its "
                         "chat panel and reviews your edits in its editor and diff view.")

# The longest closeEvent waits for worker threads to finish before the window closes anyway.
CLOSE_THREAD_WAIT_S = 5.0


def wait_for_threads(seconds):
    """Wait up to seconds in all for every running QThread; Qt aborts a process exiting under a live one."""
    try:
        import gc
        import time
        from PySide6.QtCore import QThread
        end = time.time() + seconds
        for thread in [o for o in gc.get_objects() if isinstance(o, QThread)]:
            left = int(max(0.0, end - time.time()) * 1000)
            if left and thread.isRunning():
                thread.wait(left)
    except Exception:
        pass


_EXIT_WAIT_REGISTERED = []


def _register_exit_wait():
    """Once per process: wait for threads a timer started after closeEvent, before the interpreter tears them down."""
    if not _EXIT_WAIT_REGISTERED:
        import atexit
        atexit.register(wait_for_threads, CLOSE_THREAD_WAIT_S)
        _EXIT_WAIT_REGISTERED.append(True)

class ReviewBridge(QObject):
    review_requested = Signal(str, str, str, str, object)

class CraftwerkWindow(QMainWindow):
    def __init__(self, project_path: Path, initial_prompt: str = '', initial_agent_mode: str = '', initial_enable_thinking=None):  # [onboard-mainwin-v1]
        super().__init__()
        self.setObjectName('CraftwerkMainWindow')
        os.environ["CRAFTWERK_PROJECT_ROOT"] = str(project_path)
        os.environ["AGENTKERN_PROJECT_ROOT"] = str(project_path)  # the root the engine reads
        _register_exit_wait()
        self._initial_prompt = initial_prompt  # [onboard-mainwin-v1]
        self._initial_agent_mode = initial_agent_mode  # [onboard-mainwin-v1]
        self._initial_enable_thinking = initial_enable_thinking  # [onboard-mainwin-v1]
        from craftwerk.ui_qt.shared import incognito as _incog
        self.setWindowTitle(f"Craftwerk — {project_path.name}" + (" — incognito" if _incog.active() else ""))
        self.resize(1500, 1000)

        self.project_path = project_path
        self.app_config = AppConfig(project_path)

        # Agent runtime lives in its own controller (patch 18).
        # It owns chat_history, the agent thread, and the review
        # bridge; the window delegates send/clear/stop to it.
        from craftwerk.ui_qt.agent_controller import AgentSessionController
        self.agent_controller = AgentSessionController(self)
        # Back-compat alias: some code/tests reference window.review_bridge
        self.review_bridge = self.agent_controller.review_bridge
        # hotfix56: scrub stale selected_files — older builds wrote
        # a list of pre-M-001 paths (craftwerk/user/...) into the
        # project settings. Current code never reads it, so it's
        # just bloat. One-shot cleanup on startup.
        if "selected_files" in self.app_config.project_cfg.settings:
            self.app_config.project_cfg.settings.pop("selected_files", None)
            self.app_config.settings.pop("selected_files", None)
            try:
                self.app_config.save()
            except Exception:
                pass
        # hotfix57: scrub stale scripts_header_state — earlier hotfixes
        # briefly attached an 8-column model to the scripts tree, so a
        # blob saved during that window will fail restoreState() against
        # the current 4-column model. ScriptsPanel itself also detects
        # and discards a non-restorable blob, but doing it here is
        # cheaper than waiting for the panel to come up.
        try:
            import base64 as _b64s
            import struct as _stt
            blob = self.app_config.settings.get("scripts_header_state")
            if blob:
                raw = _b64s.b64decode(blob.encode("utf-8"))
                # Section count lives at offset 16 in QHeaderView's
                # saveState format. != 4 → stale.
                if len(raw) >= 20:
                    n = _stt.unpack(">I", raw[16:20])[0]
                    if n != 4:
                        self.app_config.settings.pop("scripts_header_state", None)
                        self.app_config.save()
        except Exception:
            pass
        self.project_context = SimpleProjectContext(project_path, self.app_config, host=self)
        self.script_runner = ScriptProcessManager()
        # chat_history now owned by agent_controller (patch 18)

        self.setup_ui()
        self.restore_layout()
        self.apply_global_styles()
        self.restore_active_tab()  # patch131

        # Setup global python logging into UI
        from agentkern.logger import setup_logging, log_queue
        from PySide6.QtCore import QTimer
        setup_logging()
        self.log_timer = QTimer(self)
        self.log_timer.timeout.connect(lambda: self.poll_logs(log_queue))
        self.log_timer.start(200)
        # patch29b: if an LLM server is already up (because we no longer
        # kill it on exit), say so in the System Log instead of silently
        # depending on it.
        try:
            import socket as _socket
            with _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM) as _s:
                _s.settimeout(0.3)
                if _s.connect_ex(("127.0.0.1", 8080)) == 0:
                    global_logs.append("System Log",
                        "[LLM] Reconnected to already-running server on :8080.")
                    try:
                        _mc837 = self.agent_controller._resolve_model_config()
                        _srv837 = None
                        from agentkern.compaction import resolve_server_window
                        _srv837 = resolve_server_window(_mc837)
                        if _srv837:
                            _cfg837 = _mc837.get("context_hard_limit") or 0
                            if _cfg837 and int(_cfg837) != _srv837:
                                global_logs.append("System Log",
                                    "[LLM] Context window MISMATCH: server n_ctx=%d, config=%d. Using server."
                                    % (_srv837, int(_cfg837)))
                            elif _cfg837:
                                global_logs.append("System Log",
                                    "[LLM] Context window OK: server n_ctx == config (%d)." % _srv837)
                            else:
                                global_logs.append("System Log",
                                    "[LLM] Context window: server n_ctx=%d (no config value)." % _srv837)
                    except Exception:
                        pass
        except Exception:
            pass
        # [onboard-mainwin-v1] Apply onboarding session settings if requested
        if self._initial_agent_mode:
            try:
                self.chat_panel.cmb_mode.setCurrentText(self._initial_agent_mode)
            except Exception:
                pass
        if self._initial_prompt:
            from PySide6.QtCore import QTimer as _QTimer
            def _send_initial():
                try:
                    _saved = self.app_config.settings.get("enable_thinking", True)
                    if self._initial_enable_thinking is not None:
                        self.app_config.settings["enable_thinking"] = bool(self._initial_enable_thinking)
                        try: self.chat_panel.cb_thinking.setChecked(bool(self._initial_enable_thinking))
                        except Exception: pass
                    self.chat_panel.input_box.setPlainText(self._initial_prompt)
                    self.send_message()
                    if self._initial_enable_thinking is not None:
                        # Restore the persisted global pref. The agent
                        # already captured the scoped value into its
                        # opts dict inside send_message.
                        self.app_config.settings["enable_thinking"] = _saved
                        try: self.chat_panel.cb_thinking.setChecked(bool(_saved))
                        except Exception: pass
                except Exception as _e:
                    global_logs.append("System Log",
                        f"[ONBOARD] failed to dispatch initial prompt: {_e}")
            _QTimer.singleShot(800, _send_initial)


    def poll_logs(self, lq):
        import time as _pt
        _s = _pt.time(); _n = 0
        while not lq.empty():
            msg = lq.get_nowait()
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", msg.strip())
            _n += 1
        _d = (_pt.time() - _s) * 1000
        if _d > 60:
            print(f"[FREEZE-PROBE] poll_logs: {_d:.0f}ms / {_n} msgs", flush=True)

    def apply_global_styles(self):
        # Delegates to main_window_styles.apply_global_styles
        # (extracted in patch 14). Kept as a method so all
        # existing self.apply_global_styles() call sites work.
        from craftwerk.ui_qt.main_window_styles import apply_global_styles
        apply_global_styles(self)

    def setup_ui(self):
        self._build_central_widgets()
        self._build_dock_panels()
        self._build_dock_titlebars()
        self._build_toolbar()

    def _build_central_widgets(self):
        # patch771: AnimatedDocks/GroupedDragging off (770 snap-hunt; no observed benefit)
        self.setDockOptions(QMainWindow.DockOption.AllowNestedDocks |
                            QMainWindow.DockOption.AllowTabbedDocks)
        self.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, QTabWidget.TabPosition.North)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)

        self.workspace = WorkspaceEditor(self.project_path, self.script_runner, self.app_config)
        self.settings_panel = SettingsPanel(self.app_config, self.apply_global_styles)

        self.central_tabs = QTabWidget()
        # patch104b: Workshop central tab — the project's instrument bench.
        from craftwerk.ui_qt.components.workshop import WorkshopPanel as _WorkshopPanel
        self.workshop_panel = _WorkshopPanel(self)
        self.central_tabs.addTab(self.workspace, "💻 editor")
        self.diff_panel = DiffPanel(self.app_config)
        self.central_tabs.addTab(self.diff_panel, "⚖️ diff")
        self.central_tabs.addTab(self.settings_panel, "⚙️ settings")
        # Status LEDs (LLM / backend / frontend) live in the top-right
        # corner of the tab bar — out of the way but always visible.
        # Status LEDs (LLM / backend / frontend / extras from services.json)
        # + Services dropdown sit together in the top-right tab corner.
        from PySide6.QtWidgets import QWidget as _QW, QHBoxLayout as _QHB
        self.status_leds = StatusLedRow(self, app_config=self.app_config, project_root=self.project_path)
        self.services_btn = ServicesButton(self.project_path, self)
        corner = _QW(self)
        corner_lay = _QHB(corner)
        corner_lay.setContentsMargins(0, 0, 0, 0)
        corner_lay.setSpacing(6)
        corner_lay.addWidget(self.services_btn)
        corner_lay.addWidget(self.status_leds)
        import os as _os  # 1077: debug-port badge, rightmost with corner gap
        import re as _re  # 1078: flags carry the truth on every launch path (cw, run.sh)
        _m = _re.search(r"--remote-debugging-port=(\d+)", _os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", ""))
        _dp = _m.group(1) if _m else _os.environ.get("CW_DEBUG_PORT")
        if _dp:
            from PySide6.QtWidgets import QLabel as _QL
            class _DbgLabel(_QL):  # 1079: click = copy tooltip to clipboard
                def mousePressEvent(self, ev):
                    from PySide6.QtWidgets import QApplication as _QA
                    from PySide6.QtCore import QTimer as _QT
                    _QA.clipboard().setText(self.toolTip())
                    self.setText("copied")
                    _QT.singleShot(1200, lambda: self.setText("debug"))
            _dbg = _DbgLabel("debug")
            _dbg.setCursor(Qt.CursorShape.PointingHandCursor)
            _dbg.setToolTip(
                "Debug mode active\n"
                "CDP (Chrome DevTools Protocol) on http://127.0.0.1:" + _dp + "\n"
                "JS eval into any web view: python tools/jseval.py '<expr>'\n"
                "List targets: python tools/jseval.py --list\n"
                "App PID: " + str(_os.getpid()) + "   (py-spy dump --pid <pid>)\n"
                "Run log: .craftwerk/logs/last_run.log\n"
                "Set by run.sh --debug / cw launcher; fresh launch required to change\n"
                "Click badge = copy this info")
            _dbg.setStyleSheet(f'color: {theme.WARN}; font-size: 10px; margin-right: 8px;')
            corner_lay.addWidget(_dbg)
        self.central_tabs.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        # WHY: children's minimumSizeHint (638px) hard-floored window shrink (PROBE737);
        # Ignored h-policy lets edge-resize compress central; content clips instead of blocking.
        _sp = self.central_tabs.sizePolicy()
        _sp.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.central_tabs.setSizePolicy(_sp)
        self.central_tabs.setMinimumWidth(120)
        self.setCentralWidget(self.central_tabs)

        # patch131: persist the active central tab. Save on change;
        # restore_active_tab() is called after setup_ui (see __init__).
        self.central_tabs.currentChanged.connect(self._on_central_tab_changed)
        # mouse thumb buttons step back and forward through the central tabs shown
        from craftwerk.ui_qt.shared.tab_history import ThumbNav
        self._thumb_nav = ThumbNav(self, self.central_tabs)  # filters this window's native window, never the app
        # patch429: arm the server-log file tail on the main-window path too
        # (428 armed it in the picker only; straight-to-project skipped it).
        from craftwerk.ui_qt.shared import llm_manager as _lm
        _lm.ensure_tail()


    def _build_dock_panels(self):
        # Docks with Explicit ObjectNames to fix State Serialization
        self.dock_explorer = QDockWidget("📁 explorer", self)
        self.dock_explorer.setObjectName("DockExplorer")
        self.explorer_panel = ExplorerPanel(self.project_path, self.app_config)
        self.dock_explorer.setWidget(self.explorer_panel)

        self.dock_chat = QDockWidget("✨ agent", self)
        self.dock_chat.setObjectName("DockChat")
        self.chat_panel = ChatPanel(self.app_config, self.send_message, project_root=self.project_path)
        self.chat_panel.stop_requested.connect(self._on_stop_clicked)
        self.chat_panel.clear_requested.connect(self.clear_chat)
        # r-052: new chat and the chats menu reach the controller, built after this panel
        self.chat_panel.new_chat_requested.connect(lambda: self.agent_controller.new_chat())
        self.chat_panel.switch_chat_requested.connect(lambda sid: self.agent_controller.switch_session(sid))
        self.chat_panel.chats_provider = lambda: self.agent_controller.list_chats()
        self.chat_panel.current_chat_id = lambda: self.agent_controller.chat_session_id
        self.dock_chat.setTitleBarWidget(self._make_agent_titlebar())
        self.dock_chat.setWidget(self.dock_chat.widget() or self.chat_panel)
        self.dock_chat.setWidget(self.chat_panel)
        # WHY: chat_panel children (button rows) floored the dock at 298 (PROBE737);
        # Ignored h-policy lets the right window edge compress the agent dock.
        _csp = self.chat_panel.sizePolicy()
        _csp.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.chat_panel.setSizePolicy(_csp)
        self.chat_panel.setMinimumWidth(120)

        self.dock_export = QDockWidget("📦 export", self)
        self.dock_export.setObjectName("DockExport")
        self.export_panel = ExportPanel(self)
        self.dock_export.setWidget(self.export_panel)

        self.dock_context = QDockWidget("📌 context presets", self)
        self.dock_context.setObjectName("DockContext")
        self.context_panel = ContextPanel(self.project_path, self.app_config)
        self.dock_context.setWidget(self.context_panel)
        # hotfix52: presets→explorer. Whenever the user toggles
        # presets in the Context Panel, replace the explorer's file
        # selection with the union of all checked presets. Without
        # this wire, the panel emitted the signal but nothing
        # listened — checking a preset visually did nothing.
        self.context_panel.presets_changed.connect(
            lambda files: self.project_context._apply_selection(
                sorted(files), "replace")
        )

        self.dock_scripts = QDockWidget("📜 scripts", self)
        self.dock_scripts.setObjectName("DockScripts")
        self.scripts_panel = ScriptsPanel(self.project_path, self.app_config)
        self.scripts_panel.script_selected.connect(lambda p: [self.workspace.load_script(p), self.central_tabs.setCurrentWidget(self.workspace)])
        self.dock_scripts.setWidget(self.scripts_panel)

        self.dock_favorites = QDockWidget("⭐ favorites", self)
        self.dock_favorites.setObjectName("DockFavorites")
        self.favorites_panel = FavoritesPanel(self.project_path, self.app_config)
        self.favorites_panel.open_requested.connect(lambda p: [self.workspace.load_script(p), self.central_tabs.setCurrentWidget(self.workspace)])
        # hotfix50: type-aware double-click on presets/preset-folders
        self.favorites_panel.load_preset_requested.connect(self._load_preset_from_favorites)
        self.favorites_panel.load_preset_dir_requested.connect(self._load_preset_folder_from_favorites)
        self.dock_favorites.setWidget(self.favorites_panel)

        self.dock_logs = QDockWidget("📟 terminals & logs", self)
        self.dock_logs.setObjectName("DockLogs")
        self.logs_panel = LogsPanel(self)
        self.dock_logs.setWidget(self.logs_panel)

        self.activity_panel = ActivityPanel(  # r-047: lenses over this chat session's spine
            self.project_path,
            session_fn=lambda: getattr(getattr(self, "agent_controller", None), "chat_session_id", "qt_session"))
        # patch104b: add the Workshop tab now (central_tabs + workshop_panel
        # both exist) and mount ActivityPanel as its first section instead of
        # the bottom dock.
        self.central_tabs.addTab(self.workshop_panel, "Workshop")
        # patch349: Snapshots central tab — state-navigation (B1).
        from craftwerk.ui_qt.components.snapshots_panel import SnapshotsPanel as _SnapshotsPanel
        self.snapshots_panel = _SnapshotsPanel(self.agent_controller, self.app_config, self)
        self.central_tabs.addTab(self.snapshots_panel, "Snapshots")
        # patch352: Library tab — read-only product help over docs/help/.
        from craftwerk.ui_qt.components.library import LibraryPanel as _LibraryPanel
        self.library_panel = _LibraryPanel(self.app_config, self)
        self.central_tabs.addTab(self.library_panel, "Library")
        # r-113: Store tab - a read-only browser over the engine's store (findings and raw tables).
        from craftwerk.ui_qt.components.store_browser import StoreBrowserPanel as _StoreBrowserPanel
        self.store_panel = _StoreBrowserPanel(self.app_config, self)
        self.central_tabs.addTab(self.store_panel, "Store")
        def _spine_changed(*_):  # r-098: both re-read at every show; a shown one follows the chat's writes
            for _p in (self.activity_panel, self.store_panel):
                if _p.isVisible():
                    _p.refresh()
        self.agent_controller.spine_changed.connect(_spine_changed)
        # wire confirm() 'Learn more' links to open the Library at a topic.
        from craftwerk.ui_qt.shared.confirm import set_help_link_handler as _set_help
        def _open_help(anchor):
            self.library_panel.open_topic(anchor)
            self.central_tabs.setCurrentWidget(self.library_panel)
        _set_help(_open_help)
        # patch106: active-context files panel — the eviction engine made
        # visible. Built here (workshop_panel + controller both exist) and
        # handed to the controller so its refresh/evict/restore can reach it.
        from craftwerk.ui_qt.components.active_files import ActiveFilesPanel as _ActiveFilesPanel
        self.active_files_panel = _ActiveFilesPanel(self.agent_controller, self)
        self.agent_controller.active_files_panel = self.active_files_panel
        pass  # patch460: Context files added below in display order
        # patch194b: skill-span lens — one row per use_skill activation, files
        # + tools attributed by seq span. Reads via the controller.
        from craftwerk.ui_qt.components.skill_panel import SkillSpanPanel as _SkillSpanPanel
        self.skill_panel = _SkillSpanPanel(self.agent_controller, self)
        self.agent_controller.skill_panel = self.skill_panel
        pass  # patch460: Skill log added below in display order
        # patch456: skill store LEFT of the skill log (F10).
        from craftwerk.ui_qt.components.skill_store import SkillStorePanel as _SkillStorePanel
        self.skill_store_panel = _SkillStorePanel(self.agent_controller, self)
        pass  # patch460: Skill store added below in display order
        try:
            self.skill_store_panel.refresh()
        except Exception:
            pass


        from craftwerk.ui_qt.components.token_inspector import TokenInspectorPanel as _TokenInspectorPanel
        self.token_inspector = _TokenInspectorPanel(self.agent_controller, self)
        self.agent_controller.token_inspector = self.token_inspector
        pass  # patch460: Token Inspector added below in display order
        try:
            self.token_inspector.refresh()
        except Exception:
            pass
        try:
            self.skill_panel.refresh()
        except Exception:
            pass
        try:
            self.active_files_panel.refresh()
        except Exception:
            pass

        # patch454: activity row moved to the BOTTOM of the workshop stack.
        # patch460: ONE place owns the Workshop display order.
        self.workshop_panel.add_section("Context files", self.active_files_panel)
        self.workshop_panel.add_section("Token Inspector", self.token_inspector)
        self.workshop_panel.add_section("Skill store", self.skill_store_panel)
        self.workshop_panel.add_section("Recent activity", self.activity_panel)
        self.workshop_panel.add_section("Skill log", self.skill_panel, beside="Recent activity")

        self.dock_approval = QDockWidget("⏳ pending approvals", self)
        self.dock_approval.setObjectName("DockApproval")
        self.approval_panel = ApprovalQueuePanel(self)
        self.dock_approval.setWidget(self.approval_panel)

        self.dock_terminal = QDockWidget("⌨ terminal input", self)
        self.dock_terminal.setObjectName("DockTerminal")
        self.terminal_panel = TerminalPanel(self.project_path, self.app_config)
        self.dock_terminal.setWidget(self.terminal_panel)
        # Header amber when items appear — also bump the dock title.
        self.approval_panel.count_changed.connect(
            lambda n: self.dock_approval.setWindowTitle(
                f"⏳ Pending Approvals ({n})" if n > 0 else "⏳ pending approvals"
            )
        )

        # Layout Placements
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_explorer)

        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_chat)
        self.splitDockWidget(self.dock_chat, self.dock_export, Qt.Orientation.Vertical)

        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_context)
        self.splitDockWidget(self.dock_context, self.dock_scripts, Qt.Orientation.Horizontal)

        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_terminal)
        self.splitDockWidget(self.dock_context, self.dock_terminal, Qt.Orientation.Vertical)

        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_logs)
        self.splitDockWidget(self.dock_terminal, self.dock_logs, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.dock_logs, self.dock_approval)
        
        # Completely remove the native titlebar for the Terminal
        self.dock_terminal.setTitleBarWidget(QWidget())
    def _build_dock_titlebars(self):
        # Smart dynamic dock titlebars (SlimDockTitleBar lives in
        # main_window_layout.py since patch 19).
        from craftwerk.ui_qt.main_window_layout import SlimDockTitleBar
        if not hasattr(self, '_title_bars'): self._title_bars = []

        def apply_slim_title(dock):
            bar = SlimDockTitleBar(dock, self)
            dock.setTitleBarWidget(bar)
            self._title_bars.append(bar)

        for d in [self.dock_explorer, self.dock_context, self.dock_scripts,
                  self.dock_favorites, self.dock_logs,
                  self.dock_approval, self.dock_export, self.dock_terminal]:
            apply_slim_title(d)

        # Polling timer to dynamically hide titles when tabbed
        from PySide6.QtCore import QTimer
        self._tab_poll_timer = QTimer(self)
        def poll_tabs():
            for b in getattr(self, '_title_bars', []):
                if hasattr(b, 'update_state'): b.update_state()
        self._tab_poll_timer.timeout.connect(poll_tabs)
        self._tab_poll_timer.start(500)

    def _build_toolbar(self):
        self.toolbar = QToolBar("main toolbar")
        self.toolbar.setObjectName("MainToolbar")
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)

        for dock in [self.dock_explorer, self.dock_context, self.dock_scripts, self.dock_favorites, self.dock_chat,
                     self.dock_export, self.dock_logs, self.dock_approval, self.dock_terminal]:
            dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetFloatable | QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetClosable)
            self.toolbar.addAction(dock.toggleViewAction())

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(spacer)
                # [onboard-mainwin-v1] "📁 Projects" — re-open the picker without quitting
        btn_projects = QPushButton("📁 projects")
        btn_projects.setStyleSheet(f'background: {theme.HAIRLINE}; padding: 5px;')
        btn_projects.setToolTip("Switch to another project")
        btn_projects.clicked.connect(self._switch_project)
        self.toolbar.addWidget(btn_projects)

        btn_save_state = QPushButton("💾 save layout")
        btn_save_state.setStyleSheet(f'background: {theme.HAIRLINE}; padding: 5px;')
        btn_save_state.clicked.connect(self.save_layout)
        self.toolbar.addWidget(btn_save_state)


        from PySide6.QtWidgets import QComboBox as _QComboBox
        from craftwerk.ui_qt.shared import load_projects as _load_projects
        self._restart_target = None
        self.restart_combo = _QComboBox()
        self.restart_combo.setStyleSheet(f'background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; padding: 4px; font-size: 11px;')
        self.restart_combo.setToolTip("Choose what the restart button opens.")
        self.restart_combo.addItem("⟳ last loaded", None)
        self.restart_combo.addItem("📁 project picker…", "__picker__")
        try:
            for _p in _load_projects():
                self.restart_combo.addItem(_p["name"], _p["path"])
        except Exception:
            pass
        self.restart_combo.currentIndexChanged.connect(
            lambda _i: setattr(self, "_restart_target", self.restart_combo.currentData()))
        self.toolbar.addWidget(self.restart_combo)
        btn_restart = QPushButton("restart")  # WHY: glyphs dropped (747-750 baseline class)
        btn_restart.setStyleSheet(f'background: {theme.HAIRLINE}; padding: 5px;')
        btn_restart.clicked.connect(self._do_restart)
        self.toolbar.addWidget(btn_restart)

        btn_quit = QPushButton("⏻ quit")
        btn_quit.setStyleSheet(f'background: {theme.HAIRLINE}; padding: 5px; color: {theme.BAD};')
        btn_quit.clicked.connect(self.close)
        self.toolbar.addWidget(btn_quit)

        # [polish-r3-wheel-mw]
        try:
            from craftwerk.ui_qt.shared import _install_wheel_filter_globally
            _install_wheel_filter_globally(self, self.app_config)
        except Exception as _e:
            global_logs.append('System Log', '[WHEEL] install failed: ' + str(_e))



    def _on_stop_clicked(self):
        self.agent_controller._on_stop_clicked()

    def _resolve_model_config(self):
        return self.agent_controller._resolve_model_config()

    def _on_agent_confirm(self, message):
        return self.agent_controller._on_agent_confirm(message)

    def _on_agent_review(self, path, orig, prop, tool_name, resolve_cb):
        return self.agent_controller._on_agent_review(path, orig, prop, tool_name, resolve_cb)

    @Slot(str, str, str, str, object)
    def _handle_review_main_thread(self, path, orig, prop, tool_name, resolve_cb):
        return self.agent_controller._handle_review_main_thread(path, orig, prop, tool_name, resolve_cb)

    @Slot()
    def send_message(self):
        self.agent_controller.send_message()


    def _load_preset_from_favorites(self, json_path: str):
        from craftwerk.ui_qt.main_window_presets import load_preset_from_favorites
        load_preset_from_favorites(self, json_path)

    @Slot(str)
    def _load_preset_folder_from_favorites(self, folder_path: str):
        from craftwerk.ui_qt.main_window_presets import load_preset_folder_from_favorites
        load_preset_folder_from_favorites(self, folder_path)

    @Slot()
    def clear_chat(self):
        self.agent_controller.clear_chat()

    @Slot(object)
    def handle_agent_event(self, event):
        self.agent_controller.handle_agent_event(event)


    def save_layout(self):
        from craftwerk.ui_qt.main_window_layout import save_layout
        save_layout(self)

    def _on_central_tab_changed(self, idx):
        try:
            self.app_config.settings["active_central_tab"] = int(idx)
            self.app_config.save()
        except Exception:
            pass


    def restore_active_tab(self):
        try:
            idx = int(self.app_config.settings.get(
                "active_central_tab", 0))
            if 0 <= idx < self.central_tabs.count():
                self.central_tabs.setCurrentIndex(idx)
        except Exception:
            pass


    @Slot()

    # --- patch592: process re-exec (the ONLY restart mechanism) ---
    def _reexec(self, project_path):
        """Replace this process via os.execv so edited code actually reloads.
        closeEvent (save_layout, shutdown) runs via close() BEFORE exec."""
        import subprocess, sys as _sys
        self._is_switching = True   # closeEvent: keep llm alive across restart
        self.close()
        run_py = Path(__file__).resolve().parents[3] / "run.py"
        argv = [_sys.executable, str(run_py), "--project", str(project_path)]
        if "--debug" in _sys.argv:
            argv.append("--debug")
        # 932: detached child; old proc exits -> WebEngine frees the debug port (931 scar:
        # never poll a socket we still hold). Child waits for the port (main.py).
        from craftwerk.ui_qt.shared import incognito as _incog
        subprocess.Popen(argv, start_new_session=True, env=_incog.child_env())  # r-095: a re-open is persistent
        from PySide6.QtWidgets import QApplication
        QApplication.quit()

    def _do_restart(self):
        target = getattr(self, "_restart_target", None)
        if target == "__picker__":
            self._switch_project()
            return
        self._reexec(target if target else self.project_path)

    def _switch_project(self):  # [onboard-mainwin-v1]
        """Re-open the project picker. If the user picks a different project
        (or the same one with onboarding), close this window and spawn a new
        one. If they cancel, do nothing."""
        from craftwerk.ui_qt.project_picker import WelcomeWindow
        from PySide6.QtWidgets import QDialog
        picker = WelcomeWindow()
        if picker.exec() != QDialog.DialogCode.Accepted or not picker.selected_path:
            return
        # patch592: re-exec into the picked project (fresh process; picker
        # prompt/mode extras are a picker-launch feature, not a restart one).
        self._reexec(picker.selected_path)

    def closeEvent(self, event):
        self.save_layout()
        s = self.app_config.settings
        is_switching = getattr(self, "_is_switching", False)

        if s.get("shutdown_kill_scripts", True):
            self.script_runner.stop_script()

        if not is_switching and s.get("shutdown_kill_llm", False):
            from craftwerk.ui_qt.shared import llm_manager
            llm_manager.stop_server()

        if s.get("shutdown_kill_services", True) and hasattr(self, "services_btn"):
            for name in list(self.services_btn._procs.keys()):
                self.services_btn._stop_service(name)

        # patch502: wait out every running QThread, bounded, since Qt aborts a process exiting under a live one
        wait_for_threads(CLOSE_THREAD_WAIT_S)
        event.accept()

    def restore_layout(self):
        from craftwerk.ui_qt.main_window_layout import restore_layout
        restore_layout(self)

    def _make_agent_titlebar(self):
        from craftwerk.ui_qt.main_window_layout import make_agent_titlebar
        return make_agent_titlebar(self)
