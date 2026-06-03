"""patch40: find_cut_point must never orphan a tool_result.

An orphan = a kept tool_result whose tool_call_id is issued by an
assistant that got folded (cut below the boundary). These tests build
message sequences that the OLD forward-snap logic would split, and assert
the new boundary keeps every assistant->tool_result group intact."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dev_center.core.agent_types import (
    UserMessage, AssistantMessage, ToolResultMessage, ToolCall,
)
from dev_center.core.compaction import find_cut_point


def _assistant_with_calls(*ids):
    return AssistantMessage(
        content="",
        tool_calls=[ToolCall(id=i, name="t") for i in ids],
    )


def _orphans(messages, cut):
    """tool_call ids issued by KEPT assistants."""
    kept_ids = set()
    for m in messages[cut:]:
        if isinstance(m, AssistantMessage):
            kept_ids |= {tc.id for tc in m.tool_calls}
    bad = []
    for m in messages[cut:]:
        if isinstance(m, ToolResultMessage) and m.tool_call_id:
            if m.tool_call_id not in kept_ids:
                bad.append(m.tool_call_id)
    return bad


def test_no_orphan_simple_group():
    msgs = [
        UserMessage(content="hi"),
        _assistant_with_calls("a1"),
        ToolResultMessage(tool_call_id="a1", content="r"),
        UserMessage(content="next"),
        _assistant_with_calls("a2"),
        ToolResultMessage(tool_call_id="a2", content="r"),
    ]
    # tiny budget -> cut wants to be near the end
    cut = find_cut_point(msgs, keep_recent_tokens=1)
    assert _orphans(msgs, cut) == []


def test_user_turn_inside_tool_flow_does_not_split():
    # A steering UserMessage lands between assistant and its tool_results.
    # Old forward-snap would cut at index 2 (the user turn), folding the
    # assistant at 1 and orphaning the result at 3.
    msgs = [
        UserMessage(content="start"),
        _assistant_with_calls("a1"),
        UserMessage(content="steer mid-run"),
        ToolResultMessage(tool_call_id="a1", content="r"),
        _assistant_with_calls("a2"),
        ToolResultMessage(tool_call_id="a2", content="r"),
    ]
    for budget in (1, 5, 20, 100):
        cut = find_cut_point(msgs, keep_recent_tokens=budget)
        assert _orphans(msgs, cut) == [], f"orphan at budget={budget}, cut={cut}"


def test_multi_result_group_kept_whole():
    msgs = [
        UserMessage(content="u"),
        _assistant_with_calls("a1", "a2", "a3"),
        ToolResultMessage(tool_call_id="a1", content="r1"),
        ToolResultMessage(tool_call_id="a2", content="r2"),
        ToolResultMessage(tool_call_id="a3", content="r3"),
    ]
    for budget in (1, 10, 50):
        cut = find_cut_point(msgs, keep_recent_tokens=budget)
        assert _orphans(msgs, cut) == []


def test_cut_zero_when_everything_fits():
    msgs = [UserMessage(content="u"), AssistantMessage(content="short")]
    assert find_cut_point(msgs, keep_recent_tokens=10_000) == 0


def test_cut_never_negative_or_past_end():
    msgs = [
        UserMessage(content="u"),
        _assistant_with_calls("a1"),
        ToolResultMessage(tool_call_id="a1", content="r"),
    ]
    cut = find_cut_point(msgs, keep_recent_tokens=1)
    assert 0 <= cut <= len(msgs)
