"""agentkern contract shapes - the frozen seam BOTH hosts assert against.
REQUIRED keys per structure; extra keys allowed (hosts enrich, core never removes).
Bump = deliberate API change, both hosts re-run tests/test_contract.py first."""

CONTRACT_VERSION = 2

STREAM_PROGRESS = {"total", "cache", "processed", "time_ms"}  # 782 pp-eta seam

MANIFEST_COMMON = {
    "event_id", "seq", "kind", "in_context", "in_assembler",
    "tokens", "preview",
}
MANIFEST_TURN = MANIFEST_COMMON | {
    "role", "status", "pinned", "full_tokens", "path",
    "tool_call_id", "is_duplicate_of", "staleness_score",
    "skill_span", "skill_span_active", "skill_span_id", "agent_mode",
}
MANIFEST_SUMMARY = MANIFEST_COMMON | {
    "level", "covers_from_seq", "covers_to_seq",
    "original_tokens", "turns_folded", "compression_ratio",
    "folded_duplicates",
}

HISTORY_UI_TURN = {
    "seq", "kind", "role", "content", "event_id", "pinned",
    "in_context", "state", "preview", "thinking", "token_count",
}
HISTORY_UI_TURN_ASSISTANT = {"tool_calls"}          # additional, role=assistant
HISTORY_UI_TURN_TOOLRESULT = {"tool_call_id", "is_error"}  # additional, role=tool_result
HISTORY_UI_COMPACTION = {
    "seq", "kind", "role", "content", "title", "covers_from_seq",
    "covers_to_seq", "level", "folded_tokens", "summary_tokens",
}
HISTORY_UI_STATES = {"live", "folded", "evicted"}

LIST_SUMMARIES_ROW = {
    "event_id", "level", "covers_from_seq", "covers_to_seq",
    "preview", "length", "summary_tokens", "folded_tokens",
}

LIST_SESSIONS_ROW = {"session_id", "turns", "last"}

READ_TURNS_ROW = {"turn_id", "role", "content"}


def check_keys(row, required, label):
    """Return [] if row carries every required key, else violation strings."""
    missing = required - set(row)
    return [f"{label}: missing {sorted(missing)}"] if missing else []


def check_history_ui(rows):
    """Full invariant walk over a history_ui() result. Returns violations."""
    v = []
    prev = None
    for i, r in enumerate(rows):
        kind = r.get("kind")
        if kind == "turn":
            v += check_keys(r, HISTORY_UI_TURN, f"turn[{i}]")
            if r.get("role") == "assistant":
                v += check_keys(r, HISTORY_UI_TURN_ASSISTANT, f"assistant[{i}]")
            if r.get("role") == "tool_result":
                v += check_keys(r, HISTORY_UI_TURN_TOOLRESULT, f"tool_result[{i}]")
            if r.get("state") not in HISTORY_UI_STATES:
                v.append(f"turn[{i}]: bad state {r.get('state')!r}")
        elif kind == "compaction":
            v += check_keys(r, HISTORY_UI_COMPACTION, f"compaction[{i}]")
        else:
            v.append(f"row[{i}]: unknown kind {kind!r}")
        if prev is not None and r["seq"] < prev:
            v.append(f"row[{i}]: seq order violated ({r['seq']} < {prev})")
        prev = r["seq"]
    return v


def check_manifest(rows):
    v = []
    for i, r in enumerate(rows):
        kind = r.get("kind")
        if kind == "summary":
            v += check_keys(r, MANIFEST_SUMMARY, f"manifest.summary[{i}]")
        else:
            v += check_keys(r, MANIFEST_TURN, f"manifest.turn[{i}]")
        if v and i > 3:
            break  # shape errors repeat; 3 examples suffice
    return v
