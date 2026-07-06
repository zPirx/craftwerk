"""884/885 A4.2 keep_result: agent pins a whale so the 583 turn-end cap
SKIPS it. whale_583 (sibling) asserts the whale is auto-evicted; here the agent
calls keep_result(tcid) and the whale SURVIVES. Cap ARMED. Asserts the WHALE's
own event_id is NOT in the evicted set (pin->cap-skip), never a tool-name match
(885: evictions() returns ids, not names - the 684 vacuous-pass class).
Run: PYTHONPATH=src python3 agentkern/harness/scenarios/keep_result_884.py"""
import sys
from agentkern.harness.driver import HarnessRun, ScriptedLLM


def run(live=False):
    opts = {"context_window": 10000, "context_hard_limit": 10000}
    files = {"whale.txt": {"content": "lorem ipsum dolor sit amet consectetur ",
                           "repeat": 1200}}
    script = ScriptedLLM([
        [["tool_start", {"id": "tc1", "name": "read_file", "index": 0}],
         ["tool_arg", {"index": 0, "chunk": '{"path": "whale.txt"}'}]],
        [["tool_start", {"id": "kc1", "name": "keep_result", "index": 0}],
         ["tool_arg", {"index": 0,
                       "chunk": '{"tool_call_id": "tc1", "reason": "still comparing against it"}'}]],
        [["text", "kept the whale live"]],
    ])
    with HarnessRun(script=script, live=live, options=opts, files=files) as h:
        sid = h.session_id
        tr = h.run("read the big file and keep it")

        # Resolve the whale's event_id by its tcid (tc1). A PINNED row won't
        # come back from live_tool_result_ids (it filters pinned=0), so query
        # the store directly for tc1's row + its in_context/pinned state.
        from agentkern import store_db
        import json as _json
        whale_eid, whale_ic, whale_pin = None, None, None
        with store_db.connect() as c:
            rows = c.execute(
                "SELECT t.event_id, t.tool_calls_json, "
                "COALESCE(t.in_context,1), COALESCE(t.pinned,0) "
                "FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='tool_result'", (sid,)).fetchall()
        for eid, tcj, ic, pin in rows:
            try:
                cid = (_json.loads(tcj or "{}") or {}).get("tool_call_id")
            except Exception:
                cid = None
            if cid == "tc1":
                whale_eid, whale_ic, whale_pin = eid, ic, pin

    called = "keep_result" in tr.tool_sequence()
    evicted = set(tr.evictions())     # event_ids with in_context=2
    print("tool_called:", called, "| whale_eid:", whale_eid,
          "| in_context:", whale_ic, "| pinned:", whale_pin,
          "| whale_in_evicted:", whale_eid in evicted)
    assert called, "agent must CALL keep_result (eviction-defer)"
    assert whale_eid is not None, "whale tool_result (tc1) not found in store"
    assert whale_pin == 1, "keep_result must have PINNED the whale row"
    assert whale_eid not in evicted, \
        "pinned whale must SURVIVE the turn-end cap (pin->cap-skip)"
    assert whale_ic != 2, "whale must NOT be evicted (in_context != 2)"
    print("\u2705 keep_result: whale pinned (pinned=1, in_context=%s); the 583 "
          "cap SKIPPED it - pin->cap-skip proven on the WHALE's own id" % whale_ic)


if __name__ == "__main__":
    run(live="--live" in sys.argv)
