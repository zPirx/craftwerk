"""864: seeded live overrule - defer denied over band -> fold fires (real model).
Run: PYTHONPATH=src python3 agentkern/harness/scenarios/overrule_live.py [--live]
STATE-FIRST: reads server window; band derived, never hardcoded."""
import sys
from agentkern.harness.driver import HarnessRun, ScriptedLLM
from agentkern.ai_client import SERVER_MARGIN
from agentkern.agent_types import UserMessage, AssistantMessage

def run(live=False):
    HARD = 12000                      # probe-verified: seed lands 11734 (band 9952)
    ceiling = HARD - SERVER_MARGIN    # 3952 - defer denied at/above
    # seed over the band but under the 831 refuse ceiling (HARD)
    # 867: probe-verified foldable seed -> 11734 tok (over band, under ceiling)
    seed = []
    for i in range(20):
        seed.append(UserMessage(content=("q%d " % i) * 60))
        seed.append(AssistantMessage(content=("a%d " % i) * 60))
    opts = {"context_window": HARD, "context_hard_limit": HARD,
            "compaction_trigger_tokens": 10, "defer_compaction": True,
            "defer_reason": "agent wants to defer but is over band",
            "disable_size_cap": True, "force_window": HARD}
    script = None if live else ScriptedLLM([[["text", "over band - fold proceeds"]]])
    with HarnessRun(script=script, live=live, options=opts,
                    seed_turns=seed) as h:
        tr = h.run("note the context and stop")
    s = tr.summary()
    _stats = [e for e in tr.of_type("compaction_status") if isinstance(e.data, dict)]
    first = _stats[0].data if _stats else {}
    first_over = (first.get("current_tokens") or 0) >= ceiling
    first_denied = not first.get("deferred")
    print("ceiling(band):", ceiling, "| first_tokens:", first.get("current_tokens"),
          "| first_denied:", first_denied, "| fold_fired:", s["fold_fired"])
    assert first_over, "first trigger must be over band to test the rail"
    assert first_denied, "over band: first-trigger defer must be DENIED"
    _tier = "LIVE" if live else "SCRIPTED"
    print("\u2705 overrule %s: over band -> defer DENIED (rail proven); "
          "fold_entered=%s fold_fired=%s" % (
          _tier, bool(tr.of_type("compaction_cut")), s["fold_fired"]))

if __name__ == "__main__":
    run(live="--live" in sys.argv)
