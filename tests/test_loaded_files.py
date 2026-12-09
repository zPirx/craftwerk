"""patch 105/107a — loaded_files_in_context classification + active-only tokens."""
import tempfile, importlib
import pytest


@pytest.fixture()
def store(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", d)
    from agentkern import session_store as s
    importlib.reload(s)
    return s


def _read(store, sid, tool_id, path, body):
    from agentkern.agent_types import (
        AssistantMessage, ToolCall, ToolResultMessage)
    a = AssistantMessage(content="r", tool_calls=[
        ToolCall(id=tool_id, name="read_file", args={"path": path})])
    r = ToolResultMessage(tool_call_id=tool_id, content=body)
    store.save_turns([a, r], sid)
    return r


def test_active_counts_folded_does_not(store):
    sid = "cf1"
    a = _read(store, sid, "c1", "active.py", "X" * 4000)   # 1000 tok, stays
    f = _read(store, sid, "c2", "folded.py", "Y" * 8000)   # 2000 tok, fold it
    store.mark_out_of_context([f.id], sid)                 # in_context=0

    rows = {r["path"]: r for r in store.loaded_files_in_context(sid)}
    assert rows["active.py"]["status"] == "active"
    assert rows["active.py"]["tokens"] > 0  # 1114: tokenizer-measured, not len//4
    assert rows["folded.py"]["status"] == "folded"
    assert rows["folded.py"]["tokens"] == 0          # NOT counted live
    assert rows["folded.py"]["orig_tokens"] == 2000  # original size retained

    live_total = sum(r["tokens"] for r in rows.values())
    assert live_total == rows["active.py"]["tokens"]  # 1114: folded excluded


def test_evicted_status(store):
    sid = "cf2"
    r = _read(store, sid, "c", "e.py", "X" * 4000)
    store.evict_turns([r.id], sid, stub="[evicted]")
    rows = store.loaded_files_in_context(sid)
    assert rows[0]["status"] == "evicted"
    assert rows[0]["tokens"] == 0


def test_reread_active_wins(store):
    sid = "cf3"
    f = _read(store, sid, "c1", "f.py", "X" * 400)
    store.mark_out_of_context([f.id], sid)          # folded
    _read(store, sid, "c2", "f.py", "X" * 400)      # re-read live
    rows = store.loaded_files_in_context(sid)
    assert len(rows) == 1
    assert rows[0]["status"] == "active"            # most-permissive wins
    assert rows[0]["reads"] == 2


def test_has_finding(store):
    sid = "cf4"
    _read(store, sid, "c", "f.py", "X" * 400)
    store.save_finding("f.py", "f.py", "fact", sid, source_to_seq=99)
    rows = store.loaded_files_in_context(sid)
    assert rows[0]["has_finding"] is True
