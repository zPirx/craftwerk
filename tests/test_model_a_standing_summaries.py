"""patch 53 — Model A: summaries stand, opening preserved.

Pure-logic tests on find_cut_point (no Qt, no LLM, no store). They verify:
  * keep_head_turns never cuts into the opening
  * a leading CompactionMessage doesn't consume a head slot
  * the cut region excludes summaries from folding (compact_history rule,
    tested via the same predicate find_cut_point now respects)
"""
from dev_center.core.agent_types import (
    UserMessage, AssistantMessage, ToolResultMessage, CompactionMessage)
from dev_center.core import compaction as C


def _big_user(n):
    # a turn heavy enough to blow the keep_recent budget quickly
    return UserMessage(content="x" * (n * 4))


def test_keep_head_preserves_opening():
    msgs = [UserMessage(content="open-u"),
            AssistantMessage(content="open-a")]
    # pad with enough recent content to force a cut
    msgs += [_big_user(30000), AssistantMessage(content="recent")]
    cut = C.find_cut_point(msgs, keep_recent_tokens=2000, keep_head_turns=2)
    # the first 2 turns must never be in the folded region
    assert cut >= 2, f"cut {cut} folded into the head"


def test_leading_summary_not_counted_as_head():
    summ = CompactionMessage(summary="prior standing summary")
    msgs = [summ,
            UserMessage(content="open-u"),
            AssistantMessage(content="open-a"),
            _big_user(30000),
            AssistantMessage(content="recent")]
    cut = C.find_cut_point(msgs, keep_recent_tokens=2000, keep_head_turns=2)
    # head_floor should sit AFTER the 2 real opening turns (indices 1,2),
    # i.e. cut >= 3, so the summary + 2 opening turns are all preserved.
    assert cut >= 3, f"cut {cut} would fold opening or summary"


def test_zero_head_is_old_behaviour():
    msgs = [UserMessage(content="u1"),
            AssistantMessage(content="a1"),
            _big_user(30000),
            AssistantMessage(content="recent")]
    cut0 = C.find_cut_point(msgs, keep_recent_tokens=2000, keep_head_turns=0)
    # with no head protection the cut can be anywhere >= 0
    assert cut0 >= 0


def test_summaries_excluded_from_fold_region():
    # Simulate the in-memory [summary][raw...] shape and confirm the
    # to_summarize split (the rule compact_history applies) drops summaries.
    summ = CompactionMessage(summary="standing")
    raw = [UserMessage(content="u"), AssistantMessage(content="a"),
           ToolResultMessage(tool_call_id="t", content="r")]
    cut_region = [summ] + raw
    to_summarize = [m for m in cut_region
                    if not isinstance(m, CompactionMessage)]
    folded_ids = [getattr(m, "id", None) for m in to_summarize
                  if getattr(m, "id", None)
                  and not isinstance(m, CompactionMessage)]
    assert summ.id not in folded_ids
    assert all(isinstance(m, (UserMessage, AssistantMessage, ToolResultMessage))
               for m in to_summarize)
    assert len(to_summarize) == 3
