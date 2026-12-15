"""The Shutdown and Debug sections: debug channels and the Docker sandbox."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton

from craftwerk.ui_qt.shared import global_logs, theme


class SystemMixin:
    """The system part of SettingsPanel."""

    def _build_debug_channels_group(self, sec):
        """One checkbox per registered debug channel: saves {channel: bool} under app_config['debug_channels'],
        and mirrors each toggle into the live debug._ENABLED set, so it takes effect at once."""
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

    def build_shutdown_section(self):
        sec = self.create_section("App Shutdown Behavior")

        lbl = QLabel("When closing Craftwerk (via Quit or the X button):")
        lbl.setStyleSheet(f"color: {theme.FG_MUTE}; margin-bottom: 5px;")
        sec.addWidget(lbl)

        self.cb_kill_llm = QCheckBox("Shut down LLM Server on exit")
        # default OFF so the server survives app restarts; the
        # box still lets you opt back into killing it on exit.
        self.cb_kill_llm.setChecked(self.app_config.settings.get("shutdown_kill_llm", False))
        self.cb_kill_llm.toggled.connect(
            lambda v: [self.app_config.settings.update({"shutdown_kill_llm": v}), self.app_config.save()]
        )
        sec.addWidget(self.cb_kill_llm)

        self.cb_kill_svc = QCheckBox("Shut down Project Services (backend/frontend)")
        self.cb_kill_svc.setChecked(self.app_config.settings.get("shutdown_kill_services", True))
        self.cb_kill_svc.toggled.connect(
            lambda v: [self.app_config.settings.update({"shutdown_kill_services": v}), self.app_config.save()]
        )
        sec.addWidget(self.cb_kill_svc)

        self.cb_kill_scripts = QCheckBox("Stop running Scripts")
        self.cb_kill_scripts.setChecked(self.app_config.settings.get("shutdown_kill_scripts", True))
        self.cb_kill_scripts.toggled.connect(
            lambda v: [self.app_config.settings.update({"shutdown_kill_scripts": v}), self.app_config.save()]
        )
        sec.addWidget(self.cb_kill_scripts)

        note = QLabel(
            "Note: If you choose not to shut them down, they will continue running in the background\n(though logs will no longer be captured). You may see a harmless 'QProcess Destroyed' warning."
        )
        note.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 10px; margin-top: 5px;")
        sec.addWidget(note)

    def build_debug_section(self):
        # [polish-r3-settings] cleaned debug section
        sec = self.create_section("Debug Tools")

        self._build_debug_channels_group(sec)

        row = QHBoxLayout()
        btn_reset = QPushButton("↺ Reset Warning Flags")
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset.setStyleSheet(
            f"QPushButton {{ background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; padding: 5px 10px; border-radius: 4px; font-size: 11px; }} QPushButton:hover  {{ background: {theme.BORDER_RAISED}; color: {theme.FG_BRIGHT}; }} QPushButton:pressed{{ background: {theme.EDITOR_BG}; padding-top: 6px; padding-bottom: 4px; }}"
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
            self._docker_status_lbl.setStyleSheet(f"color: {theme.GOOD}; font-size: 11px; padding: 4px 6px;")
            self._docker_start_btn.setVisible(False)
            self._docker_stop_btn.setVisible(True)
            self._docker_build_btn.setVisible(True)
            self._docker_remove_btn.setVisible(True)
        elif state == "down":
            self._docker_status_lbl.setText("● Docker is installed but the daemon is not running")
            self._docker_status_lbl.setStyleSheet(f"color: {theme.WARN}; font-size: 11px; padding: 4px 6px;")
            self._docker_start_btn.setVisible(True)
            self._docker_stop_btn.setVisible(False)
            self._docker_build_btn.setVisible(False)
            self._docker_remove_btn.setVisible(False)
        else:
            self._docker_status_lbl.setText("● Docker is not installed — agent will run on the host")
            self._docker_status_lbl.setStyleSheet(f"color: {theme.BAD}; font-size: 11px; padding: 4px 6px;")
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
            self._docker_status_lbl.setStyleSheet(f"color: {theme.BAD}; font-size: 11px; padding: 4px 6px;")

    def _build_docker_image(self):
        from craftwerk.ui_qt.shared import system_ops as so

        self._docker_build_btn.setText("Building...")
        self._docker_build_btn.setEnabled(False)
        so.run_system_op(
            so.docker_build_argv(),
            so.BUILD_TIMEOUT_S,
            lambda res: so.show_op_result(self._docker_build_btn, res, "✓ Built", "🔨 Build Image"),
            stdin=so.DOCKERFILE,
        )

    def _remove_docker_image(self):
        from craftwerk.ui_qt.shared import system_ops as so

        self._docker_remove_btn.setText("Removing...")
        self._docker_remove_btn.setEnabled(False)
        so.run_system_op(
            so.docker_remove_argv(),
            so.REMOVE_TIMEOUT_S,
            lambda res: so.show_op_result(self._docker_remove_btn, res, "✓ Removed", "🗑 Remove Image"),
        )
