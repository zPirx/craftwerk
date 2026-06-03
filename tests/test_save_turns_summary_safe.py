"""patch57: save_turns must skip compaction summaries and never abort the
batch on a colliding id. Isolated temp store via DEV_CENTER_PROJECT_ROOT."""
import pytest
from dev_center.core.agent_types import (
    UserMessage, AssistantMessage, CompactionMessage)


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", str(tmp_path))
    import importlib
    from dev_center.core import session_store as s
    importlib.reload(s)
    return s


def test_summary_in_history_does_not_block_turns(store):
    s = store
    sid = "qt_session"
    # A summary already persisted to the summaries table (owns its events row).
    summ = CompactionMessage(summary="old", covers_from_seq=1, covers_to_seq=5)
    s.save_compaction_summary(summ, 1, 5, sid, level=1)
    # Now save a history that INCLUDES that summary plus new raw turns.
    u = UserMessage(content="hello")
    a = AssistantMessage(content="hi there")
    n = s.save_turns([summ, u, a], sid)
    # The two raw turns persist; the summary is skipped (not re-inserted).
    assert n == 2
    # And it must be reloadable — the raw turns survive the batch.
    ctx = s.load_active_context(sid)
    roles = [getattr(m, "role", "?") for m in ctx]
    assert "user" in roles and "assistant" in roles


def test_idempotent_resave_inserts_nothing(store):
    s = store
    sid = "qt_session"
    u = UserMessage(content="x")
    assert s.save_turns([u], sid) == 1
    assert s.save_turns([u], sid) == 0  # already stored


def test_compaction_role_always_skipped(store):
    s = store
    sid = "qt_session"
    summ = CompactionMessage(summary="s", covers_from_seq=1, covers_to_seq=2)
    # Even with NO summaries-table row, a compaction message is never routed
    # through save_turns (summaries table is its only home).
    n = s.save_turns([summ], sid)
    assert n == 0
