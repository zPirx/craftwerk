"""Terminal input panel — persistent bash session."""
import re
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QObject, QEvent, Slot
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QPlainTextEdit, QComboBox, QLabel, QSizePolicy, QMenu, QCheckBox
)

from dev_center.ui_qt.shared import global_logs
from dev_center.utils.helpers import DarkDialog

class TerminalInputFilter(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                return False
            obj.parentWidget().run_command()
            return True
        return False

class PasteRunEdit(QPlainTextEdit):
    def __init__(self, panel):
        super().__init__()
        self._panel = panel
    def insertFromMimeData(self, source):
        super().insertFromMimeData(source)
        try:
            if self._panel.cb_autosend.isChecked():
                self._panel.run_command()
        except Exception:
            pass


class TerminalPanel(QWidget):
    def __init__(self, project_path, app_config):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.project_path = Path(project_path)
        self.app_config = app_config
        self.ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Toolbar
        toolbar_w = QWidget()
        toolbar_w.setStyleSheet("background-color: #161b22; border: none;")
        toolbar = QHBoxLayout(toolbar_w)
        toolbar.setContentsMargins(12, 6, 12, 6)
        
        lbl_env = QLabel("Env:")
        lbl_env.setStyleSheet("color: #8b949e; font-size: 11px;")
        toolbar.addWidget(lbl_env)
        
        self.env_combo = QComboBox()
        self.env_combo.setMinimumWidth(180)
        self.env_combo.setStyleSheet("background: #0d1117; color: #d4d4d4; border: 1px solid #2d2d2d; padding: 2px; font-size: 11px;")
        self._load_envs()
        self.env_combo.currentTextChanged.connect(self.restart_shell)
        toolbar.addWidget(self.env_combo)
        
        btn_add_env = QPushButton("＋ add")
        btn_add_env.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_env.setStyleSheet("QPushButton { color: #8b949e; background: transparent; border: none; font-size: 11px; font-weight: bold; padding: 2px 4px; margin-top: 1px;} QPushButton:hover { color: #79c0ff; }")
        btn_add_env.clicked.connect(self._add_env)
        toolbar.addWidget(btn_add_env)

        btn_rem_env = QPushButton("－ del")
        btn_rem_env.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rem_env.setStyleSheet("QPushButton { color: #8b949e; background: transparent; border: none; font-size: 11px; font-weight: bold; padding: 2px 4px; margin-top: 1px;} QPushButton:hover { color: #f85149; }")
        btn_rem_env.clicked.connect(self._delete_env)
        toolbar.addWidget(btn_rem_env)

        toolbar.addStretch()

        btn_restart = QPushButton("↻")
        btn_restart.setToolTip("Restart background bash session")
        btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_restart.setStyleSheet("QPushButton { color: #8b949e; background: transparent; border: none; font-size: 13px; font-weight: bold; padding: 2px 4px; margin-top: 1px;} QPushButton:hover { color: #d4d4d4; }")
        btn_restart.clicked.connect(lambda: self.restart_shell(self.env_combo.currentText()))
        toolbar.addWidget(btn_restart)

        layout.addWidget(toolbar_w)

        # Input View
        in_wrap = QWidget()
        in_wrap.setStyleSheet("background: #1e1e1e;")
        in_lay = QVBoxLayout(in_wrap)
        in_lay.setContentsMargins(5, 5, 5, 5)
        
        self.cb_autosend = QCheckBox("auto-send")
        self.cb_autosend.setToolTip("Auto-run pasted text immediately.")
        self.cb_autosend.setStyleSheet("QCheckBox { color: #8b949e; font-size: 11px; spacing: 4px; } QCheckBox:hover { color: #d4d4d4; }")
        self.cb_autosend.setChecked(bool(self.app_config.settings.get("terminal_autosend", False)))
        self.cb_autosend.toggled.connect(self._on_autosend_toggled)

        self.input_view = PasteRunEdit(self)
        self.input_view.setMinimumHeight(60)
        self.input_view.setStyleSheet("background: #0d1117; color: #d4d4d4; border: 1px solid #2d2d2d; border-radius: 3px; font-family: 'DejaVu Sans Mono', monospace; font-size: 13px;")
        self.input_view.setPlaceholderText("Enter command (Shift+Enter for newline, Enter to run)...")
        
        self.input_filter = TerminalInputFilter()
        self.input_view.installEventFilter(self.input_filter)
        self.input_view.setParent(in_wrap)
        in_wrap.run_command = self.run_command
        
        in_lay.addWidget(self.input_view)
        send_row = QHBoxLayout()
        send_row.setContentsMargins(0, 2, 0, 0)
        send_row.addWidget(self.cb_autosend)
        send_row.addStretch()
        self.btn_send = QPushButton("send")
        self.btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send.setStyleSheet("QPushButton { background: transparent; color: #3fb950; font-weight: bold; border: none; font-size: 11px; padding: 2px 6px; } QPushButton:hover { color: #56d364; }")
        self.btn_send.clicked.connect(self.run_command)
        send_row.addWidget(self.btn_send)
        in_lay.addLayout(send_row)
        layout.addWidget(in_wrap)

        self.process = None
        self.restart_shell(self.env_combo.currentText())

    def _load_envs(self):
        envs = self.app_config.settings.get("saved_envs", ["source venv/bin/activate"])
        self.env_combo.blockSignals(True)
        self.env_combo.clear()
        self.env_combo.addItem("None (Default shell)")
        for env in envs:
            self.env_combo.addItem(env)
        
        last_env = self.app_config.settings.get("last_env", "None (Default shell)")
        if last_env in envs or last_env == "None (Default shell)":
            self.env_combo.setCurrentText(last_env)
        self.env_combo.blockSignals(False)

    def _add_env(self):
        text = DarkDialog.askstring(self, "Add Environment", "Enter activation command (e.g. source venv/bin/activate):")
        if text and text.strip():
            envs = self.app_config.settings.get("saved_envs", ["source venv/bin/activate"])
            if text.strip() not in envs:
                envs.append(text.strip())
                self.app_config.settings["saved_envs"] = envs
                self.app_config.save()
                self._load_envs()
                self.env_combo.setCurrentText(text.strip())

    def _delete_env(self):
        env = self.env_combo.currentText()
        if env == "None (Default shell)": return
        envs = self.app_config.settings.get("saved_envs", ["source venv/bin/activate"])
        if env in envs:
            envs.remove(env)
            self.app_config.settings["saved_envs"] = envs
            self.app_config.save()
            self._load_envs()
            self.restart_shell(self.env_combo.currentText())

    def restart_shell(self, env_cmd=None):
        if self.process:
            try:
                self.process.readyReadStandardOutput.disconnect()
            except: pass
            self.process.kill()
            self.process.deleteLater()
            self.process = None
        
        if env_cmd is None or isinstance(env_cmd, int):
            env_cmd = self.env_combo.currentText()
            
        self.app_config.settings["last_env"] = env_cmd
        self.app_config.save()
        
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.project_path))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.on_output)
        
        # Use standard non-interactive bash. It doesn't echo and has no prompt!
        self.process.start("/bin/bash", [])
        global_logs.append("System Log", f"[TERMINAL] Restarted bash session (env: {env_cmd})")

        
        if env_cmd and env_cmd != "None (Default shell)":
            self.process.write((env_cmd + "\n").encode("utf-8"))

    @Slot()
    def on_output(self):
        data = self.process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        clean_data = self.ansi_escape.sub('', data)
        if clean_data:
            global_logs.append("Execution Output", clean_data)

    def _on_autosend_toggled(self, v):
        self.app_config.settings["terminal_autosend"] = bool(v)
        self.app_config.save()

    def run_command(self):
        cmd = self.input_view.toPlainText().strip()
        if not cmd:
            return
        # patch162: never write into a dead/restarting shell — that race
        # surfaced pasted text in the input box (autosend off) intermittently.
        from PySide6.QtCore import QProcess as _QProc
        if self.process is None or \
                self.process.state() != _QProc.ProcessState.Running:
            global_logs.append("System Log",
                "[TERMINAL] shell not ready — command not sent.")
            return
        global_logs.append("Execution Output", "\fSTART_EXECUTION\f")
        if self.app_config.settings.get("echo_terminal_commands", True):
            global_logs.append("Execution Output", f"\n$ {cmd}\n")
        # clear only after a successful write so a failed send leaves the
        # text in place rather than silently vanishing.
        if self.process.write((cmd + "\n").encode("utf-8")) != -1:
            self.input_view.clear()
