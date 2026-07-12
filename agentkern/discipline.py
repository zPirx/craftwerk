"""Tier-0 discipline scan (procedural-memory s4.2/s4.5): regex gates over
outgoing draft text, advisory-annotate only at this rung. Pure layer - no Qt,
no host imports; extends the one gate, never a second (s6.5)."""
import json
import re
from agentkern import store_db


def active_entries(conn=None):
    """All status='active' discipline rows as dicts."""
    c = conn or store_db.connect()
    cols = ["event_id", "rule", "mechanism", "phase", "scope", "surface",
            "trigger_op", "trigger_pattern", "check", "maturity",
            "enforcement", "trigger_semantic", "source_refs", "status",
            "supersedes"]
    rows = c.execute(
        'SELECT event_id, rule, mechanism, phase, scope, surface, trigger_op,'
        ' trigger_pattern, "check", maturity, enforcement, trigger_semantic,'
        " source_refs, status, supersedes FROM discipline"
        " WHERE status='active'").fetchall()
    return [dict(zip(cols, r)) for r in rows]


def scan_draft(text, surface="patch", conn=None):
    """Match every active gate whose trigger_pattern fires on text.
    Returns hit dicts; a broken regex is skipped (advisory tier fails open,
    logged via the hit list's 'error' entry - never raises into dispatch)."""
    hits = []
    for e in active_entries(conn):
        if e["mechanism"] != "gate" or not e["trigger_pattern"]:
            continue
        if e["surface"] not in (surface, "both"):
            continue
        try:
            if re.search(e["trigger_pattern"], text):
                hits.append(e)
        except re.error:
            hits.append({**e, "error": "bad trigger_pattern regex"})
    return hits


def record_fires(hits, session_id="qt_session", conn=None):
    """One gate_fired event per hit (no silent discipline, s5.7).
    Returns the annotation block for the tool result, or '' if no hits."""
    if not hits:
        return ""
    c = conn or store_db.connect()
    lines = []
    for h in hits:
        store_db.append_event(c, "session", "gate_fired", session_id)
        lines.append("- " + h["rule"] + " (check: " + (h.get("check") or "advisory") + ")")
    c.commit()
    return "[DISCIPLINE advisory - " + str(len(hits)) + " gate(s) fired]\n" + "\n".join(lines)
