"""E3: suite member #1 - the P3/1019 split_pair_snap invariant, promoted.
Calls the EXISTING scenario module's helpers/checks (1019); re-implements nothing.
Pure (no HarnessRun, no store) -> artifacts=None, arm=full only."""
from __future__ import annotations

from agentkern.harness.eval.record import make_record

SUITE_META = {
    "scenario_id": "split_pair_snap",
    "suite": "curation",
    "tier": "S",
    "arm_flags": ["full"],   # pure cut-invariant: no baseline meaning (guide E4)
    "grader": "deterministic",
    "asserts": ["gate_self_contained", "no_split_direct"],
}


def run(arm: str, k_index: int, model: str, config_hash: str) -> dict:
    from agentkern.compaction import find_cut_point, _tail_is_self_contained
    from agentkern.harness.scenarios import split_pair_snap as scn

    cases = [
        ("single-call", scn._bulk_seed(16) + [
            __import__("agentkern.agent_types", fromlist=["UserMessage"]).UserMessage(content="u"),
            scn._caller("A1"), scn._result("A1", 8)] + scn._bulk_seed(2)),
        ("multi-call", scn._bulk_seed(16) + [
            __import__("agentkern.agent_types", fromlist=["UserMessage"]).UserMessage(content="u"),
            scn._caller("B1", "B2", "B3"), scn._result("B1", 6),
            scn._result("B2", 6), scn._result("B3", 6)] + scn._bulk_seed(2)),
        ("both-sides", scn._bulk_seed(10) + [
            __import__("agentkern.agent_types", fromlist=["UserMessage"]).UserMessage(content="u"),
            scn._caller("C1", "C2"), scn._result("C1", 10)] + scn._bulk_seed(6)
            + [scn._result("C2", 10)] + scn._bulk_seed(2)),
    ]
    asserts = []
    for name, msgs in cases:
        cut = find_cut_point(msgs, keep_recent_tokens=1200, keep_head_turns=0)
        ok_gate = bool(_tail_is_self_contained(msgs, cut))
        ok_direct, oc, orr = scn._no_split(msgs, cut)
        asserts.append({"name": f"gate_self_contained[{name}]", "pass": ok_gate,
                        "detail": f"cut={cut}"})
        asserts.append({"name": f"no_split_direct[{name}]", "pass": bool(ok_direct),
                        "detail": f"orphan_callers={oc} orphan_results={orr}"})
    return make_record(
        scenario_id=SUITE_META["scenario_id"], suite=SUITE_META["suite"],
        tier=SUITE_META["tier"], model=model, config_hash=config_hash,
        arm=arm, k_index=k_index,
        passed=all(a["pass"] for a in asserts), asserts=asserts,
        artifacts=None)
