"""patch 100 — A-evict backend invariants.

Three things a regression would silently break:
  1. PAIRING preserved — an evicted tool_result keeps its tool_call_id, so the
     assistant<->tool_result pairing the LLM API requires stays valid.
  2. CONTENT survives verbatim — evict is append-only; the original bytes come
     back unchanged after restore_evicted (stub lives in a separate column).
  3. NEVER a gap — evicted turns (in_context=2) are counted separately and are
     not folded; coverage_diagnostics must not report them as a GAP.
"""
import tempfile
import importlib

import pytest


@pytest.fixture()
def store(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", d)
    from dev_center.core import session_store as s
    importlib.reload(s)
    return s


def _seq_of(store, mid):
    conn = store.connect()
    try:
        r = conn.execute("SELECT seq FROM events WHERE id=?", (mid,)).fetchone()
        return r[0] if r else None
    finally:
        conn.close()


def _assistant_with_tool(store, sid, tool_id, name="read_file", path="x.py"):
    from dev_center.core.agent_types import AssistantMessage, ToolCall
    a = AssistantMessage(content="reading", tool_calls=[
        ToolCall(id=tool_id, name=name, args={"path": path})])
    store.save_turns([a], sid)
    return a


def _tool_result(store, sid, tool_id, body):
    from dev_center.core.agent_types import ToolResultMessage
    r = ToolResultMessage(tool_call_id=tool_id, content=body)
    store.save_turns([r], sid)
    return r


def test_eviction_preserves_tool_pairing(store):
    from dev_center.core.agent_types import (
        AssistantMessage, ToolResultMessage)
    sid = "evp"
    tool_id = "call_abc123"
    a = _assistant_with_tool(store, sid, tool_id)
    big = "X" * 40000  # the 45k-token file body we want gone
    r = _tool_result(store, sid, tool_id, big)

    n = store.evict_turns([r.id], sid,
                          stub="[evicted x.py — 10k tok (kb#none)]")
    assert n == 1

    ctx = store.load_active_context(sid)
    asst = [m for m in ctx if isinstance(m, AssistantMessage)]
    tres = [m for m in ctx if isinstance(m, ToolResultMessage)]
    assert len(asst) == 1 and len(tres) == 1

    # the assistant's tool_call id and the result's tool_call_id still match —
    # pairing intact for the LLM API.
    assert asst[0].tool_calls[0].id == tres[0].tool_call_id == tool_id
    # the body is the stub, not the 40k bytes.
    assert tres[0].content.startswith("[evicted")
    assert big not in tres[0].content


def test_original_content_survives_evict_restore(store):
    from dev_center.core.agent_types import ToolResultMessage
    sid = "evr"
    tool_id = "call_xyz"
    _assistant_with_tool(store, sid, tool_id)
    body = "the original forty-k file body, exactly as read"
    r = _tool_result(store, sid, tool_id, body)

    store.evict_turns([r.id], sid, stub="[evicted]")
    # restore brings the verbatim bytes back (stub never overwrote content)
    restored = store.restore_evicted([r.id], sid)
    assert restored == 1

    ctx = store.load_active_context(sid)
    tres = [m for m in ctx if isinstance(m, ToolResultMessage)]
    assert len(tres) == 1
    assert tres[0].content == body  # verbatim


def test_evicted_never_counts_as_gap(store):
    sid = "evg"
    # three contiguous user turns; evict the middle one's content.
    from dev_center.core.agent_types import UserMessage
    ms = []
    for i in range(3):
        m = UserMessage(content=f"turn {i}")
        store.save_turns([m], sid)
        ms.append(m)

    store.evict_turns([ms[1].id], sid, stub="[evicted middle]")

    cov = store.coverage_diagnostics(sid)
    assert "error" not in cov, cov.get("error")
    # no summaries exist, so there can be no overlaps and no gaps; the evicted
    # turn must be reported in its own bucket, not as a hole.
    assert cov["gaps"] == []
    assert cov["evicted"] == 1
    assert cov["folded"] == 0  # evicted (2) is NOT folded (0)


def test_evicted_turn_ids_roundtrip(store):
    from dev_center.core.agent_types import UserMessage
    sid = "evi"
    m = UserMessage(content="evict me")
    store.save_turns([m], sid)
    assert store.evicted_turn_ids(sid) == []
    store.evict_turns([m.id], sid, stub="[evicted]")
    assert store.evicted_turn_ids(sid) == [m.id]
    store.restore_evicted([m.id], sid)
    assert store.evicted_turn_ids(sid) == []
