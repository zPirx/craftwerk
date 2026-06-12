"""patch505: synthetic-span attribution tests (no LLM, no UI clicking).
Fabricates skill_start/tool-turns/skill_end on a TEMP store and asserts
skill_spans() tools/files/active - the 503 regression net."""
import json
import shutil
import tempfile
from pathlib import Path

import pytest

from dev_center.core import store_db, store_skills, session_store


@pytest.fixture()
def tmp_store(monkeypatch):
    d = tempfile.mkdtemp(prefix="devc_spans_")
    db = Path(d) / "store.db"
    # route EVERY connect at the base module (one algorithm, one override)
    monkeypatch.setattr(store_db, "db_path", lambda *a, **k: db, raising=False)
    c = store_db.connect()
    c.close()
    yield "test_session"
    shutil.rmtree(d, ignore_errors=True)


def _ev(sid, stream, typ):
    c = store_db.connect()
    res = store_db.append_event(c, stream, typ, sid)
    c.commit(); c.close()
    eid, seq = (res if isinstance(res, (tuple, list)) else (res, None))[:2]
    if seq is None:
        c = store_db.connect()
        seq = c.execute("SELECT seq FROM events WHERE id=?", (eid,)).fetchone()[0]
        c.close()
    return eid, seq


def _turn(sid, role, tool_calls=None, path=None):
    eid, seq = _ev(sid, "chat", "chat_turn")
    c = store_db.connect()
    c.execute(
        "INSERT INTO chat_turns(event_id, role, content, tool_calls_json, path) "
        "VALUES (?,?,?,?,?)",
        (eid, role, "", json.dumps(tool_calls) if tool_calls is not None else None, path))
    c.commit(); c.close()
    return seq


def _span_start(sid, name="t-skill", wa="read"):
    eid, seq = _ev(sid, "session", "skill_start")
    c = store_db.connect()
    store_skills.record_skill_start(c, eid, name, wa, "x/SKILL.md")
    c.commit(); c.close()
    return seq


def _span_end(sid):
    return _ev(sid, "session", "skill_end")[1]


def test_closed_span_attributes_tools_and_files(tmp_store):
    sid = tmp_store
    _span_start(sid)
    _turn(sid, "assistant", tool_calls=[
        {"id": "a", "name": "list_directory", "args": {}},
        {"id": "b", "name": "read_file", "args": {}}])
    _turn(sid, "tool_result", path="pyproject.toml")
    _turn(sid, "tool_result", path="requirements.txt")
    _span_end(sid)
    sp = store_skills.skill_spans(sid)[-1]
    assert sp["active"] is False
    assert sp["tools"] == ["list_directory", "read_file"]
    assert set(sp["files"]) == {"pyproject.toml", "requirements.txt"}


def test_open_span_attributes_in_flight(tmp_store):
    sid = tmp_store
    _span_start(sid)
    _turn(sid, "assistant", tool_calls=[{"id": "c", "name": "read_file", "args": {}}])
    _turn(sid, "tool_result", path="a.txt")
    sp = store_skills.skill_spans(sid)[-1]
    assert sp["active"] is True and sp["to_seq"] is None
    assert sp["tools"] == ["read_file"] and sp["files"] == ["a.txt"]


def test_use_end_in_same_batch_is_empty_shell(tmp_store):
    sid = tmp_store
    _span_start(sid)
    _span_end(sid)
    sp = store_skills.skill_spans(sid)[-1]
    assert sp["tools"] == [] and sp["files"] == [] and sp["active"] is False


def test_use_end_skill_calls_excluded_from_tools(tmp_store):
    sid = tmp_store
    _span_start(sid)
    _turn(sid, "assistant", tool_calls=[{"id": "d", "name": "end_skill", "args": {}}])
    _span_end(sid)
    assert store_skills.skill_spans(sid)[-1]["tools"] == []
