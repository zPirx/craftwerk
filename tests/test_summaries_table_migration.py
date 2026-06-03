"""patch 54a — assembler produces the correct merged shape from the new home.

Builds a session through the NEW write path (raw turns in chat_turns, summary
in the summaries table) and asserts load_active_context yields the expected
[..raw..][summary][..raw..] ordering with the summary sorted to its covered
range position. Also checks fold (in_context=0) hides raw turns, and that a
folded-out summary is skipped.
"""
import os
import pytest


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", str(tmp_path))
    from dev_center.core import session_store as s
    c = s.connect(); c.close()
    return s


def test_migration_added_in_context_column(store):
    c = store.connect()
    cols = {r[1] for r in c.execute("PRAGMA table_info(summaries)").fetchall()}
    assert "in_context" in cols
    assert store.get_user_version(c) >= 30
    c.close()


def test_summary_sorts_into_covered_position(store):
    from dev_center.core.agent_types import (
        UserMessage, AssistantMessage, CompactionMessage)
    sid = "qt_session"
    # raw turns seq ~1..4
    raw = [UserMessage(content="u1"), AssistantMessage(content="a1"),
           UserMessage(content="u2"), AssistantMessage(content="a2")]
    store.save_turns(raw, sid)
    c = store.connect()
    rng = c.execute(
        "SELECT MIN(e.seq), MAX(e.seq) FROM events e WHERE e.id IN (?,?,?,?)",
        [m.id for m in raw]).fetchone()
    c.close()
    cf, ct = rng
    # fold the first two raw turns, summarize them
    store.mark_out_of_context([raw[0].id, raw[1].id], sid)
    comp = CompactionMessage(summary="SUMMARY of u1/a1")
    store.save_compaction_summary(comp, cf, cf + 1, sid, level=1)

    ctx = store.load_active_context(sid)
    roles = [getattr(m, "role", "?") for m in ctx]
    # expected: [compaction][u2][a2]  (folded u1/a1 replaced by summary, which
    # sorts to cf-0.5 i.e. before everything)
    assert roles[0] == "compaction"
    assert "SUMMARY" in getattr(ctx[0], "summary", "")
    assert roles[1:] == ["user", "assistant"]


def test_folded_out_summary_is_skipped(store):
    from dev_center.core.agent_types import UserMessage, CompactionMessage
    sid = "qt_session"
    raw = [UserMessage(content="only")]
    store.save_turns(raw, sid)
    comp = CompactionMessage(summary="hidden summary")
    store.save_compaction_summary(comp, 0, 0, sid, level=1)
    # flip the summary out of context
    c = store.connect()
    c.execute("UPDATE summaries SET in_context=0 WHERE event_id=?", (comp.id,))
    c.commit(); c.close()
    ctx = store.load_active_context(sid)
    assert all(getattr(m, "role", "") != "compaction" for m in ctx)


def test_legacy_chat_turns_compaction_ignored(store):
    # A pre-54a compaction row in chat_turns must NOT appear (summaries table
    # is canonical now). Simulate one via save_compaction_turn.
    from dev_center.core.agent_types import UserMessage, CompactionMessage
    sid = "qt_session"
    store.save_turns([UserMessage(content="u")], sid)
    legacy = CompactionMessage(summary="LEGACY chat_turns summary")
    store.save_compaction_turn(legacy, 0, 0, sid)
    ctx = store.load_active_context(sid)
    assert all("LEGACY" not in (getattr(m, "summary", "") or "") for m in ctx)
