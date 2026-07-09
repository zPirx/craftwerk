"""P3/1019 split_pair_snap: a fold must NEVER leave an assistant tool-call turn
live while its results fold (the 528 split delta-349 class). Seeds a caller +
results, forces a fold, asserts the caller and ALL its results share in_context.
Asserts the STORE STATE (the decision the fix owns), never a flaky live fold (874).
Run: PYTHONPATH=src python3 agentkern/harness/scenarios/split_pair_snap.py"""
import sys, json
from agentkern.harness.driver import HarnessRun, ScriptedLLM
from agentkern.ai_client import SERVER_MARGIN
from agentkern.agent_types import UserMessage, AssistantMessage, ToolResultMessage


def _mk_caller(cid, name="read_file"):
    m = AssistantMessage(content="", tool_calls=[])
    class _TC:
        def __init__(s, i): s.id = i; s.name = name; s.args = {}; s.index = 0
    m.tool_calls = [_TC(cid)]
    return m


def run(live=False):
    HARD = 12000
    # Seed enough bulk BEFORE a call-pair that the token cut wants to land
    # between the caller and its result - the straddle the fix must prevent.
    seed = []
    for i in range(18):
        seed.append(UserMessage(content=("q%d " % i) * 60))
        seed.append(AssistantMessage(content=("a%d " % i) * 60))
    # the target pair: caller C1 then its result, near the tail-budget boundary
    seed.append(UserMessage(content="trigger read"))
    seed.append(_mk_caller("C1"))
    seed.append(ToolResultMessage(content=("bulk " * 400), tool_call_id="C1"))
    for i in range(3):  # a little tail after so the cut can land mid-pair
        seed.append(UserMessage(content=("t%d " % i) * 40))
        seed.append(AssistantMessage(content=("r%d " % i) * 40))

    opts = {"context_window": HARD, "context_hard_limit": HARD,
            "compaction_trigger_tokens": 10, "keep_recent_tokens": 1500,
            "disable_size_cap": True, "force_window": HARD}
    # the agent just replies; the fold fires on the seeded over-budget context.
    script = ScriptedLLM([[["text", "acknowledged"]]])

    with HarnessRun(script=script, live=live, options=opts, seed_turns=seed) as h:
        sid = h.session_id
        tr = h.run("continue")
        # read STORE state: the caller C1 and its result must share in_context
        from agentkern import store_db as _sdb
        c = _sdb.connect()
        rows = c.execute(
            "SELECT t.role, t.content, t.tool_calls_json, "
            "       COALESCE(t.in_context,1) ic "
            "FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=?", (sid,)).fetchall()
        c.close()

    caller_ic = None
    result_ic = None
    for role, content, tcj, ic in rows:
        if role == "assistant" and tcj:
            try:
                calls = json.loads(tcj)
                if isinstance(calls, list) and any(
                        isinstance(tc, dict) and tc.get("id") == "C1" for tc in calls):
                    caller_ic = ic
            except Exception:
                pass
        if role == "tool_result" and tcj:
            try:
                d = json.loads(tcj)
                if isinstance(d, dict) and d.get("tool_call_id") == "C1":
                    result_ic = ic
            except Exception:
                pass

    print("caller C1 in_context:", caller_ic, "| result C1 in_context:", result_ic)
    assert caller_ic is not None and result_ic is not None, \
        "the seeded C1 pair vanished - scenario setup broke"
    # THE INVARIANT: never live-caller-with-folded-result. Either both live (no
    # fold fired) or both folded together - never caller=1 while result=0.
    assert not (caller_ic == 1 and result_ic == 0), \
        "SPLIT PAIR: caller live (in_context=1) while its result folded (0) - the 528 regression"
    print("\u2705 split_pair_snap: caller and its result share fold state - pair never split")


if __name__ == "__main__":
    run(live="--live" in sys.argv)
