"""Tests for patch 29 — chat persistence (the `chat` stream).

Guards: every agent_types message round-trips through the store with its
fields intact (incl. the UI-only `details`), persistence is append-only by
msg.id, the per-turn status overlay (active|hidden|dropped) controls what
load_turns returns, and turns land on the spine as stream='chat'.

session_store is pure logic (no Qt) → no qapp/qtbot. Isolated temp project
via CRAFTWERK_PROJECT_ROOT.
"""
import importlib

import pytest

from agentkern import session_store as S
from agentkern.agent_types import (
    UserMessage, AssistantMessage, ToolResultMessage, CompactionMessage,
    ToolCall,
)


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("CRAFTWERK_PROJECT_ROOT", str(tmp_path))
    importlib.reload(S)
    return tmp_path


def _conversation():
    return [
        UserMessage(content="fix the auth bug"),
        AssistantMessage(
            content="Looking into it", thinking="the race condition",
            tool_calls=[ToolCall(id="t1", name="read_file",
                                 args={"path": "auth.py"}, index=0)]),
        ToolResultMessage(tool_call_id="t1", content="def login(): ...",
                          is_error=False, details="long UI-only dump"),
        CompactionMessage(summary="earlier: the readiness gate",
                          first_kept_entry_id="abc",
                          modified_files=["auth.py"]),
        AssistantMessage(content="Fixed."),
    ]


def test_save_is_append_only_by_id(proj):
    conv = _conversation()
    assert S.save_turns(conv, "qt_session") == 4  # 1113: compaction -> summaries table
    # Re-saving the identical conversation appends nothing.
    assert S.save_turns(conv, "qt_session") == 0
    # Adding one new turn appends exactly one.
    conv.append(UserMessage(content="thanks"))
    assert S.save_turns(conv, "qt_session") == 1


def test_all_message_types_roundtrip(proj):
    conv = _conversation()
    S.save_turns(conv, "qt_session")
    loaded = S.load_turns("qt_session")
    assert [m.role for m in loaded] == [
        "user", "assistant", "tool_result", "assistant"]  # 1113

    asst = next(m for m in loaded if m.role == "assistant")
    assert asst.thinking == "the race condition"
    assert asst.tool_calls[0].name == "read_file"
    assert asst.tool_calls[0].args == {"path": "auth.py"}

    tr = next(m for m in loaded if m.role == "tool_result")
    assert tr.details == "long UI-only dump"
    assert tr.tool_call_id == "t1"

    # 1113: compaction persisted via summaries table, not chat_turns


def test_ids_are_stable_across_roundtrip(proj):
    conv = _conversation()
    S.save_turns(conv, "qt_session")
    loaded = S.load_turns("qt_session")
    assert [m.id for m in loaded] == [m.id for m in conv if m.role != 'compaction']  # 1113


def test_status_overlay_controls_load(proj):
    conv = _conversation()
    S.save_turns(conv, "qt_session")
    S.set_turn_status(conv[0].id, "dropped")  # 1114: hidden retired

    active = S.load_turns("qt_session")
    assert len(active) == 3  # 1114: 4 chat rows - 1 dropped
    assert conv[0].id not in {m.id for m in active}

    full = S.load_turns("qt_session", include_hidden=True)
    assert len(full) == 4  # 1113

    assert len(S.active_turn_ids("qt_session")) == 3  # 1113


def test_dropped_also_excluded(proj):
    conv = _conversation()
    S.save_turns(conv, "qt_session")
    S.set_turn_status(conv[0].id, "dropped")  # 1116: conv[1] orphans its pair-mate
    assert len(S.load_turns("qt_session")) == 3


def test_bad_status_rejected(proj):
    conv = [UserMessage(content="x")]
    S.save_turns(conv, "qt_session")
    with pytest.raises(ValueError):
        S.set_turn_status(conv[0].id, "banana")


def test_turns_land_on_spine_as_chat_stream(proj):
    S.save_turns(_conversation(), "qt_session")
    conn = S.connect()
    streams = {r[0] for r in conn.execute(
        "SELECT DISTINCT stream FROM events").fetchall()}
    types_ = {r[0] for r in conn.execute(
        "SELECT DISTINCT type FROM events WHERE stream='chat'").fetchall()}
    conn.close()
    assert streams == {"chat"}
    assert "chat_turn" in types_
    # 1114: compaction rows live in summaries, no chat-stream event type


def test_load_orders_by_seq(proj):
    conv = _conversation()
    S.save_turns(conv, "qt_session")
    loaded = S.load_turns("qt_session")
    # Same order in as out (seq ascending == insertion order).
    assert [m.content if m.role != "compaction" else m.summary
            for m in loaded][0] == "fix the auth bug"


def test_separate_sessions_isolated(proj):
    S.save_turns([UserMessage(content="a")], "qt_session")
    S.save_turns([UserMessage(content="b")], "other_session")
    assert len(S.load_turns("qt_session")) == 1
    assert len(S.load_turns("other_session")) == 1
