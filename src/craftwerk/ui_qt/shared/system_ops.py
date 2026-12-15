"""Run system commands - docker, pkexec, systemctl - on a worker thread with a timeout; results reach the GUI thread."""

import shutil
import subprocess
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

DOCKER_IMAGE = "craftwerk-sandbox"
DOCKERFILE = 'FROM python:3.11-slim\nWORKDIR /workspace\nCMD ["/bin/bash"]\n'
STATUS_TIMEOUT_S = 5
DAEMON_TIMEOUT_S = 120  # pkexec waits while the user types the password
BUILD_TIMEOUT_S = 900
REMOVE_TIMEOUT_S = 60


@dataclass
class SystemOpResult:
    rc: object = None
    out: str = ""
    err: str = ""
    timed_out: bool = False
    error: str = ""

    @property
    def ok(self):
        return self.rc == 0

    def message(self):
        """One line for a label: the failure reason, else the command's own output."""
        if self.error:
            return self.error
        return (self.err or self.out or "(no output)").strip()[:200]


def run_blocking(argv, timeout, stdin=None):
    """Run argv to completion or timeout -> SystemOpResult; never raises. Worker-thread side only."""
    try:
        r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
        return SystemOpResult(rc=r.returncode, out=r.stdout or "", err=r.stderr or "")
    except subprocess.TimeoutExpired:
        return SystemOpResult(timed_out=True, error=f"timed out after {timeout} s")
    except OSError as e:
        return SystemOpResult(error=str(e))


class _SystemOpThread(QThread):
    done = Signal(object)

    def __init__(self, argv, timeout, stdin):
        super().__init__()
        self._job = (argv, timeout, stdin)

    def run(self):
        self.done.emit(run_blocking(*self._job))


class _Relay(QObject):
    """Lives on the GUI thread: delivers the result there and holds the thread until it has finished."""

    def __init__(self, thread, on_done):
        super().__init__()
        self.thread_ref = thread
        self._on_done = on_done

    @Slot(object)
    def deliver(self, result):
        try:
            self._on_done(result)
        except Exception as e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[SYSTEM] system op callback failed: {e}")

    @Slot()
    def release(self):
        _LIVE.discard(self)


_LIVE = set()


def run_system_op(argv, timeout, on_done, stdin=None):
    """Start argv on a worker thread; on_done(SystemOpResult) runs on the GUI thread. Call from the GUI thread."""
    th = _SystemOpThread(list(argv), timeout, stdin)
    relay = _Relay(th, on_done)
    th.done.connect(relay.deliver)
    th.finished.connect(relay.release)
    _LIVE.add(relay)
    th.start()
    return th


def check_docker_state(on_done):
    """on_done('missing' | 'down' | 'running') on the GUI thread; docker info runs off it."""
    if not shutil.which("docker"):
        on_done("missing")
        return None
    return run_system_op(["docker", "info"], STATUS_TIMEOUT_S, lambda res: on_done("running" if res.ok else "down"))


def docker_daemon_argv(action):
    """argv to start or stop the docker daemon, through pkexec where it exists."""
    script = f"systemctl {action} docker.socket 2>/dev/null; systemctl {action} docker.service"
    return (["pkexec"] if shutil.which("pkexec") else []) + ["sh", "-c", script]


def docker_build_argv():
    """Build the sandbox image from DOCKERFILE on stdin, so no file is written."""
    return ["docker", "build", "-t", DOCKER_IMAGE, "-"]


def docker_remove_argv():
    return ["docker", "rmi", "-f", DOCKER_IMAGE]


def show_op_result(button, res, ok_text, idle_text):
    """Mark a button with the outcome of its op, log a failure, and restore its text after two seconds."""
    button.setText(ok_text if res.ok else "✗ Failed")
    button.setEnabled(True)
    if not res.ok:
        from craftwerk.ui_qt.shared import global_logs

        global_logs.append("System Log", f"[SYSTEM] {idle_text} failed: {res.message()}")
    QTimer.singleShot(2000, lambda: button.setText(idle_text))
