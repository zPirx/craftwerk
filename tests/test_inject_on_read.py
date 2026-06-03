"""patch 103 — inject-on-read fresh/stale split.

  1. FRESH finding -> read_file prepends the banner AND the full content.
  2. STALE finding (file edited since) -> NOT injected; content unchanged.
  3. No finding -> content unchanged.
Content is ALWAYS present (note + bytes; never note instead of bytes).
"""
import tempfile
import importlib

import pytest


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", str(tmp_path))
    from dev_center.core import session_store as s
    importlib.reload(s)
    # a real file on disk for read_file to return
    f = tmp_path / "x.py"
    f.write_text("FULL_FILE_BODY_LINE\n", encoding="utf-8")
    return s, tmp_path


def _tool():
    from dev_center.core.tool_registry import registry
    return registry.get_tool("read_file")


def _args(path="x.py"):
    from dev_center.core.tool_registry import ReadFileArgs
    try:
        return ReadFileArgs(path=path, line_start=None, line_end=None)
    except Exception:
        return ReadFileArgs(path=path)


class _Proj:
    def __init__(self, root):
        self.project_root = str(root)


def _ctx(root, sid):
    return {"session_id": sid, "project": _Proj(root), "config": {},
            "options": {}, "hooks": None}


def _commit(store, path, chat_seq, sid):
    c = store.connect()
    try:
        eid, _ = store.append_event(c, "fs", "edit", sid)
        c.execute(
            "INSERT INTO fs_commits(event_id, sha, branch, file_path, "
            "original, patch, tool, reverted, chat_seq) "
            "VALUES (?,?,?,?,?,?,?,0,?)",
            (eid, "sha", "b", path, None, None, "write_file", chat_seq))
        c.commit()
    finally:
        c.close()


def test_fresh_finding_injected_with_full_content(env):
    store, root = env
    sid = "inj1"
    store.save_finding("x.py", "x.py", "owns the compaction trigger", sid,
                       source_to_seq=10, skill="onboard-map")
    res = _tool().execute(_args(), _ctx(root, sid))
    assert not res.is_error
    assert "Prior finding" in res.content
    assert "owns the compaction trigger" in res.content
    assert "FULL_FILE_BODY_LINE" in res.content  # full bytes still present


def test_stale_finding_not_injected(env):
    store, root = env
    sid = "inj2"
    store.save_finding("x.py", "x.py", "stale fact", sid, source_to_seq=10)
    _commit(store, "x.py", chat_seq=14, sid=sid)  # edited after the finding
    res = _tool().execute(_args(), _ctx(root, sid))
    assert not res.is_error
    assert "Prior finding" not in res.content
    assert "stale fact" not in res.content
    assert "FULL_FILE_BODY_LINE" in res.content


def test_no_finding_content_unchanged(env):
    store, root = env
    sid = "inj3"
    res = _tool().execute(_args(), _ctx(root, sid))
    assert not res.is_error
    assert "Prior finding" not in res.content
    assert res.content.strip() == "FULL_FILE_BODY_LINE"
