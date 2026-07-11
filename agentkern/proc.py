"""Pure pty process layer (F11). One machinery, two consumers:
agent proc_* tools (1082) + terminal stdin passthrough (later).
Plain-python: no Qt, no store. Ring-buffered, non-blocking reads.
"""
import os
import pty
import signal
import subprocess
import time
import uuid

RING_CAP = 262144  # 256k byte ring per session


class ProcSession:
    def __init__(self, cmd, cwd=None, env=None):
        self.proc_id = uuid.uuid4().hex[:12]
        self.cmd = cmd
        self.started = time.time()
        master, slave = pty.openpty()
        self._master = master
        os.set_blocking(master, False)
        self._p = subprocess.Popen(
            cmd, shell=isinstance(cmd, str), cwd=cwd, env=env,
            stdin=slave, stdout=slave, stderr=slave,
            close_fds=True, start_new_session=True,
        )
        os.close(slave)
        self._ring = bytearray()

    # --- io ---
    def _drain(self):
        while True:
            try:
                chunk = os.read(self._master, 4096)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return  # pty closed (child gone)
            if not chunk:
                return
            self._ring.extend(chunk)
            if len(self._ring) > RING_CAP:
                del self._ring[: len(self._ring) - RING_CAP]

    def read(self, max_bytes=16384):
        """Drain pty, return up to max_bytes decoded (consumed from ring)."""
        self._drain()
        out = bytes(self._ring[:max_bytes])
        del self._ring[: len(out)]
        return out.decode("utf-8", errors="replace")

    def pending_bytes(self):
        self._drain()
        return len(self._ring)

    def write(self, text):
        """Write to child stdin. Caller gates authorization (K6)."""
        return os.write(self._master, text.encode("utf-8"))

    # --- lifecycle ---
    @property
    def alive(self):
        return self._p.poll() is None

    @property
    def exit_code(self):
        return self._p.poll()

    def kill(self, grace=2.0):
        """SIGTERM the process group; SIGKILL after grace."""
        if not self.alive:
            return self.exit_code
        try:
            os.killpg(os.getpgid(self._p.pid), signal.SIGTERM)
        except ProcessLookupError:
            return self._p.poll()
        deadline = time.time() + grace
        while time.time() < deadline:
            if self._p.poll() is not None:
                break
            time.sleep(0.05)
        if self._p.poll() is None:
            try:
                os.killpg(os.getpgid(self._p.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            self._p.wait(timeout=2)
        return self._p.poll()

    def close(self):
        self.kill()
        try:
            os.close(self._master)
        except OSError:
            pass


# --- registry (module-level; one process, one table) ---
_SESSIONS = {}


def start(cmd, cwd=None, env=None):
    s = ProcSession(cmd, cwd=cwd, env=env)
    _SESSIONS[s.proc_id] = s
    return s


def get(proc_id):
    return _SESSIONS.get(proc_id)


def reap(proc_id):
    s = _SESSIONS.pop(proc_id, None)
    if s is not None:
        s.close()
    return s is not None


def list_sessions():
    return [
        {"proc_id": s.proc_id, "cmd": s.cmd if isinstance(s.cmd, str) else " ".join(s.cmd),
         "alive": s.alive, "exit_code": s.exit_code, "pending": s.pending_bytes(),
         "age_s": round(time.time() - s.started, 1)}
        for s in _SESSIONS.values()
    ]
