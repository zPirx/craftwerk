"""690 replay self-calibration: re-run a past session's user turns against
the CURRENT core; stored assistant turns = the script; the trace summary is
the diffable shape. Reads the real store READ-ONLY (before HarnessRun repoints
db_path); the replay itself runs in the fresh tmp universe."""
import json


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
                   options: dict | None = None) -> dict:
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
    return s
