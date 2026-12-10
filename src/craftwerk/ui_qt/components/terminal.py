"""Terminal input panel — persistent bash session."""
import re
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QObject, QEvent, Slot
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QPlainTextEdit, QComboBox, QLabel, QSizePolicy, QMenu, QCheckBox
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from craftwerk.utils.helpers import DarkDialog

HISTORY_RING_SIZE = 50  # sealed commands kept, each {cmd, output, rc}

def _shell_argv():
    """The app terminal shell: bash with no rc of its own; SHELL_INIT loads the user's ~/.bashrc after it starts."""
    return ["/bin/bash", "--norc", "--noprofile"]


# the first line the shell reads: rc output is discarded so none reaches the sentinel stream, and the prompt the rc
# sets is silenced again
SHELL_INIT = "[ -f ~/.bashrc ] && source ~/.bashrc >/dev/null 2>&1; PS1=''; PS2=''; PROMPT_COMMAND=''\n"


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
            # 1087: autosend NEVER auto-fires into a BUSY terminal - a pasted
            # COMMAND would become a waiting read's answer (live-hit). Paste
            # stays in the box; explicit Enter is the only stdin trigger.
            if getattr(self._panel, "busy", False):
                return
            if self._panel.cb_autosend.isChecked():
                self._panel.run_command()
        except Exception:
            pass


_active_terminal = None  # 591e: logs-panel pager seam


class TerminalPanel(QWidget):
    def __init__(self, project_path, app_config):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.project_path = Path(project_path)
        self.app_config = app_config
        # patch591: state machine + history ring
        self.busy = False
        self._history_ring = []          # sealed: {cmd, output, rc}
        self._hist_pos = -1      # -1 = live tail
        self._cur = None         # accumulating {cmd, output}
        self.ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Toolbar
        toolbar_w = QWidget()
        toolbar_w.setStyleSheet(f'background-color: {theme.BG_HEADER}; border: none;')
        toolbar = QHBoxLayout(toolbar_w)
        toolbar.setContentsMargins(12, 4, 12, 4)
        toolbar.setSpacing(4)  # patch599
        
        
        self.env_combo = QComboBox()
        self.env_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.env_combo.setMinimumContentsLength(14)  # patch658: wider env display
        self.env_combo.setMinimumWidth(70)
        from PySide6.QtWidgets import QSizePolicy as _SP
        self.env_combo.setSizePolicy(_SP.Policy.Expanding, _SP.Policy.Fixed)
        self.env_combo.setStyleSheet(f'background: {theme.BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; padding: 2px; font-size: 11px;')
        self._load_envs()
        self.env_combo.currentTextChanged.connect(self.restart_shell)
        toolbar.addWidget(self.env_combo)
        
        btn_add_env = QPushButton("add")  # patch656: text-only, color=meaning
        btn_add_env.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_env.setStyleSheet(f'QPushButton {{ color: {theme.GOOD}; background: transparent; border: none; font-size: 11px; font-weight: bold; padding: 2px 3px;}} QPushButton:hover {{ color: {theme.GOOD_HOVER}; }}')
        btn_add_env.clicked.connect(self._add_env)
        btn_add_env.setToolTip("Add a new environment command")  # patch619
        toolbar.addWidget(btn_add_env)

        btn_rem_env = QPushButton("del")  # patch656: text-only
        btn_rem_env.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rem_env.setStyleSheet(f'QPushButton {{ color: {theme.BAD}; background: transparent; border: none; font-size: 11px; font-weight: bold; padding: 2px 3px;}} QPushButton:hover {{ color: {theme.BAD_HOVER}; }}')
        btn_rem_env.clicked.connect(self._delete_env)
        btn_rem_env.setToolTip("Delete the selected environment")  # patch619
        # patch599b: fullwidth-glyph baseline drift - pin height + VCenter
        from PySide6.QtCore import Qt as _Qt599b
        for _b in (btn_add_env, btn_rem_env):
            _b.setFixedHeight(18)  # patch656: height only; width = content
            _b.setStyleSheet(_b.styleSheet().replace("padding: 2px 4px;", "padding: 0px;"))
        toolbar.removeWidget(btn_add_env)
        from PySide6.QtWidgets import QHBoxLayout as _QHB619  # patch619
        _env_btns = _QHB619()
        _env_btns.setContentsMargins(0, 0, 0, 0)
        _env_btns.setSpacing(0)  # patch654: tightest +add/-del gap
        _env_btns.addWidget(btn_add_env, 0, _Qt599b.AlignmentFlag.AlignVCenter)
        _env_btns.addWidget(btn_rem_env, 0, _Qt599b.AlignmentFlag.AlignVCenter)
        toolbar.addLayout(_env_btns)

        # patch591: busy LED + history pager
        self.led = QLabel("\u25cf")
        self.led.setToolTip("green = shell idle, red = command running")
        self.led.setStyleSheet(f'color: {theme.GOOD}; font-size: 12px; padding: 0 4px;')
        # patch596: LED sits RIGHT of the pager (addWidget moved below)
        # patch595: match the 594 output-panel pager look
        self.btn_hist_prev = QPushButton("\u2039")
        self.btn_hist_next = QPushButton("\u203a")
        self.lbl_hist = QLabel("")
        for b in (self.btn_hist_prev, self.btn_hist_next):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedSize(20, 18)  # patch599
            b.setStyleSheet(f'QPushButton {{ background: {theme.BG_RAISED}; color: {theme.FG_MUTE}; border: none; padding: 0px; }} QPushButton:hover {{ color: {theme.LINK_ALT}; }}')
        self.lbl_hist.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 10px; padding: 0 2px;')
        self.btn_hist_prev.clicked.connect(lambda: self._hist_nav(-1))
        self.btn_hist_next.clicked.connect(lambda: self._hist_nav(+1))
        toolbar.addSpacing(2)  # patch597
        from PySide6.QtCore import Qt as _Qt599
        for _w in (self.btn_hist_prev, self.lbl_hist, self.btn_hist_next):
            toolbar.addWidget(_w, 0, _Qt599.AlignmentFlag.AlignVCenter)  # patch599
        toolbar.addWidget(self.led, 0, _Qt599.AlignmentFlag.AlignVCenter)  # patch596/599
        self._hist_update_label()

        toolbar.addStretch()

        btn_restart = QPushButton("↻")
        btn_restart.setToolTip("Restart background bash session")
        btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_restart.setStyleSheet(f'QPushButton {{ color: {theme.FG_MUTE}; background: transparent; border: none; font-size: 13px; font-weight: bold; padding: 2px 4px; margin-top: 1px;}} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}')
        btn_restart.clicked.connect(lambda: self.restart_shell(self.env_combo.currentText()))
        toolbar.addWidget(btn_restart)

        # patch639: responsive header - squish spacing + shrink dropdown when narrow
        self._tb_lay = toolbar
        self._tb_w = toolbar_w
        _orig_rz = toolbar_w.resizeEvent
        def _tb_resize(e, _o=_orig_rz):
            _o(e)
            avail = e.size().width()
            nat = self._tb_lay.sizeHint().width()
            narrow = avail < nat
            self._tb_lay.setSpacing(1 if narrow else 4)
            if narrow:
                pass  # PROBE768: self.env_combo.setMinimumWidth(40)
                self.env_combo.setSizePolicy(_SP.Policy.Preferred, _SP.Policy.Fixed)
            else:
                self.env_combo.setMinimumWidth(70)
                self.env_combo.setSizePolicy(_SP.Policy.Expanding, _SP.Policy.Fixed)
        toolbar_w.resizeEvent = _tb_resize
        # patch766: children min-hints must not floor the dock (629-638 clamp class)
        toolbar_w.setSizePolicy(_SP.Policy.Ignored, _SP.Policy.Fixed)
        layout.addWidget(toolbar_w)

        # Input View
        in_wrap = QWidget()
        in_wrap.setStyleSheet(f'background: {theme.EDITOR_BG};')
        in_lay = QVBoxLayout(in_wrap)
        in_lay.setContentsMargins(5, 5, 5, 5)
        
        self.cb_autosend = QCheckBox("auto-send")
        self.cb_autosend.setToolTip("Auto-run pasted text immediately.")
        self.cb_autosend.setStyleSheet(f'QCheckBox {{ color: {theme.FG_MUTE}; font-size: 11px; spacing: 4px; }} QCheckBox:hover {{ color: {theme.EDITOR_FG}; }}')
        self.cb_autosend.setChecked(bool(self.app_config.settings.get("terminal_autosend", False)))
        self.cb_autosend.toggled.connect(self._on_autosend_toggled)

        self.input_view = PasteRunEdit(self)
        self.input_view.setMinimumHeight(60)
        self.input_view.setStyleSheet(f"background: {theme.BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; font-family: 'DejaVu Sans Mono', monospace; font-size: 13px;")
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
        self.btn_send.setStyleSheet(f'QPushButton {{ background: transparent; color: {theme.GOOD}; font-weight: bold; border: none; font-size: 11px; padding: 2px 6px; }} QPushButton:hover {{ color: {theme.GOOD_HOVER}; }}')
        self.btn_send.clicked.connect(self.run_command)
        send_row.addWidget(self.btn_send)
        in_lay.addLayout(send_row)
        layout.addWidget(in_wrap)

        global _active_terminal
        _active_terminal = self  # 591e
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
                self.process.close()
            except Exception:
                pass
            self.process = None
        
        if env_cmd is None or isinstance(env_cmd, int):
            env_cmd = self.env_combo.currentText()
            
        self.app_config.settings["last_env"] = env_cmd
        self.app_config.save()
        
        # 1088: pty transport via agentkern.proc - children see a tty, so
        # read -p / interactive prompts DISPLAY. --norc+PS1= kills decoration
        # (probed: TERM=dumb, no ANSI noise). Pump timer replaces readyRead.
        import os as _os1088
        from agentkern import proc as _kproc
        _env = dict(_os1088.environ, PS1="", PS2="", TERM="dumb", PAGER="cat", GIT_PAGER="cat",
                    PROMPT_COMMAND="", VIRTUAL_ENV_DISABLE_PROMPT="1")
        self.process = _kproc.ProcSession(_shell_argv(), cwd=str(self.project_path), env=_env)
        self.process.write(SHELL_INIT)  # the user's ~/.bashrc functions and aliases, silently
        if not hasattr(self, "_pump1088"):
            from PySide6.QtCore import QTimer as _QT1088
            self._pump1088 = _QT1088(self)
            self._pump1088.setInterval(50)
            self._pump1088.timeout.connect(self.on_output)
        self._pump1088.start()
        
        # patch595: a respawn MUST reset the state machine - busy stuck True
        # made the escape hatch itself look dead (the lockup-behind-the-lockup).
        self._cur = None
        self._sent_text = None
        self.input_view.clear()  # patch618: respawn clears input panel
        self._set_busy(False)
        global_logs.append("System Log", f"[TERMINAL] Restarted bash session (env: {env_cmd})")

        
        if env_cmd and env_cmd != "None (Default shell)":
            cmd = env_cmd.strip()
            if not (cmd.startswith("source ") or cmd.startswith("conda ") or "/" in cmd):
                # WHY: bare conda env name is not a shell command (rldeck_gpu scar)
                cmd = "source /opt/miniconda3/etc/profile.d/conda.sh && conda activate " + cmd
            self.process.write(cmd + "\n")
            # 1090: activation scripts (venv/conda) redefine PS1 - on a pty the
            # prompt then prints after every command. Re-silence it.
            self.process.write("PS1='' ; PS2=''\n")

    @Slot()
    def _set_busy(self, v):
        self.busy = bool(v)
        # 1085: placeholder shows the stdin-passthrough mode while busy
        try:
            self.input_view.setPlaceholderText(
                "process running - Enter sends to its stdin (y/N answers)..."
                if self.busy else
                "Enter command (Shift+Enter for newline, Enter to run)...")
        except Exception:
            pass
        # patch595: busy watchdog - long-running is FINE, but say so (orange)
        try:
            from PySide6.QtCore import QTimer as _QT
            if not hasattr(self, "_busy_watch"):
                self._busy_watch = _QT(self)
                self._busy_watch.setSingleShot(True)
                self._busy_watch.timeout.connect(self._busy_long)
            if v:
                self._busy_watch.start(15000)
            else:
                self._busy_watch.stop()
        except Exception:
            pass
        try:  # 591d: mirror seam - logs panel LED/pager follow
            from craftwerk.ui_qt.shared import global_logs as _gl
            _gl.append("__term_state__", "busy" if v else "idle")
        except Exception:
            pass
        try:
            self.led.setStyleSheet("color: %s; font-size: 12px; padding: 0 4px;" % (theme.BAD if v else theme.GOOD))
        except Exception:
            pass

    def _busy_long(self):
        # patch595: 15s busy - not an error (sleep/builds), but surface it.
        # A silently-eaten sentinel (open heredoc/quote in a paste) looks
        # IDENTICAL to a long run - the orange LED + hint is the tell.
        try:
            self.led.setStyleSheet(f'color: {theme.WARN}; font-size: 12px; padding: 0 4px;')
            self.led.setToolTip("still running >15s - if stuck (open heredoc?), press \u21bb to respawn")
            from craftwerk.ui_qt.shared import global_logs as _gl596
            _gl596.append("__term_state__", "long")  # patch596: mirror orange
            pass  # patch598: hint message removed (orange LED is the signal)
        except Exception:
            pass

    def _hist_update_label(self):
        n = len(self._history_ring)
        pos = n if self._hist_pos < 0 else self._hist_pos + 1
        self.lbl_hist.setText(f"{pos}/{n}" if n else "0/0")

    def _hist_nav(self, step):
        # patch598: browse = fill the INPUT field only; Enter/send runs it.
        # Never writes to output, never autosends (output browse = logs pager).
        if not self._history_ring:
            return
        cur = len(self._history_ring) - 1 if self._hist_pos < 0 else self._hist_pos
        cur = max(0, min(len(self._history_ring) - 1, cur + step))
        self._hist_pos = cur
        e = self._history_ring[cur]
        self.input_view.setPlainText(e["cmd"])
        self._hist_update_label()

    def _seal(self, rc):
        if self._cur is not None:
            self._cur["rc"] = rc
            self._history_ring.append(self._cur)
            if len(self._history_ring) > HISTORY_RING_SIZE:
                self._history_ring.pop(0)
            self._cur = None
        self._hist_pos = -1
        self._set_busy(False)
        # patch595: command processed -> clear input, unless user typed since
        try:
            if getattr(self, "_sent_text", None) is not None and \
                    self.input_view.toPlainText() == self._sent_text:
                self.input_view.clear()
            self._sent_text = None
        except Exception:
            pass
        self._hist_update_label()
        try:  # 591d: pager mirror
            from craftwerk.ui_qt.shared import global_logs as _gl
            _gl.append("__term_state__", "hist:" + self.lbl_hist.text())
        except Exception:
            pass

    def on_output(self):
        if self.process is None:
            return
        try:
            data = self.process.read(65536)
        except Exception:
            return
        if not data:
            return
        data = data.replace("\r\n", "\n").replace("\r", "\n")
        # patch591: strip + act on the completion sentinel BEFORE display
        # patch595: consume EVERY sentinel in the chunk (search took only one)
        ms = list(re.finditer(r"##CW_DONE:(\d+)##\n?", data))
        if ms:
            rc = int(ms[-1].group(1))
            for m in ms:
                data = data.replace(m.group(0), "")
            if self._cur is not None:
                self._cur["output"] += self.ansi_escape.sub('', data)
            self._seal(rc)
        elif self._cur is not None:
            self._cur["output"] += self.ansi_escape.sub('', data)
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
        # 1085: BUSY = a command is running - route input to its STDIN raw
        # (y/N prompts, read, REPLs). NO sentinel wrap here: the child's read
        # would consume the sentinel line and desync the state machine.
        if getattr(self, "busy", False):
            if self.process is not None and self.process.alive:
                if self.process.write(cmd + "\n") > 0:
                    # 1087: stdin visibly distinct from command echo/output
                    global_logs.append("Execution Output",
                                       f"\n--- stdin \u00bb {cmd} ---\n")
                    self.input_view.clear()
                else:
                    global_logs.append("System Log",
                        "[TERMINAL] stdin write failed - input kept (1085).")
            return
        # patch162: never write into a dead/restarting shell — that race
        # surfaced pasted text in the input box (autosend off) intermittently.
        if self.process is None or not self.process.alive:
            global_logs.append("System Log",
                "[TERMINAL] shell not ready — respawning and retrying once (591).")
            self.restart_shell(self.env_combo.currentText())
            if self.process is None or not self.process.alive:
                global_logs.append("System Log", "[TERMINAL] respawn FAILED — command not sent.")
                return
        global_logs.append("Execution Output", "\fSTART_EXECUTION\f")
        if self.app_config.settings.get("echo_terminal_commands", False):
            global_logs.append("Execution Output", f"\n$ {cmd}\n")
        # clear only after a successful write so a failed send leaves the
        # text in place rather than silently vanishing.
        # patch591: dead shell -> respawn + retry ONCE (the permanent-lockup fix)
        # 591c: PURE-ASCII sentinel via echo (4 escaping layers killed the BEL)
        # 1086: single-line commands wrap as ONE parse unit - a read inside
        # cmd then waits on the NEXT stdin line (the 1085 passthrough), instead
        # of eating the sentinel echo. Multi-line keeps the legacy 2-line wrap
        # (multi-line interactive = known limit; trailing & would background
        # the group, so those also keep legacy).
        # 1088: ##CW_DONE## sentinel (line-leading @@ is pty-eaten on this
        # system - cat probe). Group-wrap so a read waits on the NEXT line.
        _one_line = "\n" not in cmd
        if _one_line and not cmd.rstrip().endswith("&"):
            wrapped = "{ " + cmd + "\n} ; echo \"##CW_DONE:$?##\"\n"
        else:
            wrapped = cmd + "\necho \"##CW_DONE:$?##\"\n"
        self._cur = {"cmd": cmd, "output": ""}
        self._set_busy(True)
        # 1089: entering busy = the input box becomes the STDIN box - clear it
        # so a typed answer is only the answer (the $xy glue bug; the command
        # is preserved in _cur/history).
        self._sent_text = None
        self.input_view.clear()
        try:
            self.process.disable_echo()  # re-assert ECHO-off before each send
        except Exception:
            pass
        if self.process.write(wrapped) > 0:
            # patch595: keep the input visible until the command SEALS
            self._sent_text = self.input_view.toPlainText()
        else:
            self._cur = None
            self._set_busy(False)
