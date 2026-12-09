"""patch 101 — A-evict.2 finding capture invariants.

  1. STALENESS — active_finding_for_path returns the note only if no fs commit
     touched the path after the note's source_to_seq; returns None once edited.
  2. SUPERSESSION — re-finding a path leaves exactly one active note; the old
     one is status='superseded' with the supersedes chain intact (append-only).
  3. SUBSYSTEM tags + skill round-trip.
  4. Stub formatting carries path, reclaim, kb pointer.
"""
import tempfile
import importlib
import json

import pytest


@pytest.fixture()
def store(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", d)
    from agentkern import session_store as s
    importlib.reload(s)
    return s


def _commit_row(store, path, chat_seq, session_id):
    """Insert an fs_commits row at a given chat_seq to simulate a file edit."""
    c = store.connect()
    try:
        eid, _seq = store.append_event(c, "fs", "edit", session_id)
        c.execute(
            "INSERT INTO fs_commits(event_id, sha, branch, file_path, "
            "original, patch, tool, reverted, chat_seq) "
            "VALUES (?,?,?,?,?,?,?,0,?)",
            (eid, "deadbeef", "b", path, None, None, "write_file", chat_seq))
        c.commit()
    finally:
        c.close()


def test_finding_fresh_then_stale(store):
    sid = "find1"
    path = "src/x.py"
    store.save_finding(path, "x.py", "owns the compaction trigger", sid,
                       source_from_seq=5, source_to_seq=10,
                       skill="onboard-map", tags=["compaction"])

    # fresh: no edit after seq 10 -> note returned
    note = store.active_finding_for_path(path, sid)
    assert note is not None
    assert note["body"] == "owns the compaction trigger"
    assert note["skill"] == "onboard-map"
    assert note["tags"] == ["compaction"]

    # an edit BEFORE the finding does not stale it
    _commit_row(store, path, chat_seq=8, session_id=sid)
    assert store.active_finding_for_path(path, sid) is not None

    # an edit AFTER the finding stales it -> None (caller reads fresh)
    _commit_row(store, path, chat_seq=14, session_id=sid)
    assert store.active_finding_for_path(path, sid) is None


def test_finding_supersession_append_only(store):
    sid = "find2"
    path = "src/y.py"
    first = store.save_finding(path, "y.py", "first finding", sid,
                               source_to_seq=10, tags=["token-counter"])
    second = store.save_finding(path, "y.py", "revised finding", sid,
                                source_to_seq=20, tags=["token-counter"])

    c = store.connect()
    try:
        rows = {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT event_id, status, supersedes FROM findings").fetchall()}  # 1114
        active = c.execute(
            "SELECT COUNT(*) FROM findings WHERE status='active'").fetchone()[0]  # 1114
    finally:
        c.close()

    assert active == 1
    assert rows[first][0] == "superseded"
    assert rows[second][0] == "active"
    assert rows[second][1] == first  # supersedes chain intact

    note = store.active_finding_for_path(path, sid)
    assert note["body"] == "revised finding"


def test_no_finding_returns_none(store):
    sid = "find3"
    assert store.active_finding_for_path("src/never.py", sid) is None


def test_render_eviction_stub(store):
    s = store.render_eviction_stub(
        "src/ai_client.py", reclaimed_tokens=9800,
        finding_event_id="a3f2c1d4e5", finding_peek="owns compaction trigger")
    assert "src/ai_client.py" in s
    assert "9k tok" in s
    assert "(#a3f2c1d4)" in s  # 1114: kb vocabulary retired
    assert s.startswith("[evicted") and s.endswith("]")
