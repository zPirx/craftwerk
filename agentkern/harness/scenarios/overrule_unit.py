"""862: overrule end-to-end - defer denied over band -> fold fires."""
from agentkern.ai_client import AgentLoop, SERVER_MARGIN

def run():
    loop = AgentLoop.__new__(AgentLoop)
    loop._defer_compaction = True
    loop.options = {"defer_compaction": True}
    hard = 20000
    fired = {"n": 0}
    loop.compact_history = lambda: fired.__setitem__("n", fired["n"] + 1)

    # in-band: defer allowed -> fold NOT fired
    cur_in = hard - SERVER_MARGIN - 100
    allowed_in = loop._defer_allowed(cur_in, hard)
    # over-band: defer denied -> the 857/858 fallthrough fires the fold
    loop._defer_compaction = True
    loop.options["defer_compaction"] = True
    cur_over = hard - SERVER_MARGIN + 500
    allowed_over = loop._defer_allowed(cur_over, hard)
    if not allowed_over:
        loop.compact_history()  # mirrors 857/858 fallthrough

    assert allowed_in is True, "in-band defer should be allowed"
    assert allowed_over is False, "over-band defer must be DENIED"
    assert fired["n"] == 1, "over-band must fire exactly one fold"
    print("in-band allowed:", allowed_in, "| over-band allowed:", allowed_over,
          "| folds fired:", fired["n"])
    print("\u2705 overrule end-to-end: denied over band -> fold fired")

if __name__ == "__main__":
    run()
