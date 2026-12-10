"""Subprocess lifecycle managers (scripts + LLM server).

Extracted from shared.py in patch 13b. Both managers use global_logs
via a deferred import inside their methods (avoids an import cycle with
the package __init__ that owns the singleton).
"""

import subprocess
from pathlib import Path

import yaml

from craftwerk.ui_qt.shared.swallowed import swallowed

from PySide6.QtCore import QObject, Signal, QProcess


class _LazyLogs:
    """Deferred proxy for the global_logs singleton.

    processes.py is imported during package __init__ before global_logs
    exists, so we can't bind it at module load. This proxy resolves it
    on first use (by which point __init__ has finished)."""
    _real = None
    def append(self, *a, **k):
        if _LazyLogs._real is None:
            from craftwerk.ui_qt.shared import global_logs as _g
            _LazyLogs._real = _g
        return _LazyLogs._real.append(*a, **k)


global_logs = _LazyLogs()

class ScriptProcessManager(QObject):
    def __init__(self):
        super().__init__()
        self.process = None
        self._cleanup_path = None

    def run_script(self, script_path, cwd_path, cleanup=False):
        if self.process and self.process.state() == QProcess.ProcessState.Running:
            global_logs.append("System Log", "[WARNING] A script is already running. Stop it first.")
            return
        self._cleanup_path = script_path if cleanup else None
        self.process = QProcess()
        self.process.setWorkingDirectory(str(cwd_path))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.handle_stdout)
        self.process.finished.connect(self.handle_finished)
        global_logs.append("Execution Output", "\fSTART_EXECUTION\f")
        global_logs.append("Execution Output", "\n--- 🚀 Running: " + script_path.name + " ---\n")
        from PySide6.QtCore import QProcess as _QP928  # 928: no CDP fd leak
        _upp928 = _QP928.UnixProcessParameters()
        _upp928.flags = _QP928.UnixProcessFlag.CloseFileDescriptors
        self.process.setUnixProcessParameters(_upp928)
        self.process.start("python", ["-u", str(script_path)])

    def stop_script(self):
        if self.process and self.process.state() == QProcess.ProcessState.Running:
            self.process.terminate()
            self.process.waitForFinished(2000)
            self.process.kill()
            global_logs.append("Execution Output", "\n[❌ Process forcefully stopped]\n")
            if self._cleanup_path and self._cleanup_path.exists():
                try: self._cleanup_path.unlink()
                except OSError as e: swallowed("temp script cleanup", e)
                self._cleanup_path = None

    def handle_stdout(self):
        data = self.process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        if data.endswith("\n"): data = data[:-1]
        global_logs.append("Execution Output", data)

    def handle_finished(self, exit_code, exit_status):
        global_logs.append("Execution Output", "\n[🏁 Process finished with code " + str(exit_code) + "]\n")
        if self._cleanup_path and self._cleanup_path.exists():
            try: self._cleanup_path.unlink()
            except OSError as e: swallowed("temp script cleanup", e)
            self._cleanup_path = None


class LLMProcessManager(QObject):
    log_emitted = Signal(str)
    status_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.process = None
        # patch425: detached-server file tail. Emits through log_emitted, so
        # every connected view follows a server this app did NOT start.
        from PySide6.QtCore import QTimer
        self._log_path = Path.home() / ".config" / "craftwerk" / "logs" / "llama-server.log"
        self._tail_offset = None
        self._tail_timer = None   # patch428: started lazily via ensure_tail()

    @staticmethod
    def _redact446(line):
        # patch446: server log is a G2 redaction target (a secret that skips
        # the spine but lands in a log is still leaked). Pure core, shared.
        try:
            from agentkern.secret_scan import redact
            return redact(line)[0]
        except Exception:
            return line

    def tail_source_state(self):
        """patch430: 'live' | 'file' | 'none'. ONE decision, every label."""
        from PySide6.QtCore import QProcess as _QP
        if self.process is not None and self.process.state() == _QP.ProcessState.Running:
            return "live"
        if self._log_path.exists():
            return "file"
        return "none"

    def ensure_tail(self):
        """patch428: must run AFTER QApplication exists. The singleton is
        constructed at import time (shared/__init__), pre-app - a QTimer
        created there never fires (event-dispatcher warning at startup)."""
        if self._tail_timer is not None:
            return
        from PySide6.QtCore import QTimer
        self._tail_timer = QTimer(self)
        self._tail_timer.setInterval(1500)  # patch561: 500ms tick ate ~40% of the GUI loop
        self._tail_timer.timeout.connect(self._tail_tick)
        self._tail_timer.start()

    def _tail_tick(self):
        # Attached process already streams stdout; tail only when detached.
        if self.process and self.process.state() == QProcess.ProcessState.Running:
            self._tail_offset = None      # re-seek to end on next detach
            return
        try:
            if not self._log_path.exists():
                return
            size = self._log_path.stat().st_size
            if self._tail_offset is not None and size == self._tail_offset:
                return  # patch561: unchanged log = zero work (one stat only)
            if self._tail_offset is None:
                # patch426: replay the tail of an existing log on first attach
                # (bounded read: last 64KB, last 200 lines - never the whole file).
                _n = 0
                if size > 0:
                    with open(self._log_path, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(max(0, size - 65536))
                        lines = f.read().splitlines()[-200:]
                    if lines:
                        self.log_emitted.emit(
                            "[SYSTEM] re-attached to llama-server.log; replaying last "
                            + str(len(lines)) + " lines\n")
                        for line in lines:
                            if line.strip():
                                self.log_emitted.emit(line + "\n")
                        _n = len(lines)
                self._tail_offset = size
                return
            if self._tail_offset > size:  # file truncated/rotated under us
                self._tail_offset = 0
            if size == self._tail_offset:
                return
            with open(self._log_path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self._tail_offset)
                chunk = f.read()
                self._tail_offset = f.tell()
            for line in chunk.splitlines():
                if line.strip():
                    self.log_emitted.emit(line + "\n")
        except OSError:
            pass

    def start_server(self, model_name):
        if self.process and self.process.state() == QProcess.ProcessState.Running:
            self.log_emitted.emit("[SYSTEM] Server is already running.\n")
            return

        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', 8080)) == 0:
                self.log_emitted.emit("\n[SYSTEM] ⚠️ WARNING: Port 8080 is already in use!\n[SYSTEM] The LLM Server is likely running in the background from a previous session.\n[SYSTEM] Following its --log-file instead (new lines appear below; works across app restarts).\n")
                return

        models_dir = Path.home() / ".config" / "craftwerk" / "models"
        yaml_path = None
        for p in models_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(p.read_text())
                if data and data.get("model_name") == model_name:
                    yaml_path = p
                    break
            except Exception as e: swallowed(f"preset {p.name}", e)

        if not yaml_path:
            self.log_emitted.emit(f"[ERROR] Could not find YAML for model: {model_name}\n")
            return

        with open(yaml_path) as f:
            data = yaml.safe_load(f)
        # 1041: layer tmp override over base defaults
        try:
            from craftwerk.ui_qt.shared import model_overrides as _mo
            _m = _mo.merged_params(model_name, data)
            sp = data.setdefault('server_parameters', {})
            for _k, _v in _m.items():
                sp[_k] = {'default': _v}
        except Exception as _e:
            import logging; logging.getLogger(__name__).warning('override merge failed: %s', _e)


        cmd = data.get("server_command_template", "")
        try:  # 1045: honor flags_off override
            from craftwerk.ui_qt.shared import model_overrides as _mo1045
            for _f in (_mo1045.load_override(model_name).get("flags_off") or []):
                cmd = cmd.replace(" " + _f, "")
        except Exception:
            pass
        params = data.get("server_parameters", {})

        for k, v in data.items():
            if isinstance(v, (str, int, float)): cmd = cmd.replace(f"{{{k}}}", str(v))
        for k, v in params.items():
            if isinstance(v, dict) and "default" in v: cmd = cmd.replace(f"{{{k}}}", str(v["default"]))

        # patch425: inject --log-file (absolute path) so the server log is
        # followable across app restarts, regardless of llama.cpp location.
        if "--log-file" not in cmd:
            _ld = Path.home() / ".config" / "craftwerk" / "logs"
            _ld.mkdir(parents=True, exist_ok=True)
            cmd += " --log-file " + str(_ld / "llama-server.log")

        work_dir = params.get("work_dir", {}).get("default", ".")

        self.process = QProcess()
        self.process.setWorkingDirectory(str(work_dir))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.handle_stdout)
        self.process.stateChanged.connect(self.handle_state)

        self.log_emitted.emit(f"[SYSTEM] Starting LLM Server in {work_dir}...\n❯ {cmd}\n")
        from PySide6.QtCore import QProcess as _QP927  # 927: no CDP fd leak
        _upp927 = _QP927.UnixProcessParameters()
        _upp927.flags = _QP927.UnixProcessFlag.CloseFileDescriptors
        self.process.setUnixProcessParameters(_upp927)
        # 934: DETACHED - a plain QProcess child dies with the QProcess destructor
        # at app exit, ignoring shutdown_kill_llm. Track the PID; stdout is lost
        # (log tail 425-430 is the log source). handle_stdout/state stay wired
        # but silent for the detached path.
        from PySide6.QtCore import QProcess as _QPD939
        _cmd1026 = "for fd in $(ls /proc/self/fd); do [ $fd -gt 2 ] && eval \"exec $fd>&-\" 2>/dev/null; done; " + cmd  # 1026: close inherited fds (927 flag bypassed by startDetached)
        _ok934, _pid934 = _QPD939.startDetached("/bin/bash", ["-c", _cmd1026], str(work_dir))
        self._detached_pid = _pid934 if _ok934 else None
        self.process = None
        if not _ok934:
            self.log_emitted.emit("[SYSTEM] Failed to start LLM server (detached).\n")
            return
        self.status_changed.emit(True)

    def stop_server(self):
        # 934: detached child - kill by PID (SIGTERM then SIGKILL)
        _pid934 = getattr(self, "_detached_pid", None)
        if _pid934:
            import os as _os934, signal as _sig934, time as _t934
            try:
                _os934.kill(_pid934, _sig934.SIGTERM)
                _t934.sleep(1.5)
                _os934.kill(_pid934, _sig934.SIGKILL)
            except ProcessLookupError:
                pass
            self._detached_pid = None
        if self.process:
            self.process.terminate()
            self.process.waitForFinished(3000)
            self.process.kill()
            self.process = None

        try:
            # Aggressively hunt down detached llama-server processes
            subprocess.run("pkill -9 -f 'llama-server'", shell=True, stderr=subprocess.DEVNULL)
            # Forcefully free up port 8080
            subprocess.run("fuser -k -9 8080/tcp", shell=True, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        except Exception:
            pass

        self.log_emitted.emit("[SYSTEM] Server forcefully stopped.\n")
        self.status_changed.emit(False)

    def handle_stdout(self):
        data = self.process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        for line in data.splitlines():
            if line.strip(): self.log_emitted.emit(line + "\n")

    def handle_state(self, state):
        self.status_changed.emit(state == QProcess.ProcessState.Running)
