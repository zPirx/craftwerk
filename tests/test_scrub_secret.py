"""Headless tests for G2-3 scrub_secret (447) on a tmp store (s16 rule)."""
import json
import sqlite3

import pytest

from dev_center.core import store_db


SECRET = "AKIAIOSFODNN7EXAMPLE"
SID = "qt_session"


@pytest.fixture()
def tmp_store(tmp_path, monkeypatch):
    monkeypatch.setattr(store_db, "db_path", lambda: tmp_path / "store.db")
    from dev_center.core import store_cleanup
    c = store_db.connect()
    yield c, store_cleanup
    c.close()


def _add_turn(c, content, role="assistant", details=None):
    eid, seq = store_db.append_event(c, "chat", "turn", SID)
    c.execute(
        "INSERT INTO chat_turns(event_id, role, content, thinking, "
        "tool_calls_json, details, status, pinned, path) "
        "VALUES (?,?,?,NULL,NULL,?,'active',0,NULL)",
        (eid, role, content, details))
    c.commit()
    return eid, seq


def test_scrub_redacts_and_logs(tmp_store):
    c, sc = tmp_store
    eid, seq = _add_turn(c, "the key is " + SECRET + " ok")
    res = sc.scrub_secret(SECRET, SID)
    assert res["scrubbed"] == [eid] and not res["skipped"]
    c2 = store_db.connect()
    content, details = c2.execute(
        "SELECT content, details FROM chat_turns WHERE event_id=?", (eid,)).fetchone()
    assert SECRET not in content and "[REDACTED:" in content
    ev_seq = c2.execute("SELECT seq FROM events WHERE id=?", (eid,)).fetchone()[0]
    assert ev_seq == seq  # spine row untouched
    body = c2.execute(
        "SELECT body FROM documents WHERE kind='delete_log'").fetchone()[0]
    log = json.loads(body)
    assert log["op"] == "scrub" and SECRET not in body
    c2.close()


def test_scrub_skips_referenced_row(tmp_store):
    c, sc = tmp_store
    eid, _ = _add_turn(c, "leak " + SECRET)
    seid, _ = store_db.append_event(c, "chat", "summary", SID)
    c.execute(
        "INSERT INTO summaries(event_id, stream, level, covers_from_seq, "
        "covers_to_seq, body, supersedes_json, in_context) "
        "VALUES (?,?,2,0,9,'s',?,1)", (seid, "chat", json.dumps([eid])))
    c.commit()
    res = sc.scrub_secret(SECRET, SID)
    assert not res["scrubbed"] and res["skipped"]
    c2 = store_db.connect()
    content = c2.execute(
        "SELECT content FROM chat_turns WHERE event_id=?", (eid,)).fetchone()[0]
    assert SECRET in content  # untouched, reported not forced
    c2.close()


def test_scrub_no_match_no_log(tmp_store):
    c, sc = tmp_store
    _add_turn(c, "perfectly clean turn")
    res = sc.scrub_secret(SECRET, SID)
    assert not res["scrubbed"] and not res["skipped"]
    c2 = store_db.connect()
    assert c2.execute(
        "SELECT COUNT(*) FROM documents WHERE kind='delete_log'").fetchone()[0] == 0
    c2.close()


def test_short_secret_refused(tmp_store):
    _, sc = tmp_store
    res = sc.scrub_secret("abc", SID)
    assert not res["scrubbed"] and res["skipped"]
