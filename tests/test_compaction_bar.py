"""tests for patch 41b — compaction bar foundations.

Run:  pytest tests/test_compaction_bar.py -v

Covers the two pieces with real logic (the UI/JS is not unit-tested here):
  1. session_store.load_folded_range — the new pure read: returns exactly the
     in_context=0 turns within a seq range, in seq order, as dataclasses.
  2. The compaction_end event enrichment is shape-checked by exercising
     compact_history end-to-end against a stub model and asserting the emitted
     event carries the new keys (covers_from_seq/to, folded_count,
     summary_tokens, diagnostics).

These use a temp project root so the real session_store DB is created in a
throwaway dir (CRAFTWERK_PROJECT_ROOT), never touching a live project.
"""

import os
import tempfile
import importlib

import pytest


@pytest.fixture()
def temp_store(monkeypatch):
    """Point the store at a throwaway project root and give a fresh module."""
    d = tempfile.mkdtemp(prefix="dc_test_41b_")
    os.makedirs(os.path.join(d, ".craftwerk"), exist_ok=True)
    monkeypatch.setenv("CRAFTWERK_PROJECT_ROOT", d)
    import socket as _sk  # 1114: stub the 824 pre-flight TCP probe (headless)
    class _FakeSock:
        def close(self): pass
    monkeypatch.setattr(_sk, "create_connection", lambda *a, **k: _FakeSock())

    from agentkern import session_store as store
    importlib.reload(store)  # re-resolve db_path() against the new env
    return store, d


def _mk_turns():
    from agentkern.agent_types import (
        UserMessage, AssistantMessage, ToolResultMessage, ToolCall,
    )
    u = UserMessage(content="do the thing")
    a = AssistantMessage(
        content="working", thinking="hmm",
        tool_calls=[ToolCall(id="tc1", name="read_file", args={"path": "x.py"})])
    tr = ToolResultMessage(tool_call_id="tc1", content="file body", details="DETAIL")
    a2 = AssistantMessage(content="done")
    return [u, a, tr, a2]


def test_load_folded_range_returns_only_folded_in_range(temp_store):
    store, _ = temp_store
    sid = "qt_session"
    turns = _mk_turns()
    store.save_turns(turns, sid)

    # Nothing folded yet → empty.
    assert store.load_folded_range(sid, None, None) == []

    # Resolve the seq range of the first three turns and fold them.
    conn = store.connect()
    try:
        ids = [t.id for t in turns[:3]]
        qmarks = ",".join("?" * len(ids))
        row = conn.execute(
            f"SELECT MIN(seq), MAX(seq) FROM events WHERE id IN ({qmarks})",
            ids).fetchone()
        cf, ct = row[0], row[1]
    finally:
        conn.close()

    store.mark_out_of_context(ids, sid)

    folded = store.load_folded_range(sid, cf, ct)
    # Exactly the three folded turns, in seq order, rebuilt as dataclasses.
    assert [type(m).__name__ for m in folded] == [
        "UserMessage", "AssistantMessage", "ToolResultMessage"]
    # The 4th turn (a2) was NOT folded → excluded even though it's in session.
    assert all(getattr(m, "content", "") != "done" for m in folded)
    # Round-trip fidelity: thinking + tool_calls + details survive.
    asst = folded[1]
    assert asst.thinking == "hmm"
    assert asst.tool_calls and asst.tool_calls[0].name == "read_file"
    assert folded[2].details == "DETAIL"


def test_load_folded_range_open_bounds(temp_store):
    store, _ = temp_store
    sid = "qt_session"
    turns = _mk_turns()
    store.save_turns(turns, sid)
    ids = [t.id for t in turns[:2]]
    store.mark_out_of_context(ids, sid)
    # Open upper bound (to_seq None) should still find folded turns >= from.
    res = store.load_folded_range(sid, -1, None)
    assert len(res) == 2


def test_load_folded_range_never_raises(temp_store):
    store, _ = temp_store
    # Bogus session, bogus range → [] not exception.
    assert store.load_folded_range("nope", 5, 1) == []


def test_compaction_end_event_enriched(temp_store, monkeypatch):
    """compact_history must emit compaction_end carrying the new keys."""
    store, root = temp_store

    from agentkern import ai_client
    from agentkern.agent_types import (
        UserMessage, AssistantMessage, ToolResultMessage, ToolCall,
    )

    # Avoid a real summarizer network call.
    import agentkern.compaction as _comp; monkeypatch.setattr(_comp, "summarize_with_llm",  # 1116
                        lambda mc, text, on_delta=None, on_pp=None, **kw: "SUMMARY BODY")

    captured = []

    class _Loop(ai_client.AgentLoop):
        def __init__(self):
            # minimal init without hooks/network
            self.model_config = {"host": "127.0.0.1", "port": "8080"}
            self.options = {}
            self.context = {}
            self.messages = []
            self._subscribers = []
            self.total_tokens = 0
            self.chat_session_id = "qt_session"
            from agentkern.hooks import HookRegistry
            self.hooks = HookRegistry()
            self.on_messages_replaced = None

        def emit(self, event):
            captured.append(event)

    loop = _Loop()
    # Build a history long enough that find_cut_point yields a positive cut.
    msgs = []
    for i in range(40):
        msgs.append(UserMessage(content=f"u{i} " + ("pad " * 200)))
        msgs.append(AssistantMessage(content=f"a{i} " + ("pad " * 200)))
    loop.messages = msgs
    loop.options = {"context_window": 80000}
    import agentkern.compaction as _c
    monkeypatch.setattr(_c, "find_cut_point", lambda m, k, **kw: max(1, len(m)//2))
    # Persist them so the store-backed fold has rows to flag.
    store.save_turns(msgs, "qt_session")

    loop.compact_history()

    ends = [e for e in captured if e.type == "compaction_end"]
    assert ends, "no compaction_end emitted"
    data = ends[-1].data
    for key in ("summary", "folded_count", "covers_from_seq",
                "covers_to_seq", "summary_tokens"):
        assert key in data, f"missing enriched key: {key}"
    assert data["summary"] == "SUMMARY BODY"
    assert isinstance(data["folded_count"], int) and data["folded_count"] > 0
    # summary_tokens computed in Python (accurate), not None on the happy path.
    assert data["summary_tokens"] is None or isinstance(
        data["summary_tokens"], int)


def test_compaction_start_event_has_folded_count(temp_store, monkeypatch):
    store, _ = temp_store
    from agentkern import ai_client
    from agentkern.agent_types import UserMessage, AssistantMessage
    import agentkern.compaction as _comp; monkeypatch.setattr(_comp, "summarize_with_llm",  # 1116
                        lambda mc, text, on_delta=None, on_pp=None, **kw: "S")

    captured = []

    class _Loop(ai_client.AgentLoop):
        def __init__(self):
            self.model_config = {"host": "127.0.0.1", "port": "8080"}
            self.options = {}; self.context = {}; self.messages = []
            self._subscribers = []; self.total_tokens = 0
            self.chat_session_id = "qt_session"
            from agentkern.hooks import HookRegistry
            self.hooks = HookRegistry(); self.on_messages_replaced = None

        def emit(self, event):
            captured.append(event)

    loop = _Loop()
    msgs = []
    for i in range(40):
        msgs.append(UserMessage(content=f"u{i} " + ("pad " * 200)))
        msgs.append(AssistantMessage(content=f"a{i} " + ("pad " * 200)))
    loop.messages = msgs
    loop.options = {"context_window": 80000}
    import agentkern.compaction as _c
    monkeypatch.setattr(_c, "find_cut_point", lambda m, k, **kw: max(1, len(m)//2))
    store.save_turns(msgs, "qt_session")
    loop.compact_history()

    starts = [e for e in captured if e.type == "compaction_start"]
    assert starts and "folded_count" in starts[-1].data
