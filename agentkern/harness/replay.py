"""690 replay self-calibration: re-run a past session's user turns against
the CURRENT core; stored assistant turns = the script; the trace summary is
the diffable shape. Reads the real store READ-ONLY (before HarnessRun repoints
db_path); the replay itself runs in the fresh tmp universe."""
import json
from pathlib import Path


def session_to_script_and_prompts(session_id: str):
    """Extract (prompts, scripted_turns) from a stored session. Must run
    BEFORE HarnessRun.__enter__ (db_path repoint)."""
    from agentkern.session_store import load_turns
    msgs = load_turns(session_id, include_hidden=True)
    prompts, turns = [], []
    for m in msgs:
        kind = type(m).__name__
        if kind == "UserMessage":
            prompts.append(m.content or "")
        elif kind == "AssistantMessage":
            evs = []
            th = getattr(m, "thinking", None)
            if th:
                evs.append(("thinking", th))
            if m.content:
                evs.append(("text", m.content))
            for i, tc in enumerate(getattr(m, "tool_calls", None) or []):
                evs.append(("tool_start", {"id": tc.id, "name": tc.name, "index": i}))
                args = tc._raw_args or json.dumps(tc.args or {})
                evs.append(("tool_arg", {"chunk": args, "index": i}))
            evs.append(("end", None))
            turns.append(evs)
    return prompts, turns


def replay_session(session_id: str = "qt_session", max_prompts: int | None = None,
                   options: dict | None = None, rebaseline: bool = False) -> dict:
    """Replay -> trace summary dict. Tool RESULTS come from the CURRENT core
    executing the scripted calls - that is the calibration."""
    from agentkern.harness.driver import HarnessRun, ScriptedLLM
    prompts, turns = session_to_script_and_prompts(session_id)
    if max_prompts:
        prompts = prompts[:max_prompts]
    if not prompts:
        return {"error": f"no user turns in session '{session_id}'"}
    with HarnessRun(script=ScriptedLLM(turns), options=options or {}) as h:
        for p in prompts:
            h.run(p)
        s = h.trace.summary()
    s["replayed_prompts"] = len(prompts)
    s["scripted_turns"] = len(turns)
    # patch691: baseline diff (documents kind='replay_baseline', real store)
    base = _load_baseline(session_id)
    if base is None or rebaseline:
        _persist_baseline(session_id, s)
        s["baseline_diff"] = None
        s["baseline_status"] = "written" if base is None else "rebaselined"
    else:
        s["baseline_diff"] = diff_summaries(base, s)
        s["baseline_status"] = "compared"
    return s


# --- patch691: baseline persistence + diff (REAL store, post-HarnessRun) ---
_DIFF_KEYS = ("tools", "fold_fired", "keep_from", "evicted", "thinking_tokens", "turns", "prefix_breaks", "hygiene")

def _baseline_path(session_id):
    p = Path(__file__).resolve().parent / "baselines"
    p.mkdir(exist_ok=True)
    return p / (str(session_id) + ".json")

def _load_baseline(session_id):
    # patch762: file-first (hermetic); old DB row = read-only migration fallback
    fp = _baseline_path(session_id)
    if fp.exists():
        return json.loads(fp.read_text())
    return _load_baseline_db(session_id)

def _load_baseline_db(session_id):
    import json as _j
    from agentkern.store_db import connect
    c = connect()
    try:
        row = c.execute(
            "SELECT body FROM documents WHERE kind='replay_baseline' AND path=? "
            "ORDER BY event_id DESC LIMIT 1", (session_id,)).fetchone()
    finally:
        c.close()
    return _j.loads(row[0]) if row else None

def _persist_baseline(session_id, summary):
    # patch762: write file, never the store
    fp = _baseline_path(session_id)
    fp.write_text(json.dumps(summary, indent=1))
    return str(fp)

def _persist_baseline_db_DEAD(session_id, summary):
    import json as _j
    from agentkern.store_db import connect, append_event
    c = connect()
    try:
        eid, _seq = append_event(c, "session", "replay_baseline", session_id)
        c.execute("INSERT INTO documents(event_id, kind, path, body) VALUES (?,?,?,?)",
                  (eid, "replay_baseline", session_id, _j.dumps(summary)))
        c.commit()
    finally:
        c.close()

def diff_summaries(base, cur):
    """Deltas over _DIFF_KEYS; equal -> {}."""
    out = {}
    for k in _DIFF_KEYS:
        b, n = base.get(k), cur.get(k)
        if b != n:
            out[k] = {"baseline": b, "current": n}
    return out
