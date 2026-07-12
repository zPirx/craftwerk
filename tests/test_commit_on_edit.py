"""Tests for patch 28 — commit-on-edit + fs_commits SHA wiring.

Guards: a successful write/patch produces a commit on the session shadow
branch, the SHA is recorded on the edit's fs_commits row, identical-content
writes don't error, and a git failure NEVER blocks the save (best-effort).

session_store + file_tools are pure logic (no Qt) → no qapp/qtbot.
Each test runs against an isolated temp project via CRAFTWERK_PROJECT_ROOT.
"""
import importlib
import shutil
import subprocess
import types

import pytest

from agentkern import session_store as S
from agentkern import backup
from agentkern import file_tools as FT

requires_git = pytest.mark.skipif(
    shutil.which("git") is None, reason="git not installed")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("CRAFTWERK_PROJECT_ROOT", str(tmp_path))
    importlib.reload(S)
    importlib.reload(backup)
    importlib.reload(FT)
    return tmp_path


def _shadow_log(root, branch):
    return subprocess.run(
        ["git", "log", "--oneline", branch], cwd=root,
        capture_output=True, text=True).stdout.strip()


@requires_git
def test_write_file_commits_to_shadow_branch(proj):
    sid = backup.new_session()
    ok, _ = FT.write_file("hello.py", "x = 1\n", sid, project_root=str(proj))
    assert ok is True

    branch = S.shadow_branch_name(sid)
    log = _shadow_log(proj, branch)
    assert "[dev-center] edit hello.py" in log or "[craftwerk] edit hello.py" in log

    conn = S.connect()
    sha = conn.execute("SELECT sha FROM fs_commits").fetchone()[0]
    conn.close()
    assert sha and len(sha) >= 7  # real SHA recorded on the spine


@requires_git
def test_apply_patch_commits_and_records_sha(proj):
    sid = backup.new_session()
    FT.write_file("hello.py", "x = 1\n", sid, project_root=str(proj))
    diff = ("--- a/hello.py\n+++ b/hello.py\n@@ -1 +1,2 @@\n x = 1\n+y = 2\n")
    ok, _ = FT.apply_patch("hello.py", diff, sid, project_root=str(proj))
    assert ok is True

    conn = S.connect()
    rows = conn.execute(
        "SELECT tool, sha FROM fs_commits ORDER BY event_id").fetchall()
    conn.close()
    assert len(rows) == 2
    assert all(sha for _, sha in rows)         # both edits committed
    tools = {t for t, _ in rows}
    assert tools == {"write_file", "apply_patch"}


@requires_git
def test_pickaxe_finds_introducing_commit(proj):
    """The mechanism behind 'revert to where xyz worked'."""
    sid = backup.new_session()
    FT.write_file("m.py", "a = 1\n", sid, project_root=str(proj))
    FT.write_file("m.py", "a = 1\nMARKER_TOKEN = True\n", sid,
                  project_root=str(proj))
    branch = S.shadow_branch_name(sid)
    found = subprocess.run(
        ["git", "log", "-S", "MARKER_TOKEN", "--oneline", branch],
        cwd=proj, capture_output=True, text=True).stdout.strip()
    assert found  # git located the commit that introduced the token


@requires_git
def test_identical_write_does_not_crash(proj):
    """Re-writing identical content stages nothing → no commit, no error."""
    sid = backup.new_session()
    FT.write_file("same.py", "v = 1\n", sid, project_root=str(proj))
    ok, _ = FT.write_file("same.py", "v = 1\n", sid, project_root=str(proj))
    assert ok is True  # save path is fine even when there's nothing to commit


def test_commit_failure_never_blocks_save(proj, monkeypatch):
    """Best-effort: if git can't commit, the file is still written and the
    SHA stays NULL. The save must never fail because of git."""
    # Force every git call to fail.
    monkeypatch.setattr(S, "is_git_repo", lambda r: False)
    monkeypatch.setattr(S, "ensure_repo", lambda r: False)
    monkeypatch.setattr(
        S, "_git",
        lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="", stderr="x"))
    import subprocess as _sp  # 1113: shadow path uses a local _g -> subprocess.run
    monkeypatch.setattr(_sp, "run",
        lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="", stderr="x"))

    sid = "deadbeef"
    ok, _ = FT.write_file("z.py", "z = 9\n", sid, project_root=str(proj))
    assert ok is True
    assert (proj / "z.py").read_text() == "z = 9\n"

    conn = S.connect()
    sha = conn.execute("SELECT sha FROM fs_commits").fetchone()[0]
    conn.close()
    assert sha is None  # commit skipped, but the edit was recorded + written
