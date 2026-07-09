"""P3/1019 split_pair_snap (pure cut-point invariant): find_cut_point must
NEVER return a cut that leaves an assistant tool-call turn kept (>= cut) while any
of its results fold (< cut) - the 528 split / delta-349 class. The fix lives in
_tail_is_self_contained (patch1018, bidirectional); this exercises it directly, no
LLM/server/store (874: assert the decision the feature owns). Covers single-call,
multi-call, and results-on-both-sides straddles.
Run: PYTHONPATH=src python3 agentkern/harness/scenarios/split_pair_snap.py"""
import sys
from agentkern.compaction import find_cut_point, _tail_is_self_contained, _tool_call_ids
from agentkern.agent_types import (UserMessage, AssistantMessage, ToolResultMessage)


class _TC:
    def __init__(self, i): self.id = i; self.name = "read_file"; self.args = {}; self.index = 0


def _caller(*ids):
    m = AssistantMessage(content="", tool_calls=[])
    m.tool_calls = [_TC(i) for i in ids]
    return m


def _result(cid, bulk=1):
    return ToolResultMessage(content=("x " * (bulk * 50)), tool_call_id=cid)


def _no_split(msgs, cut):
    """No kept caller has a folded result; no kept result has a folded caller."""
    kept_calls = set()
    for m in msgs[cut:]:
        kept_calls |= _tool_call_ids(m)
    kept_results = {getattr(m, "tool_call_id", "") for m in msgs[cut:]
                    if isinstance(m, ToolResultMessage)}
    orphan_callers = [c for c in kept_calls if c not in kept_results]
    orphan_results = [r for r in kept_results if r and r not in kept_calls]
    return not orphan_callers and not orphan_results, orphan_callers, orphan_results


def _bulk_seed(n):
    s = []
    for i in range(n):
        s.append(UserMessage(content=("q%d " % i) * 60))
        s.append(AssistantMessage(content=("a%d " % i) * 60))
    return s


def run(live=False):
    cases = []

    # Case A: single-call pair near the tail budget boundary.
    a = _bulk_seed(16) + [UserMessage(content="u"), _caller("A1"), _result("A1", 8)] \
        + _bulk_seed(2)
    cases.append(("single-call", a))

    # Case B: multi-call caller (like real seq 2865 with 6 calls) - ALL results
    # must stay with the caller or all fold.
    b = _bulk_seed(16) + [UserMessage(content="u"), _caller("B1", "B2", "B3"),
                          _result("B1", 6), _result("B2", 6), _result("B3", 6)] \
        + _bulk_seed(2)
    cases.append(("multi-call", b))

    # Case C: a caller whose results sit far apart (both sides of a naive cut).
    c = _bulk_seed(10) + [UserMessage(content="u"), _caller("C1", "C2"),
                          _result("C1", 10)] + _bulk_seed(6) + [_result("C2", 10)] \
        + _bulk_seed(2)
    cases.append(("both-sides", c))

    failures = []
    for name, msgs in cases:
        # force a small keep_recent so the cut wants to land mid-list
        cut = find_cut_point(msgs, keep_recent_tokens=1200, keep_head_turns=0)
        ok_gate = _tail_is_self_contained(msgs, cut)
        ok_direct, oc, orr = _no_split(msgs, cut)
        print("case %-11s cut=%-3d gate=%s no_split=%s orphan_callers=%s orphan_results=%s"
              % (name, cut, ok_gate, ok_direct, oc, orr))
        if not (ok_gate and ok_direct):
            failures.append(name)

    assert not failures, ("find_cut_point SPLIT a pair in: %s (the 528 regression)"
                          % ", ".join(failures))
    print("\u2705 split_pair_snap: find_cut_point never splits a call-pair "
          "(single/multi/both-sides all clean)")


if __name__ == "__main__":
    run(live="--live" in sys.argv)
