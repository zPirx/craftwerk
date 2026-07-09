"""E1: the result record - one JSONL line per scenario-run. Pure, no IO.
Schema: eval-harness.md s3.3 / implementation-guide s3.1."""
from __future__ import annotations
import hashlib
import json
import time

ARMS = ("baseline", "full")

REQUIRED = ("scenario_id", "suite", "tier", "model", "config_hash", "arm",
            "k_index", "pass", "asserts", "metrics", "artifacts", "ts")

METRIC_KEYS = ("tokens", "tool_calls", "fold_events", "findings_written",
               "prefix_breaks", "reprocess_events")


def config_hash(model_config: dict | None, options: dict | None) -> str:
    """ONE provenance vocabulary: the SAME payload/hash shape as
    ai_client._stamp_session_config1015 (P0/1015). Pure - no store write."""
    mc = model_config if isinstance(model_config, dict) else {}
    opt = options if isinstance(options, dict) else {}
    model_card = {k: mc.get(k) for k in ("model", "name", "id", "n_ctx", "chat_template")
                  if k in mc}
    preset = opt.get("agent_mode") or opt.get("preset")
    flags = {k: opt.get(k) for k in ("curation_eagerness", "allow_agent_delete",
             "context_hard_limit", "active_skill_name") if k in opt}
    prompt_set = opt.get("_findings_index_frozen", "")
    try:
        from agentkern import __version__ as akver
    except Exception:
        akver = "unknown"
    payload = {
        "model_card_hash": hashlib.sha1(json.dumps(model_card, sort_keys=True).encode()).hexdigest()[:16],
        "preset": preset,
        "component_flags": flags,
        "prompt_set_hash": hashlib.sha1((prompt_set or "").encode()).hexdigest()[:16],
        "agentkern_version": akver,
    }
    return hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def make_record(*, scenario_id, suite, tier, model, config_hash, arm, k_index,
                passed, asserts, metrics=None, artifacts=None, ts=None) -> dict:
    m = {k: 0 for k in METRIC_KEYS}
    m.update(metrics or {})
    return {"scenario_id": scenario_id, "suite": suite, "tier": tier,
            "model": model, "config_hash": config_hash, "arm": arm,
            "k_index": int(k_index), "pass": bool(passed),
            "asserts": list(asserts), "metrics": m,
            "artifacts": artifacts, "ts": ts if ts is not None else time.time()}


def validate_record(d) -> list[str]:
    """Return [] if valid, else named errors (never raises)."""
    errs = []
    if not isinstance(d, dict):
        return ["record is not a dict"]
    for k in REQUIRED:
        if k not in d:
            errs.append(f"missing field: {k}")
    if errs:
        return errs
    if d["arm"] not in ARMS:
        errs.append(f"arm not in {ARMS}: {d['arm']!r}")
    if not isinstance(d["k_index"], int) or d["k_index"] < 0:
        errs.append(f"k_index not a non-negative int: {d['k_index']!r}")
    if not isinstance(d["pass"], bool):
        errs.append(f"pass not bool: {d['pass']!r}")
    if not isinstance(d["asserts"], list):
        errs.append("asserts not a list")
    else:
        for i, a in enumerate(d["asserts"]):
            if not isinstance(a, dict) or "name" not in a or "pass" not in a:
                errs.append(f"asserts[{i}] missing name/pass")
            elif not isinstance(a["pass"], bool):
                errs.append(f"asserts[{i}].pass not bool")
        if d["pass"] and any(not a.get("pass") for a in d["asserts"]
                             if isinstance(a, dict)):
            errs.append("pass=True but a member assert failed (684 vacuous-pass class)")
    if not isinstance(d["metrics"], dict):
        errs.append("metrics not a dict")
    if not (isinstance(d["config_hash"], str) and len(d["config_hash"]) == 16):
        errs.append(f"config_hash not a 16-char str: {d['config_hash']!r}")
    return errs
