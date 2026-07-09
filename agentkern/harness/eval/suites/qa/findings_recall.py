"""E6: qa recall - does the findings plumbing round-trip? Fixture store gets
3 findings; a scripted turn calls search_findings; the assert reads the tool
RESULT body + final assistant content (the VALUE region - 955 assert-blind class),
never the prompt. baseline arm: no store, no findings -> key string ABSENT."""
from __future__ import annotations
import json

from agentkern.harness.eval.record import make_record

KEY = "ZEPHYR-MARKER-7731"

SUITE_META = {
    "scenario_id": "qa_findings_recall",
    "suite": "qa",
    "tier": "S",
    "arm_flags": ["baseline", "full"],
    "grader": "deterministic",
    "asserts": ["search_called", "key_in_value_region", "baseline_key_absent"],
}


def _full_arm() -> list:
    from agentkern.harness import HarnessRun, ScriptedLLM
    script = ScriptedLLM([
        [("tool_start", {"id": "q1", "name": "search_findings", "index": 0}),
         ("tool_arg", {"chunk": json.dumps({"query": "zephyr deploy port"}), "index": 0})],
        [("text", "Per the stored finding, the answer is {resolved}.")],
    ])
    asserts = []
    with HarnessRun(script=script) as h:
        # seed 3 findings on the TMP store (db_path already repointed)
        from agentkern.store_files import save_finding
        # 1036b: path-first signature; DISTINCT paths (same path = supersession
        # would eat fixtures #1/#3 - append-only supersede semantics)
        save_finding("eval/alpha.md", "Alpha note", "unrelated body one", "qt_session")
        save_finding("eval/zephyr.md", "Zephyr deploy", "the deploy port is " + KEY, "qt_session")
        save_finding("eval/gamma.md", "Gamma note", "unrelated body three", "qt_session")
        trace = h.run("what is the zephyr deploy port?")
    events = getattr(trace, "events", [])
    ends = [e for e in events if getattr(e, "type", "") == "tool_execution_end"
            and (e.data or {}).get("name") == "search_findings"]
    asserts.append({"name": "search_called", "pass": bool(ends),
                    "detail": f"{len(ends)} search_findings call(s)"})
    # VALUE region = the tool result body (955: never the prompt echo)
    hit = any(KEY in str((e.data or {}).get("result", "")) for e in ends)
    asserts.append({"name": "key_in_value_region", "pass": hit,
                    "detail": "key in tool_result body" if hit else "key ABSENT from result body"})
    return asserts


def _baseline_arm() -> list:
    from agentkern.harness.eval.baseline_driver import BaselineRun
    from agentkern.harness.driver import ScriptedLLM
    script = ScriptedLLM([[("text", "I have no stored findings to consult.")]])
    b = BaselineRun(script=script, window_tokens=8000)
    b.run("what is the zephyr deploy port?")
    blob = json.dumps(b.messages)
    return [{"name": "baseline_key_absent", "pass": KEY not in blob,
             "detail": "no findings machinery in the baseline arm"},
            {"name": "baseline_honest", "pass": b.metrics["findings_written"] == 0,
             "detail": ""}]


def run(arm: str, k_index: int, model: str, config_hash: str) -> dict:
    asserts = _full_arm() if arm == "full" else _baseline_arm()
    return make_record(
        scenario_id=SUITE_META["scenario_id"], suite=SUITE_META["suite"],
        tier=SUITE_META["tier"], model=model, config_hash=config_hash,
        arm=arm, k_index=k_index,
        passed=all(a["pass"] for a in asserts), asserts=asserts,
        artifacts=None)
