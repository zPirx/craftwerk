"""patch 102 — evict_context tool + path resolution.

  1. tool_result_ids_for_path hits the BYTES-bearing tool_result, not the
     assistant reasoning turn, and skips already-evicted/folded results.
  2. The tool's execute: saves the FINDING (fact -> kb), stamps the stub on the
     tool_result, records CAR transiently in context (never to kb), flags the
     loop refresh, and logs the 'important'-but-evict soft refusal.
"""
import tempfile
import importlib
import logging

import pytest


@pytest.fixture()
def store(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", d)
    from dev_center.core import session_store as s
    importlib.reload(s)
    return s


def _read_pair(store, sid, tool_id, path, body):
    """An assistant read_file call + its tool_result, persisted."""
    from dev_center.core.agent_types import (
        AssistantMessage, ToolCall, ToolResultMessage)
    a = AssistantMessage(content="reading + analyzing", tool_calls=[
        ToolCall(id=tool_id, name="read_file", args={"path": path})])
    r = ToolResultMessage(tool_call_id=tool_id, content=body)
    store.save_turns([a, r], sid)
    return a, r


def test_path_resolution_hits_bytes_not_reasoning(store):
    sid = "res1"
    a, r = _read_pair(store, sid, "call_1", "src/x.py", "X" * 40000)
    ids = store.tool_result_ids_for_path("src/x.py", sid)
    # only the tool_result, never the assistant turn
    assert ids == [r.id]
    assert a.id not in ids


def test_path_resolution_skips_already_evicted(store):
    sid = "res2"
    _a, r = _read_pair(store, sid, "call_2", "src/y.py", "Y" * 1000)
    store.evict_turns([r.id], sid, stub="[evicted]")
    # in_context=2 now -> no longer a reclaim candidate
    assert store.tool_result_ids_for_path("src/y.py", sid) == []


def test_unknown_path_returns_empty(store):
    sid = "res3"
    _read_pair(store, sid, "call_3", "src/a.py", "a")
    assert store.tool_result_ids_for_path("src/missing.py", sid) == []


def _tool():
    from dev_center.core.tool_registry import registry
    t = registry.get_tool("evict_context")
    assert t is not None, "evict_context not registered"
    return t


def _args(**kw):
    from dev_center.core.tool_registry import EvictContextArgs
    base = dict(path="src/x.py", finding="owns the compaction trigger",
                rating="discard", reason="config only, no task logic",
                tags=["compaction"], skill="onboard-map")
    base.update(kw)
    return EvictContextArgs(**base)


def test_tool_evicts_saves_finding_and_flags_refresh(store):
    sid = "tool1"
    _a, r = _read_pair(store, sid, "call_x", "src/x.py", "X" * 40000)
    ctx = {"session_id": sid}
    res = _tool().execute(_args(), ctx)

    assert not res.is_error
    # tool_result body is now the stub, original bytes gone from context
    msgs = store.load_active_context(sid)
    from dev_center.core.agent_types import ToolResultMessage
    tr = [m for m in msgs if isinstance(m, ToolResultMessage)][0]
    assert tr.content.startswith("[evicted")
    assert "X" * 40000 not in tr.content

    # finding persisted as a FACT, queryable by path
    note = store.active_finding_for_path("src/x.py", sid)
    assert note is not None and note["body"] == "owns the compaction trigger"
    assert note["tags"] == ["compaction"]

    # CAR recorded transiently in context, NOT in kb
    assert ctx["car_ratings"]["src/x.py"]["rating"] == "discard"
    assert ctx["car_ratings"]["src/x.py"]["reason"]
    # loop-refresh flag set
    assert ctx.get("_evict_refresh") is True


def test_important_evict_is_soft_refusal_logged(store, caplog):
    sid = "tool2"
    _read_pair(store, sid, "call_i", "src/x.py", "X" * 100)
    ctx = {"session_id": sid}
    with caplog.at_level(logging.WARNING):
        res = _tool().execute(_args(rating="important"), ctx)
    assert not res.is_error  # evicts anyway
    assert any("important" in rec.message for rec in caplog.records)


def test_tool_no_bytes_still_saves_finding(store):
    sid = "tool3"
    # finding for a path never read in this session -> nothing to reclaim
    ctx = {"session_id": sid}
    res = _tool().execute(_args(path="src/never.py"), ctx)
    assert not res.is_error
    assert "no loaded bytes" in res.content
    assert store.active_finding_for_path("src/never.py", sid) is not None
