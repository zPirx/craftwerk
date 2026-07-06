"""883 A4.2 active-consult: agent CALLS defer_compaction(reason) mid-run
(not a pre-set option); the honor path defers. keep_recent_tokens=2000 so a fold
COULD fire - proving defer PREVENTS it. Asserts the DECISION (deferred), never
fold_fired (874: a later checkpoint re-fires after the one-shot is consumed).
Run: PYTHONPATH=src python3 agentkern/harness/scenarios/active_consult.py"""
import sys
from agentkern.harness.driver import HarnessRun, ScriptedLLM
from agentkern.ai_client import SERVER_MARGIN
from agentkern.agent_types import UserMessage, AssistantMessage


def run(live=False):
    HARD = 12000                       # seed over soft trigger, under ceiling
    ceiling = HARD - SERVER_MARGIN     # defer allowed BELOW this (in band)
    seed = []
    for i in range(20):
        seed.append(UserMessage(content=("q%d " % i) * 60))
        seed.append(AssistantMessage(content=("a%d " % i) * 60))
    # NO defer_compaction in options - the AGENT sets it via the tool.
    # keep_recent_tokens LOW so a real fold could fire (else keep-tail no-ops
    # it before defer matters - the 882 bug).
    opts = {"context_window": HARD, "context_hard_limit": HARD,
            "compaction_trigger_tokens": 10, "keep_recent_tokens": 2000,
            "disable_size_cap": True, "force_window": HARD}
    script = ScriptedLLM([
        [["tool_start", {"id": "d1", "name": "defer_compaction", "index": 0}],
         ["tool_arg", {"index": 0,
                       "chunk": '{"reason": "mid-investigation, in band"}'}]],
        [["text", "deferred via the tool"]],
    ])
    with HarnessRun(script=script, live=live, options=opts,
                    seed_turns=seed) as h:
        tr = h.run("note the context and defer")

    called = "defer_compaction" in tr.tool_sequence()
    deferred = tr.deferred()
    _stats = [e for e in tr.of_type("compaction_status")
              if isinstance(e.data, dict) and e.data.get("deferred")]
    reason = (_stats[0].data.get("defer_reason") if _stats else "") or ""
    print("tool_called:", called, "| deferred:", deferred, "| reason:", repr(reason))
    assert called, "agent must CALL defer_compaction (active consult)"
    assert deferred, "tool->honor-path seam: defer must be honored in band"
    assert "mid-investigation" in reason, "agent reason must reach the bus event"
    print("\u2705 active_consult: agent-called defer HONORED in band; "
          "reason surfaced on the bus")


if __name__ == "__main__":
    run(live="--live" in sys.argv)
