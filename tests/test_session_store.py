"""Tests for the Session Store (patch 27) — the persistence spine.

Guards the keystone patch: the `events` spine must issue a single
monotonic `seq` across streams, the rewritten backup.py shim must keep
its public signatures behaving exactly as before (record/get/revert),
the full table set + FTS index must exist, and the git foundation
(detect / init / ignore .agentkern / shadow branch) must behave.

session_store + backup are pure logic (no Qt), so these need no
qapp/qtbot. Each test runs against an isolated temp project via
AGENTKERN_PROJECT_ROOT so no real project store is touched.
"""
import importlib
import subprocess
import shutil

import pytest

from agentkern import session_store as S
from agentkern import backup


@pytest.fixture
def proj(tmp_path, monkeypatch):
    """Point the store at an isolated temp project root."""
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    # session_store reads the env at call time, so no reload needed; but
    # be defensive in case a module caches it in future.
    importlib.reload(S)
    importlib.reload(backup)
    return tmp_path


# --------------------------------------------------------------------------
# The spine
# --------------------------------------------------------------------------
def test_db_created_under_dev_center(proj):
    conn = S.connect()
    assert S.db_path() == proj / ".agentkern" / "session_store.db"
    assert S.db_path().exists()
    assert S.get_user_version(conn) == 35  # 1113; 35: 1127 discipline
    conn.close()


def test_seq_is_monotonic_across_streams(proj):
    conn = S.connect()
    _, s1 = S.append_event(conn, "fs", "edit")
    _, s2 = S.append_event(conn, "chat", "chat_turn")
    _, s3 = S.append_event(conn, "session", "snapshot")
    conn.commit()
    # One clock, regardless of stream — strictly increasing, no gaps.
    assert [s1, s2, s3] == [1, 2, 3]
    conn.close()


def test_timeline_orders_newest_first_and_filters_by_stream(proj):
    conn = S.connect()
    S.append_event(conn, "fs", "edit")
    S.append_event(conn, "chat", "chat_turn")
    S.append_event(conn, "fs", "edit")
    conn.commit()
    all_seqs = [r[2] for r in S.timeline(conn)]
    assert all_seqs == sorted(all_seqs, reverse=True)
    fs_only = S.timeline(conn, stream="fs")
    assert {r[3] for r in fs_only} == {"fs"}
    assert len(fs_only) == 2
    conn.close()


def test_full_table_set_and_fts_present(proj):
    conn = S.connect()
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
    ).fetchall()}
    expected = {
        "seq_counter", "events", "sessions", "fs_commits", "chat_turns",
        "summaries", "findings", "snapshots", "pending_diffs",  # 1113
        "pending_tasks", "documents",
    }
    assert expected.issubset(names)
    # FTS5 may be absent on some sqlite builds; if present, the index exists.
    if S._has_fts5(conn):
        assert "search_index" in names
    conn.close()


# --------------------------------------------------------------------------
# Backwards-compatible shim
# --------------------------------------------------------------------------
def test_record_and_get_edits_roundtrip(proj):
    sid = backup.new_session()
    e1 = backup.record_edit(sid, "auth.py", "orig-1", None, "write_file")
    e2 = backup.record_edit(sid, "auth.py", "orig-2", "@@ diff @@", "apply_patch")
    assert isinstance(e1, str) and isinstance(e2, str)

    rows = backup.get_edits(sid)
    assert len(rows) == 2
    # Shape preserved: (id, ts, file_path, tool, reverted)
    ids = {r[0] for r in rows}
    assert {e1, e2} == ids
    tools = {r[3] for r in rows}
    assert tools == {"write_file", "apply_patch"}
    assert all(r[4] == 0 for r in rows)  # not reverted


def test_get_sessions_counts_edits(proj):
    sid = backup.new_session()
    backup.record_edit(sid, "a.py", "x", None, "write_file")
    backup.record_edit(sid, "b.py", "y", None, "write_file")
    sessions = backup.get_sessions()
    assert len(sessions) == 1
    srow = sessions[0]
    assert srow[0] == sid
    assert srow[3] == 2  # edit count


def test_revert_edit_restores_original(proj):
    sid = backup.new_session()
    f = proj / "auth.py"
    f.write_text("def login(): return True\n")
    eid = backup.record_edit(sid, "auth.py", "ORIGINAL CONTENT", None, "write_file")
    f.write_text("def login(): return False  # changed\n")

    ok, info = backup.revert_edit(eid)
    assert ok is True
    assert f.read_text() == "ORIGINAL CONTENT"
    # reverted flag flips
    rows = backup.get_edits(sid)
    assert any(r[0] == eid and r[4] == 1 for r in rows)


def test_revert_unknown_edit_is_graceful(proj):
    backup.new_session()
    ok, msg = backup.revert_edit("does-not-exist")
    assert ok is False
    assert "not found" in msg.lower()


def test_update_session_summary(proj):
    sid = backup.new_session()
    backup.update_session_summary(sid, "did some things")
    assert backup.get_sessions()[0][2] == "did some things"


# --------------------------------------------------------------------------
# Git foundation
# --------------------------------------------------------------------------
@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_new_session_inits_repo_and_ignores_dev_center(proj):
    assert S.is_git_repo(proj) is False
    backup.new_session()
    assert S.is_git_repo(proj) is True
    gi = (proj / ".gitignore").read_text()
    assert ".agentkern/" in gi.splitlines()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shadow_branch_deferred_then_created(proj):
    sid = backup.new_session()
    name = S.shadow_branch_name(sid)
    assert name == f"agentkern/session-{sid}"
    # No HEAD yet → branch creation deferred, name still returned.
    assert S.ensure_shadow_branch(proj, sid) == name
    listing = subprocess.run(
        ["git", "branch", "--list", name], cwd=proj,
        capture_output=True, text=True).stdout.strip()
    assert listing == ""  # not created yet

    # Make a first commit, then the shadow branch is really created.
    (proj / "f.txt").write_text("hi\n")
    subprocess.run(["git", "add", "f.txt"], cwd=proj, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=proj, capture_output=True)
    assert S.ensure_shadow_branch(proj, sid) == name
    listing2 = subprocess.run(
        ["git", "branch", "--list", name], cwd=proj,
        capture_output=True, text=True).stdout
    assert name in listing2
