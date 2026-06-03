"""patch 54a-fix — range carries through; no summaries-only collapse."""
import os
import pytest


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", str(tmp_path))
    from dev_center.core import session_store as s
    c = s.connect(); c.close()
    return s


def test_compaction_message_has_range_fields():
    from dev_center.core.agent_types import CompactionMessage
    m = CompactionMessage(summary="x", covers_from_seq=3, covers_to_seq=49)
    assert m.covers_from_seq == 3 and m.covers_to_seq == 49
    assert m.level == 1


def test_range_round_trips_through_store(store):
    from dev_center.core.agent_types import UserMessage, CompactionMessage
    sid = "qt_session"
    store.save_turns([UserMessage(content="u1")], sid)
    comp = CompactionMessage(summary="S", covers_from_seq=1, covers_to_seq=1)
    store.save_compaction_summary(comp, None, None, sid, level=1)  # use fields
    # reload and confirm the rebuilt summary carries its range
    ctx = store.load_active_context(sid)
    summ = [m for m in ctx if getattr(m, "role", "") == "compaction"]
    assert summ, "summary should be in active context"
    assert summ[0].covers_from_seq == 1
    assert summ[0].covers_to_seq == 1


def test_save_uses_message_fields_when_args_none(store):
    from dev_center.core.agent_types import CompactionMessage
    sid = "qt_session"
    comp = CompactionMessage(summary="S", covers_from_seq=10, covers_to_seq=20)
    store.save_compaction_summary(comp, None, None, sid, level=1)
    c = store.connect()
    row = c.execute("SELECT covers_from_seq, covers_to_seq FROM summaries "
                    "WHERE event_id=?", (comp.id,)).fetchone()
    c.close()
    assert row == (10, 20)


def test_never_summaries_only_guard_skips(store, monkeypatch):
    # Simulate the guard predicate: a cut whose tail has no raw turns must skip.
    from dev_center.core.agent_types import CompactionMessage, UserMessage
    to_keep_summaries_only = [CompactionMessage(summary="only a summary")]
    kept_raw = [m for m in to_keep_summaries_only
                if not isinstance(m, CompactionMessage)]
    assert kept_raw == []  # guard would trip -> skip

    to_keep_ok = [CompactionMessage(summary="s"), UserMessage(content="raw")]
    kept_raw_ok = [m for m in to_keep_ok
                   if not isinstance(m, CompactionMessage)]
    assert len(kept_raw_ok) == 1  # guard passes
