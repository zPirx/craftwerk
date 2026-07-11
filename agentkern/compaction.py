# craftwerk/core/compaction.py
import json
from typing import List, Tuple
from agentkern.agent_types import (
    AgentMessage, UserMessage, AssistantMessage, ToolResultMessage, CompactionMessage
)

def extract_file_ops(messages: list[AgentMessage]) -> tuple[list[str], list[str]]:
    """Extract read and modified file paths from tool calls in a message list."""
    read_files, modified_files = set(), set()
    for msg in messages:
        if isinstance(msg, AssistantMessage):
            for tc in msg.tool_calls:
                if tc.name in ("read_file", "search_file_content"):
                    read_files.add(tc.args.get("path") or tc.args.get("directory", ""))
                elif tc.name in ("write_file", "apply_patch", "replace_regex", "replace_text"):
                    modified_files.add(tc.args.get("path", ""))

    # Filter out empty strings
    return list(filter(None, read_files)), list(filter(None, modified_files))

def _heuristic_tokens(m: AgentMessage) -> int:
    """Original len//4 fallback, kept verbatim so estimate_tokens can
    degrade to it if the token counter is unavailable."""
    if isinstance(m, UserMessage):
        return len(str(m.content)) // 4
    elif isinstance(m, AssistantMessage):
        t = len(m.content or "") // 4
        for tc in m.tool_calls:
            t += len(tc.name) + len(json.dumps(tc.args)) // 4
        return t
    elif isinstance(m, ToolResultMessage):
        return len(m.content or "") // 4
    elif isinstance(m, CompactionMessage):
        return len(m.summary or "") // 4
    return 50



def thinking_survives(m, options) -> bool:  # 1067: THE send predicate (mirrors ai_client 236-237)
    """True iff this message's thinking will be sent to the LLM under the
    current strip/drop/keep options. ONE rule - counters consume it, never
    reimplement it. No options / no thinking -> True (bill it, back-compat)."""
    if not getattr(m, "thinking", None):
        return True
    o = options or {}
    mid = getattr(m, "id", None)
    if mid in (o.get("dropped_thinking_ids") or ()):
        return False
    if mid in (o.get("kept_thinking_ids") or ()):
        return True
    return not o.get("strip_thinking_from_history", False)

def estimate_tokens(m: AgentMessage, options=None) -> int:  # 1067
    """Token estimate for one message. Prefers an exact/calibrated count
    from core.tokenizer; falls back to the len//4 heuristic if that module
    can't be used. NEVER raises — compaction must not break on counting.

    Note: this stays a pure per-message estimate so find_cut_point is
    unchanged. Persisted exact per-turn counts (chat_turns.token_count)
    are consumed by the 30b compaction layer, not here."""
    try:
        from agentkern.tokenizer import get_counter
        return get_counter("qwen3").count_message(m, include_thinking=thinking_survives(m, options))  # 1067
    except Exception:
        return _heuristic_tokens(m)

def _tool_call_ids(msg) -> set:
    """tool_call ids an assistant message issued (empty for other roles)."""
    out = set()
    if isinstance(msg, AssistantMessage):
        for tc in getattr(msg, "tool_calls", []) or []:
            tid = getattr(tc, "id", None)
            if tid:
                out.add(tid)
    return out


def _tail_is_self_contained(messages: list, cut: int) -> bool:
    """True iff every tool_result kept (index >= cut) has its issuing
    assistant also kept. An orphan = a kept tool_result whose tool_call_id
    is not issued by any kept assistant."""
    kept_call_ids = set()
    for m in messages[cut:]:
        kept_call_ids |= _tool_call_ids(m)
    for m in messages[cut:]:
        if isinstance(m, ToolResultMessage):
            tcid = getattr(m, "tool_call_id", "") or ""
            if tcid and tcid not in kept_call_ids:
                return False
    # patch1018: symmetric direction - every kept CALLER's issued ids must have
    # their results kept too (else the caller is live but its results folded ->
    # the 528 split). Covers multi-call turns: ALL ids must be present.
    kept_result_ids = set()
    for m in messages[cut:]:
        if isinstance(m, ToolResultMessage):
            rid = getattr(m, "tool_call_id", "") or ""
            if rid:
                kept_result_ids.add(rid)
    for m in messages[cut:]:
        for cid in _tool_call_ids(m):
            if cid not in kept_result_ids:
                return False
    return True


def find_cut_point(messages: list[AgentMessage], keep_recent_tokens: int, options=None,  # 1067
                   keep_head_turns: int = 0) -> int:
    """Index at which to cut; messages BEFORE it get summarized.

    patch40: the cut must leave a SELF-CONTAINED tail — no kept
    tool_result may reference a tool_call issued by a folded assistant.
    We pick the token-budget point, snap forward to a UserMessage as
    before, then move the boundary BACKWARD until the kept tail orphans
    no tool_result (never splitting an assistant->tool_result group).

    patch53: never cut into the first `keep_head_turns` turns — the chat's
    opening stays raw and visible. The backward orphan-walk is bounded by
    keep_head_turns (not 0), and a cut that would land at or below the head
    region is clamped so the head is preserved. keep_head_turns counts spine
    turns from index 0; a leading standing CompactionMessage (index 0 in the
    in-memory [summary][raw] shape) is NOT counted toward the head, so the
    head means the first raw turns, not a prior summary."""
    # Resolve the head floor: skip a leading CompactionMessage when counting,
    # so keep_head_turns refers to real opening turns.
    head_floor = 0
    if keep_head_turns and keep_head_turns > 0:
        counted = 0
        for idx, m in enumerate(messages):
            if isinstance(m, CompactionMessage):
                continue  # standing summary doesn't consume a head slot
            counted += 1
            head_floor = idx + 1
            if counted >= keep_head_turns:
                break

    accumulated = 0
    cut = 0
    for i in range(len(messages) - 1, -1, -1):
        accumulated += estimate_tokens(messages[i], options)  # 1067
        if accumulated > keep_recent_tokens:
            # Original behaviour: snap forward to the next UserMessage.
            cut = i
            for j in range(i, len(messages)):
                if isinstance(messages[j], UserMessage):
                    cut = j
                    break
            else:
                cut = i
            break
    else:
        return 0

    # patch40: pull the boundary back until the tail is self-contained.
    # patch53: bounded by head_floor so the head region is never folded.
    while cut > head_floor and not _tail_is_self_contained(messages, cut):
        cut -= 1

    # patch53: if the cut would fold into (or below) the head, clamp it to the
    # head floor — nothing before the head is ever summarized.
    if cut < head_floor:
        cut = head_floor

    return cut


_SYS_TOKEN_CACHE = {}


def system_skills_tokens(options=None, project_root=None):
    """Token cost of the system prompt + injected skills catalog — the exact
    string the model receives, measured via the real _build_system(). Cached
    per (mode, project_root); recomputed only when those change. One disk read.
    NEVER raises — returns 0 on any failure so the counter can't break."""
    try:
        mode = (options or {}).get("agent_mode", "agent")
        key = (mode, str(project_root) if project_root else "")
        if key in _SYS_TOKEN_CACHE:
            return _SYS_TOKEN_CACHE[key]
        from agentkern.ai_client import _build_system
        s = _build_system(options or {"agent_mode": mode}, project_root)
        toks = len(s) // 4
        _SYS_TOKEN_CACHE[key] = toks
        return toks
    except Exception:
        return 0


def invalidate_system_skills_cache():
    _SYS_TOKEN_CACHE.clear()


def compute_context_tokens(messages, options=None, project_root=None,
                           server_exact=None):
    """THE single context-size number. If server_exact (the last
    usage.prompt_tokens) is given, it wins — it is what the model actually
    tokenized (system + skills + history + chat template). Otherwise estimate:
    sum(estimate_tokens) over messages + system/skills cost. Never raises."""
    try:
        if server_exact is not None and int(server_exact) > 0:
            return int(server_exact)
    except Exception:
        pass
    try:
        msg_toks = sum(estimate_tokens(m, options) for m in (messages or []))  # 1067
    except Exception:
        msg_toks = 0
    return msg_toks + system_skills_tokens(options, project_root)


def serialize_conversation(messages: list[AgentMessage]) -> str:
    """Flattens rich message history into a dense string for the summarizer LLM."""
    lines = []
    for m in messages:
        if isinstance(m, UserMessage):
            lines.append(f"[User]: {m.content}")
        elif isinstance(m, AssistantMessage):
            if m.thinking:
                lines.append(f"[Assistant thinking]: {m.thinking[:100]}... (truncated)")
            if m.content:
                lines.append(f"[Assistant]: {m.content}")
            if m.tool_calls:
                calls = "; ".join(
                    f"{tc.name}({', '.join(f'{k}={repr(v)}' for k, v in tc.args.items())})"
                    for tc in m.tool_calls
                )
                lines.append(f"[Assistant tool calls]: {calls}")
        elif isinstance(m, ToolResultMessage):
            truncated = m.content[:2000]
            lines.append(f"[Tool result]: {truncated}")
        elif isinstance(m, CompactionMessage):
            lines.append(f"[Earlier summary]: {m.summary}")
    return "\n".join(lines)

def split_summary_title(body):
    """952: ONE parser for the TITLE: first-line convention (fold summaries
    AND distillates; both hosts inherit). Returns (title_or_empty, rest)."""
    b = (body or "").lstrip()
    if b.upper().startswith("TITLE:"):
        line, _, rest = b.partition(chr(10))
        return line[6:].strip(), rest.lstrip()
    return "", body or ""


def summarize_with_llm(model_config, text: str, on_delta=None, on_pp=None) -> str:
    """Background LLM call to summarize the cut messages. When `on_delta` is
    given, streams and fires on_delta(chunk) per token; otherwise synchronous."""
    import requests, json as _json
    url = f"http://{model_config['host']}:{model_config['port']}/v1/chat/completions"
    prompt = (
        "Summarize the following conversation history. "
        "Focus strictly on: 1) The user's original goal 2) Decisions made "
        "3) Current progress 4) Important context discovered.\n"
        "FIRST LINE of your reply MUST be: TITLE: <a 4-8 word title for "
        "this segment>. Then the summary.\n\n"
        f"CONVERSATION:\n{text}"
    )
    if on_delta is None:
        payload = {
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            r = requests.post(url, json=payload, timeout=120)
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            return f"Error during summarization: {e}"

    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0, "stream": True,
        "chat_template_kwargs": {"enable_thinking": False},
        "return_progress": True,  # 941: gauge during compaction prefill
    }
    acc = []
    try:
        with requests.post(url, json=payload, stream=True, timeout=120) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                decoded = line.decode("utf-8")
                if not decoded.startswith("data: "):
                    continue
                data_str = decoded[6:]
                if data_str == "[DONE]":
                    break
                try:
                    chunk = _json.loads(data_str)
                    _pp941 = chunk.get("prompt_progress")
                    if _pp941 and on_pp:
                        try: on_pp(_pp941)
                        except Exception: pass
                    delta = chunk["choices"][0].get("delta", {})
                    piece = delta.get("content")
                    if piece:
                        acc.append(piece)
                        try:
                            on_delta(piece)
                        except Exception:
                            pass
                except Exception:
                    pass
        return "".join(acc)
    except Exception as e:
        return "".join(acc) or f"Error during summarization: {e}"




# --- patch601: keep-from resolver (rldeck 086/087 port) ---
def resolve_effective_cut(messages, candidate_cut, proposed):
    """Agent keep-from: the agent may only PROTECT more recent turns -
    pull the cut EARLIER, never fold closer. Snap back to a UserMessage."""
    from agentkern.agent_types import UserMessage
    if not isinstance(proposed, int):
        return candidate_cut
    if not (0 < proposed < candidate_cut):
        return candidate_cut
    snapped = proposed
    for k in range(proposed, 0, -1):
        if isinstance(messages[k], UserMessage):
            snapped = k
            break
    return max(1, snapped)


def choose_keep_from_llm(model_config, messages, candidate_cut):
    """Temp-0 micro-call: list the ~20 turns before the cut; parse
    'KEEP-FROM: <index>' or NONE. Returns int index or None; never raises."""
    import re as _re, requests
    from agentkern.agent_types import CompactionMessage
    lo = max(0, candidate_cut - 20)
    lines = []
    for _idx in range(lo, candidate_cut):
        _m = messages[_idx]
        if isinstance(_m, CompactionMessage):
            continue
        _role = getattr(_m, "role", type(_m).__name__)
        _body = (getattr(_m, "content", "") or "")[:300].replace("\n", " ")
        lines.append(f"[{_idx}] {_role}: {_body}")
    if not lines:
        return None
    kf_prompt = (
        "These conversation turns are about to be folded into a summary "
        "to reclaim context. If any is still load-bearing for the current "
        "task and must stay verbatim, reply with one line 'KEEP-FROM: "
        "<index>' giving the EARLIEST such turn's [index] - everything from "
        "there on stays live. If nothing must be kept, reply 'KEEP-FROM: "
        "NONE'. Reply with ONLY that one line.\n\n" + "\n".join(lines))
    url = f"http://{model_config['host']}:{model_config['port']}/v1/chat/completions"
    payload = {"messages": [{"role": "user", "content": kf_prompt}],
               "temperature": 0.0, "stream": False, "max_tokens": 32}
    try:
        r = requests.post(url, json=payload, timeout=30)
        r.raise_for_status()
        txt = r.json()["choices"][0]["message"]["content"] or ""
    except Exception:
        return None
    _mt = _re.search(r"KEEP-FROM:\s*(\d+)", txt)
    if not _mt:
        return None
    import logging
    logging.info("[COMPACT] keep-from: agent protects from index %s", _mt.group(1))
    return int(_mt.group(1))
# --- end patch601 ---


# --- patch834: window source-of-truth + dynamic defaults ---
def resolve_server_window(model_config, timeout=3):
    """Query the running server's /props for real n_ctx. Returns int or None.
    Live truth beats YAML/log (which can be stale)."""
    try:
        import requests as _rq834
        _h = model_config.get("host"); _p = model_config.get("port")
        if not _h or not _p:
            return None
        _u = "http://%s:%s/props" % (_h, _p)
        _r = _rq834.get(_u, timeout=timeout)
        _r.raise_for_status()
        _j = _r.json()
        _n = (_j.get("default_generation_settings", {}) or {}).get("n_ctx")
        return int(_n) if _n else None
    except Exception:
        return None


def resolve_window(options, model_config=None, emit=None):
    """Server /props first (live truth), YAML second, safe default last.
    Logs via emit when server and YAML disagree."""
    opts = options or {}
    # 869: test/host override - simulate a window without probing the server.
    _forced = opts.get("force_window") or 0
    if _forced:
        return int(_forced)
    _yaml = opts.get("context_hard_limit") or opts.get("context_window") or 0
    _yaml = int(_yaml) if _yaml else 0
    _srv = resolve_server_window(model_config) if model_config else None
    if _srv:
        if _yaml and emit:
            try:
                from agentkern.agent_types import AgentEvent
                if _yaml != _srv:
                    emit(AgentEvent(type="agent_error", data={"error":
                        "Context window mismatch: server n_ctx=%d, config=%d. Using server."
                        % (_srv, _yaml)}))
                else:
                    emit(AgentEvent(type="hygiene_report", data={"action":
                        "window_ok", "count": _srv,
                        "detail": "server n_ctx == config (%d)" % _srv}))
            except Exception:
                pass
        return _srv
    return _yaml or 8192


def window_derived_defaults(hard):
    """All context-scaled limits as FRACTIONS of the real window - correct on
    8k and 1M alike. No absolute floor exceeds a small window."""
    hard = int(hard) if hard and int(hard) > 0 else 8192
    return {
        "whale_frac": max(int(hard * 0.20), 8000),  # 841: cap floor 8k
        "reserve": max(512, int(hard * 0.15)),
        "keep_recent_tokens": max(1000, int(hard * 0.25)),
        "max_read_tokens": max(1000, int(hard * 0.5)),   # 843b: ~half window in tokens
        "whale_frac": max(int(hard * 0.08), 1000),  # key matches the 841 consumer  # 1056: was RESULT_CAP_TOKENS=8000 absolute (8k window -> 1000 floor; 96k -> 7680; 1M -> 80k)
        "max_batch_result_tokens": max(2000, int(hard * 0.30)),
    }


def log_window_check(model_config, append_fn):
    """patch837b: compare server /props n_ctx vs config; call append_fn(msg).
    Shared by main_window reconnect + status reachable-transition."""
    try:
        _srv = resolve_server_window(model_config)
        if not _srv:
            return
        _cfg = model_config.get("context_hard_limit") or 0
        try: _cfg = int(_cfg)
        except Exception: _cfg = 0
        if _cfg and _cfg != _srv:
            append_fn("[LLM] Context window MISMATCH: server n_ctx=%d, config=%d. Using server." % (_srv, _cfg))
        elif _cfg:
            append_fn("[LLM] Context window OK: server n_ctx == config (%d)." % _srv)
        else:
            append_fn("[LLM] Context window: server n_ctx=%d (no config value)." % _srv)
    except Exception:
        pass
