"""Headless pytest for agentkern/proc.py (s16 pure-layer rule). No Qt, no store."""
import time
from agentkern import proc


def _wait_output(s, needle, timeout=5.0):
    buf = ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        buf += s.read()
        if needle in buf:
            return buf
        time.sleep(0.05)
    raise AssertionError(f"needle {needle!r} not seen; got: {buf!r}")


def test_start_read_exit():
    s = proc.start("echo hello-proc && exit 3")
    out = _wait_output(s, "hello-proc")
    assert "hello-proc" in out
    deadline = time.time() + 5
    while s.alive and time.time() < deadline:
        time.sleep(0.05)
    assert s.exit_code == 3
    assert proc.reap(s.proc_id)


def test_write_interactive():
    s = proc.start("read -p 'go? ' ans && echo got:$ans")
    _wait_output(s, "go?")
    s.write("yes\n")
    out = _wait_output(s, "got:yes")
    assert "got:yes" in out
    proc.reap(s.proc_id)


def test_kill_ladder():
    s = proc.start("sleep 60")
    assert s.alive
    code = s.kill(grace=0.5)
    assert code is not None and not s.alive
    proc.reap(s.proc_id)


def test_ring_cap():
    s = proc.start("yes X | head -c 400000")
    time.sleep(1.0)
    assert s.pending_bytes() <= proc.RING_CAP
    # pty maps \n -> \r\n and the producer may still be live: total-read
    # is unbounded by design; the invariant is the PENDING ring cap only.
    got = s.read(65536)
    assert len(got) <= 65536
    assert s.pending_bytes() <= proc.RING_CAP
    proc.reap(s.proc_id)


def test_session_cap_and_reap():
    import pytest
    started = [proc.start("sleep 30") for _ in range(proc.MAX_SESSIONS)]
    with pytest.raises(proc.SessionCapError):
        proc.start("sleep 1")
    proc.reap("all")
    assert proc.list_sessions() == []


def test_dead_autoreap():
    s = proc.start("echo bye")
    deadline = time.time() + 5
    while s.alive and time.time() < deadline:
        time.sleep(0.05)
    s.read()  # drain
    proc.reap_dead()
    assert proc.get(s.proc_id) is None


def test_registry():
    s = proc.start("sleep 5")
    assert proc.get(s.proc_id) is s
    rows = proc.list_sessions()
    assert any(r["proc_id"] == s.proc_id and r["alive"] for r in rows)
    proc.reap(s.proc_id)
    assert proc.get(s.proc_id) is None
