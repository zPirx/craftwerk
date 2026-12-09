"""Tests for patch 35 — non-destructive compaction.

The contract being guarded:
  - compaction PRESERVES the folded raw turns (nothing destroyed); they stay
    on the spine, flagged in_context=0.
  - the live-context reload (load_turns / load_active_context) returns the
    bounded [summary][recent raw] view, with the summary ordered FIRST
    (at the position of the region it folds, not its write-time seq).
  - load_turns and load_active_context are ONE assembler — no drift.
  - a fresh reload (restart) matches the in-memory shape compact_history
    produced — the property that makes survival-across-restart correct.
  - include_hidden=True still returns the full raw history.
  - the in_context migration is idempotent.

Run:
    python -m pytest tests/test_nondestructive_compaction.py -q
"""

import importlib

import pytest

from agentkern.agent_types import UserMessage, AssistantMessage


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    import socket as _sk  # 1114: stub the 824 pre-flight TCP probe (headless)
    class _FakeSock:
        def close(self): pass
    monkeypatch.setattr(_sk, "create_connection", lambda *a, **k: _FakeSock())
    import agentkern.compaction as _cmp  # 1116: headless - stub the LLM seam
    monkeypatch.setattr(_cmp, "summarize_with_llm",
        lambda mc, text, on_delta=None, on_pp=None, **kw: "stub summary")

    from agentkern import session_store as s
    importlib.reload(s)
    return s


def _convo():
    return [
        UserMessage(content="first question about the project"),
        AssistantMessage(content="first answer " * 50),
        UserMessage(content="second question"),
        AssistantMessage(content="second answer " * 50),
        UserMessage(content="RECENT question"),
        AssistantMessage(content="RECENT answer"),
    ]


def _compact(store, msgs, sid, cut_at):
    """Drive a real compact_history with the cut point forced to `cut_at`."""
    from agentkern.ai_client import AgentLoop
    import agentkern.compaction as comp
    loop = AgentLoop({"host": "h", "port": "1"}, {}, {"chat_session_id": sid})
    loop.messages = list(msgs)
    orig = comp.find_cut_point
    comp.find_cut_point = lambda m, k, options=None, keep_head=0: cut_at  # 1113
    try:
        loop.compact_history()
    finally:
        comp.find_cut_point = orig
    return loop


# ── migration ────────────────────────────────────────────────────────
def test_in_context_migration_idempotent(store):
    c = store.connect()
    cols = {r[1] for r in c.execute("PRAGMA table_info(chat_turns)").fetchall()}
    assert "in_context" in cols
    assert store.get_user_version(c) >= 29
    c.close()
    c2 = store.connect()  # second connect must not raise
    cols2 = {r[1] for r in c2.execute("PRAGMA table_info(chat_turns)").fetchall()}
    assert "in_context" in cols2
    c2.close()


# ── core contract ──────────────────────────────────────────────────────
def test_compaction_preserves_raw_turns(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    _compact(store, msgs, sid, cut_at=4)
    # 6 raw + 1 summary, all on the spine
    everything = store.load_turns(sid, include_hidden=True)
    assert len(everything) == 6  # 1117: raw only; summary lives in summaries table
    conn = store.connect()
    try:
        n_sum = conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0]
    finally:
        conn.close()
    assert n_sum == 1  # the fold wrote exactly one summary row
    # the 6 originals are all still there
    raw_roles = [m.role for m in everything if m.role != "compaction"]
    assert raw_roles == ["user", "assistant", "user", "assistant",
                         "user", "assistant"]


def test_live_view_is_folded_and_summary_first(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    _compact(store, msgs, sid, cut_at=4)
    live = store.load_turns(sid)
    assert [m.role for m in live] == ["compaction", "user", "assistant"]
    # the kept tail is the RECENT turns, not the folded ones
    assert "RECENT" in live[-1].content


def test_single_assembler_no_drift(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    _compact(store, msgs, sid, cut_at=4)
    a = [m.role for m in store.load_turns(sid)]
    b = [m.role for m in store.load_active_context(sid)]
    assert a == b


def test_restart_reload_matches_in_memory(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    loop = _compact(store, msgs, sid, cut_at=4)
    in_memory = [m.role for m in loop.messages]
    reloaded = [m.role for m in store.load_turns(sid)]
    assert in_memory == reloaded == ["compaction", "user", "assistant"]


def test_diagnostics_counts(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    _compact(store, msgs, sid, cut_at=4)
    total, in_ctx, folded = store.context_diagnostics(sid)
    assert folded == 4
    assert total == 6  # 1117: diagnostics counts chat rows; summary in own table
    assert in_ctx == total - folded


def test_pinned_turn_survives_fold(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    _compact(store, msgs, sid, cut_at=4)
    # Pin one folded turn; it must reappear in the live view.
    folded = [m for m in store.load_turns(sid, include_hidden=True)
              if m.role != "compaction"][0]
    c = store.connect()
    c.execute("UPDATE chat_turns SET pinned=1 WHERE event_id=?", (folded.id,))
    c.commit()
    c.close()
    live_ids = {m.id for m in store.load_turns(sid)}
    assert folded.id in live_ids


def test_nothing_to_cut_is_noop(store):
    sid = "qt_session"
    msgs = _convo()
    store.save_turns(msgs, sid)
    _compact(store, msgs, sid, cut_at=0)   # find_cut_point returns 0 -> no cut
    total, in_ctx, folded = store.context_diagnostics(sid)
    assert folded == 0
    # live view is the full conversation, unfolded
    assert len(store.load_turns(sid)) == 6
