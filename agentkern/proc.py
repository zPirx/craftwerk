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
        # 1089: disable ECHO on the slave - consumers get output only, never
        # their own input reflected (retires the terminal echo-strip).
        try:
            import termios
            attrs = termios.tcgetattr(slave)
            attrs[3] = attrs[3] & ~termios.ECHO
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
        except Exception:
            pass  # non-POSIX termios: echo stays, cosmetic only
        self._master = master
        os.set_blocking(master, False)
        self._p = subprocess.Popen(
            cmd, shell=isinstance(cmd, str), cwd=cwd, env=env,
            stdin=slave, stdout=slave, stderr=slave,
            close_fds=True, start_new_session=True,
        )
        os.close(slave)
        self._ring = bytearray()

    def disable_echo(self):
        """Re-assert ECHO-off on the pty; a prior tty program (less/vi) may
        have re-enabled it, which corrupts the next command's sentinel."""
        try:
            import termios
            attrs = termios.tcgetattr(self._master)
            attrs[3] = attrs[3] & ~termios.ECHO
            termios.tcsetattr(self._master, termios.TCSANOW, attrs)
        except Exception:
            pass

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
MAX_SESSIONS = 8  # 1082: hard cap - whale discipline for processes


class SessionCapError(RuntimeError):
    pass


def reap_dead():
    """Auto-reap sessions that exited AND were fully read (nothing lost)."""
    dead = [pid for pid, s in _SESSIONS.items()
            if not s.alive and s.pending_bytes() == 0]
    for pid in dead:
        _SESSIONS.pop(pid).close()
    return len(dead)


def start(cmd, cwd=None, env=None):
    reap_dead()
    if len(_SESSIONS) >= MAX_SESSIONS:
        raise SessionCapError(
            f"session cap {MAX_SESSIONS} reached - proc_kill or proc_read "
            f"an existing session first: "
            + ", ".join(f"{s.proc_id}({'live' if s.alive else 'exited'})"
                        for s in _SESSIONS.values()))
    s = ProcSession(cmd, cwd=cwd, env=env)
    _SESSIONS[s.proc_id] = s
    return s


def get(proc_id):
    return _SESSIONS.get(proc_id)


def reap(proc_id):
    if proc_id == "all":  # 1082: bulk cleanup verb
        n = len(_SESSIONS)
        for s in list(_SESSIONS.values()):
            s.close()
        _SESSIONS.clear()
        return n > 0
    s = _SESSIONS.pop(proc_id, None)
    if s is not None:
        s.close()
    return s is not None


def list_sessions():
    reap_dead()
    return [
        {"proc_id": s.proc_id, "cmd": s.cmd if isinstance(s.cmd, str) else " ".join(s.cmd),
         "alive": s.alive, "exit_code": s.exit_code, "pending": s.pending_bytes(),
         "age_s": round(time.time() - s.started, 1)}
        for s in _SESSIONS.values()
    ]
