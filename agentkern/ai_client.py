
import requests
import json
import yaml
import queue
from pathlib import Path
from typing import List, Dict, Optional
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

from agentkern.agent_types import (
    AgentMessage, UserMessage, AssistantMessage, ToolResultMessage,
    CompactionMessage, ToolCall, AgentEvent
)
from agentkern.tool_registry import registry

def get_available_models():
    models_dir = Path.home() / ".config" / "craftwerk" / "models"
    if not models_dir.exists(): return []
    models = []
    for f in models_dir.glob("*.yaml"):
        try:
            with open(f) as yml: data = yaml.safe_load(yml)
            if data and 'model_name' in data:
                models.append({
                    "name": data['model_name'],
                    "host": data.get("server_parameters", {}).get("host", {}).get("default", "127.0.0.1"),
                    "port": data.get("server_parameters", {}).get("port", {}).get("default", "8080")
                })
        except Exception as e:
            from agentkern import debug
            debug.log('models', 'get_available_models failed: ' + repr(e))
    return models

def _load_context_list(project_root: Path = None):
    """List context presets from <project>/.craftwerk/context/.
    Legacy craftwerk/user/context/ is no longer consulted."""
    if project_root is None:
        return []
    from agentkern.config import dc_dir as _dc665
    presets_dir = _dc665(project_root) / "context"
    if not presets_dir.exists():
        return []
    result = []
    for f in sorted(presets_dir.rglob("*.json")):
        try:
            d = json.loads(f.read_text())
            result.append({"name": d.get("name", f.stem),
                           "path": str(f.relative_to(presets_dir)),
                           "files": len(d.get("files", [])),
                           "patterns": len(d.get("patterns", []))})
        except Exception as e:
            from agentkern import debug
            debug.log('models', 'preset skipped ' + str(f) + ': ' + repr(e))
    return result

def _findings_index_block(limit: int = 30) -> str:
    """B5 digest snapshot: compact index of active findings, built ONCE per
    session. Frozen into options so the system HEAD stays byte-stable (587).
    Agent pulls full bodies via search_findings mid-session. Empty on error."""
    try:
        from agentkern.store_db import connect as _c
        c = _c()
        try:
            rows = c.execute(
                "SELECT title, relates_to_paths FROM findings "
                "WHERE status='active' ORDER BY rowid DESC LIMIT ?",
                (int(limit),)).fetchall()
        finally:
            c.close()
        if not rows:
            return ""
        import json as _j
        lines = []
        for title, rel in rows:
            try:
                _p = _j.loads(rel or "[]")
                _tag = f" ({_p[0]})" if _p else ""
            except Exception:
                _tag = ""
            lines.append(f"- {title}{_tag}")
        return ("\n\n## Findings\nDurable findings you have saved. Call "
                "search_findings(query) to pull the full body of any.\n"
                + "\n".join(lines))
    except Exception:
        return ""

def _build_system(options=None, project_root: Path = None, itemize=False):
    from pathlib import Path

    # 1. Load Core System Prompt
    app_prompts_dir = Path(__file__).parent / "prompts"
    core_file = app_prompts_dir / "core.md"
    base = core_file.read_text(encoding="utf-8") if core_file.exists() else "You are the Dev-Center Agent."

    # patch156: inject per-project agent name. Read every turn (this fn already
    # re-reads core.md per turn) so a rename propagates next turn. Placeholder if
    # core.md has {agent_name}, else append — no coupling to core.md's contents.
    if project_root is not None:
        from agentkern.config import resolve_agent_name
        _agent_name = resolve_agent_name(__import__("agentkern.config", fromlist=["dc_dir"]).dc_dir(project_root))
        if "{agent_name}" in base:
            base = base.replace("{agent_name}", _agent_name)
        elif _agent_name and _agent_name != "Agent":
            base += "\n\nYour name is " + _agent_name + "."

    # 2. Append Project-Specific Instructions
    if project_root is not None:
        from agentkern.config import resolve_instructions_path
        proj_inst = resolve_instructions_path(__import__("agentkern.config", fromlist=["dc_dir"]).dc_dir(project_root))
        if proj_inst.exists():
            base += "\n\n## Project Specific Instructions\n" + proj_inst.read_text(encoding="utf-8")

    # 3. Load Mode Rule (Cascade: Project Override -> App Default)
    mode = (options or {}).get("agent_mode", "agent")
    mode_rule = ""

    if project_root is not None:
        proj_mode = __import__("agentkern.config", fromlist=["dc_dir"]).dc_dir(project_root) / "prompts" / f"{mode}.md"
        if proj_mode.exists():
            mode_rule = "\n\n" + proj_mode.read_text(encoding="utf-8")

    if not mode_rule:
        app_mode = app_prompts_dir / f"{mode}.md"
        if app_mode.exists():
            mode_rule = "\n\n" + app_mode.read_text(encoding="utf-8")
        else:
            mode_rule = f"\n\n## AGENT MODE: {mode.upper()}\n(Warning: {mode}.md not found in {app_prompts_dir})"

    # 4. Load Contexts
    presets = _load_context_list(project_root)
    preset_lines = "\n".join(
        f"  - {p['name']} ({p['path']}, {p['files']} files, {p['patterns']} patterns)"
        for p in presets) or "  (none)"

    # 5. Sandbox & Thinking Configs
    docker_on = (options or {}).get("sandbox_use_docker", False)
    sandbox_status = "\n\n## Execution Sandbox Status\nDocker isolation is " + ("ON (/workspace is mapped to project root)." if docker_on else "OFF (running directly on host OS. Use normal relative paths, do NOT use /workspace).")

    thinking_rule = (
        "\n\n> Thinking mode OFF: Do NOT output <think> tags or reasoning traces. Direct answers only."
        if options and not options.get("enable_thinking", True) else ""
    )

    # ── Skills catalog (description-only; bodies loaded on demand) ────
    try:
        from agentkern.skills import discover_skills, format_skills_for_prompt  # [skills-loader-v1]
        skills = discover_skills(project_root)
        skills_section = format_skills_for_prompt(skills)
        # patch213: authoritative active-skill state. The model must trust THIS,
        # not its own prior narration (which can survive a fold while the
        # skill_start raw turn is compacted away).
        _active = (options or {}).get("active_skill_name")
        if _active:
            skills_section += ("\n\n## ACTIVE SKILL\nYou are CURRENTLY operating "
                "under skill '" + str(_active) + "'. Its governance is in effect. "
                "Call end_skill('" + str(_active) + "') when its stop-condition is met.")
        else:
            skills_section += ("\n\n## ACTIVE SKILL\nNONE. No skill is currently "
                "active. If asked to start or use a skill you MUST call use_skill — "
                "do NOT assume any skill is active from prior conversation; only a "
                "use_skill call activates one.")
        # 888 A4.1: curation eagerness - SOFT direction on the consult tools.
        _CUR = {
          "conservative": "CONSERVATIVE - act only when a fold/evict would "
            "CLEARLY lose context you still need. Prefer to let the reflexes run.",
          "balanced": "BALANCED - defer_compaction when mid-investigation; "
            "keep_result a whale you are actively comparing; evict consumed files.",
          "eager": "EAGER - curate proactively: save_finding then evict consumed "
            "whales, keep the desk clear ahead of a big read, pin what you will reuse.",
          "auto": "AUTO - read the ## CONTEXT pressure and self-select how eagerly "
            "to curate: relaxed with headroom, aggressive near the soft trigger.",
        }
        _lvl = str((options or {}).get("curation_eagerness", "balanced")).lower()
        skills_section += ("\n\n## CURATION (soft - you decide; the pre-send "
            "guard is the backstop)\nYou see your budget in ## CONTEXT. You MAY "
            "defer_compaction(reason) to protect a fold, keep_result(tcid, reason) "
            "to pin a result the auto-evict would take, or evict_context when done "
            "with a file. Each takes a one-line reason (surfaced to the human) - "
            "state it as you call; no separate reasoning step. Eagerness: "
            + _CUR.get(_lvl, _CUR["balanced"]))
    except Exception as _e:
        import logging as _logging
        _logging.warning("Skill loader failed: %s", _e)
        skills_section = ""

    skills_block = ("\n\n" + skills_section) if skills_section else ""

    # patch252: itemized segments. Texts join byte-identical to the legacy
    # string (the join below IS the old return). base bundles core.md +
    # agent-name + project-instructions; split for the two file-backed parts.
    _core_path = str(core_file) if core_file.exists() else None
    _proj_inst_path = None
    _mode_path = None
    try:
        if project_root is not None:
            from agentkern.config import resolve_instructions_path
            _pi = resolve_instructions_path(__import__("agentkern.config", fromlist=["dc_dir"]).dc_dir(project_root))
            if _pi.exists():
                _proj_inst_path = str(_pi)
            _pm = __import__("agentkern.config", fromlist=["dc_dir"]).dc_dir(project_root) / "prompts" / f"{mode}.md"
            if _pm.exists():
                _mode_path = str(_pm)
        if _mode_path is None:
            _am = app_prompts_dir / f"{mode}.md"
            if _am.exists():
                _mode_path = str(_am)
    except Exception:
        pass
    segs = [
        ("Core + project", base, _core_path if _proj_inst_path is None else _proj_inst_path),
        ("Live preset list", "\n\n## Live preset list\n" + preset_lines, None),
        ("Sandbox status", sandbox_status, None),
        ("Mode rule", mode_rule, _mode_path),
        ("Skills catalog", skills_block, None),
        ("Knowledge findings", (options or {}).get("_findings_index_frozen", ""), None),
    ]
    if itemize:
        return segs
    return "".join(t for _, t, _ in segs)

def convert_to_llm(messages: list[AgentMessage], options=None, thinking_state_out=None) -> list[dict]:
    """Strips internal app state (and tool 'details') into raw LLM-compatible dictionaries.
    thinking_state_out (1064): optional dict, filled {msg.id: bool} for thinking-carrying
    assistant turns - True = reasoning_content attached (assembler truth for the UI)."""
    result = []
    for m in messages:
        if isinstance(m, UserMessage):
            result.append({"role": "user", "content": m.content})
        elif isinstance(m, AssistantMessage):
            msg_dict = {"role": "assistant", "content": m.content or ""}
            # 1043: strip-thinking-from-history - prior CoT never re-sent
            # 1059: per-block drop - id in dropped_thinking_ids skips this turn's CoT
            _dropped1059 = (options or {}).get('dropped_thinking_ids') or ()
            _kept1065 = (options or {}).get('kept_thinking_ids') or ()
            _send1064 = bool(getattr(m, 'thinking', None) and m.id not in _dropped1059
                             and (m.id in _kept1065 or not (options or {}).get('strip_thinking_from_history', False)))
            if getattr(m, 'thinking', None) and thinking_state_out is not None:
                thinking_state_out[m.id] = _send1064
            if _send1064:
                msg_dict['reasoning_content'] = m.thinking

            if m.tool_calls:
                msg_dict["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.args) if tc.args else (tc._raw_args or "{}")
                        }
                    }
                    for tc in m.tool_calls
                ]
            result.append(msg_dict)
        elif isinstance(m, ToolResultMessage):
            # Crucially: We ONLY pass `m.content` to the LLM, not `m.details`
            result.append({
                "role": "tool",
                "tool_call_id": m.tool_call_id,
                "content": m.content
            })
        elif isinstance(m, CompactionMessage):
            result.append({
                "role": "user",
                "content": f"[System: Summary of earlier conversation]\n\n{m.summary}"
            })

    if result and result[0].get("role") != "user":
        result.insert(0, {
            "role": "user",
            "content": "[Continuation of prior session — see summary above.]"
        })
    return result

def stream_llama(model_config, system_prompt, llm_messages, tools, options):
    """Yields normalized StreamDelta tuples from the OpenAI-compatible endpoint."""
    url = f"http://{model_config['host']}:{model_config['port']}/v1/chat/completions"

    payload = {
        "messages": [{"role": "system", "content": system_prompt}] + llm_messages,
        # 384: Qwen3 thinking mode REQUIRES non-greedy sampling (temp 0.3 caused
        # endless reasoning loops). Defaults per Qwen model card; options override.
        "temperature": (options or {}).get("temperature", 0.6),
        "top_p": (options or {}).get("top_p", 0.95),
        "top_k": (options or {}).get("top_k", 20),
        "min_p": (options or {}).get("min_p", 0.0),
        "presence_penalty": (options or {}).get("presence_penalty", 1.0),
        "stream": True,
        "max_tokens": (options or {}).get("max_tokens", 16384),
        # Required by OpenAI-compatible servers (incl. llama.cpp) to emit a
        # final 'usage' chunk during streaming. Without this the token counter
        # in the chat panel stays at 0.
        "stream_options": {"include_usage": True},
        # 782: llama.cpp streams prompt-processing progress only on opt-in;
        # yields prompt_progress{total,cache,processed,time_ms} pre-generation.
        "return_progress": True,
    }
    if tools:
        payload["tools"] = tools

    think_on = options.get("enable_thinking", True) if options else True
    payload["chat_template_kwargs"] = {"enable_thinking": think_on}
    # 794: thinking directive rides the TAIL (last message), never the
    # head - a per-turn head change invalidates the whole KV prefix.
    if not think_on and payload["messages"]:
        _tail = payload["messages"][-1]
        _rule = ("\n\n> Thinking mode OFF: Do NOT output <think> tags or "
                 "reasoning traces. Direct answers only.")
        if isinstance(_tail.get("content"), str):
            _tail["content"] = _tail["content"] + _rule
    if think_on:
        pass  # 384: thinking_budget_tokens removed - llama-server has no per-request budget

    timeout = (options or {}).get("stream_timeout", 300)
    with requests.post(url, json=payload, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line: continue
            decoded = line.decode("utf-8")
            if not decoded.startswith("data: "): continue
            data_str = decoded[6:]
            if data_str == "[DONE]": break
            try:
                chunk = json.loads(data_str)
                delta = chunk["choices"][0].get("delta", {})
                usage = chunk.get("usage")
                pp = chunk.get("prompt_progress")
                if pp:
                    yield ("pp_progress", pp)

                if usage:
                    yield ("usage", {
                        "output_tokens": usage.get("completion_tokens", 0),
                        "total_tokens": usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
                    })

                if "reasoning_content" in delta and delta["reasoning_content"]:
                    yield ("thinking", delta["reasoning_content"])

                if "content" in delta and delta["content"]:
                    yield ("text", delta["content"])

                if "tool_calls" in delta:
                    # Iterate over ALL tool_calls in the chunk, honoring the index to map streams
                    for tc_delta in delta["tool_calls"]:
                        idx = tc_delta.get("index", 0)
                        if "function" in tc_delta and "name" in tc_delta["function"]:
                            yield ("tool_start", {"id": tc_delta.get("id", ""), "name": tc_delta["function"]["name"], "index": idx})
                        if "function" in tc_delta and "arguments" in tc_delta["function"]:
                            yield ("tool_arg", {"chunk": tc_delta["function"]["arguments"], "index": idx})
            except Exception: pass
    yield ("end", None)


SUMMARY_OUTPUT_RESERVE = 4096
SERVER_MARGIN = 2048


def compute_suspend_floor(hard, keep_recent_tokens):
    floor = hard - SERVER_MARGIN - SUMMARY_OUTPUT_RESERVE + keep_recent_tokens
    return min(floor, hard - SERVER_MARGIN)


def pp_verdict(total, cache):
    """1029/E0: classify prompt-processing from prompt_progress fields.
    ratio = reprocessed fraction. <0.3 -> cached. Response carries no
    slot-selection signal (LRU/LCP lives only in llama-server.log)."""
    try:
        t, c = int(total or 0), int(cache or 0)
    except (TypeError, ValueError):
        return None
    if t <= 0:
        return None
    ratio = (t - c) / t
    verdict = "cached" if ratio < 0.3 else "reprocess"
    return {"prompt_n": t - c, "total": t, "cache": c,
            "ratio": round(ratio, 3), "verdict": verdict}


def compact_messages(messages, model_config, options, session_id, emit=None,
                     on_messages_replaced=None, keep_recent_tokens=None):
    from agentkern.compaction import (
        find_cut_point, serialize_conversation, summarize_with_llm,
        extract_file_ops, estimate_tokens
    )

    def _emit(ev):
        if emit:
            try:
                emit(ev)
            except Exception:
                pass

    if keep_recent_tokens is None:
        # 615: option-threaded (harness/testability); default unchanged
        from agentkern.compaction import (resolve_window as _rw910,
            window_derived_defaults as _wdd910)
        _def910 = _wdd910(_rw910(options or {}, model_config))["keep_recent_tokens"]
        keep_recent_tokens = int((options or {}).get("keep_recent_tokens", _def910) or _def910)
    keep_head = int((options or {}).get("keep_head_turns", 2) or 0)
    cut_idx = find_cut_point(messages, keep_recent_tokens, options=options, keep_head=keep_head)  # 1067
    if cut_idx <= 0:
        import logging
        logging.info("[COMPACT] nothing to fold (context below keep-tail of "
                     "%d tok).", keep_recent_tokens)
        _emit(AgentEvent(type="compaction_noop", data={
            "keep_recent_tokens": keep_recent_tokens}))
        return messages
    # patch601: keep-from is its OWN step, BEFORE summarizing (rldeck scar).
    # Advisory: skipped when forced (an over-protective resolver must not
    # make a hard-budget fold a no-op).
    if (options or {}).get("agent_keep_from", True) and not (options or {}).get("force_compact_now"):
        from agentkern.compaction import resolve_effective_cut, choose_keep_from_llm
        _candidate613 = cut_idx
        _proposed = choose_keep_from_llm(model_config, messages, cut_idx)
        cut_idx = resolve_effective_cut(messages, cut_idx, _proposed)
        _emit(AgentEvent(type="compaction_cut", data={
            "candidate": _candidate613, "proposed": _proposed, "resolved": cut_idx}))
    cut_region = messages[:cut_idx]
    to_keep = messages[cut_idx:]
    # patch99: SEGMENTED model. Prior summaries are NOT re-summarized and NOT
    # superseded by a level-1 fold; they stand (in_context=1), non-overlapping.
    # We deliberately drop the prior bodies from the summarizer input below.
    # 912 A3-pin: pinned turns stay RAW in place (never folded). In-place skip
    # leaves a KNOWN-BENIGN coverage gap (s5.6); the pinned msg rides to_keep.
    try:
        from agentkern.store_files import pinned_ids as _pin912
        _pinned912 = _pin912(session_id)
    except Exception:
        _pinned912 = set()
    to_summarize = [m for m in cut_region
                    if not isinstance(m, CompactionMessage)
                    and getattr(m, "id", None) not in _pinned912]
    _pinned_raw912 = [m for m in cut_region if getattr(m, "id", None) in _pinned912]
    if not to_summarize:
        return messages
    _kept_raw = [m for m in to_keep if not isinstance(m, CompactionMessage)]
    if not _kept_raw:
        import logging
        logging.warning("[COMPACT] skipped: would leave summaries-only context.")
        return messages
    first_kept_id = to_keep[0].id if to_keep else ""

    try:  # patch824: pre-flight TCP connect; no bar if server down
        import socket as _sk824
        _s824 = _sk824.create_connection(
            (model_config['host'], int(model_config['port'])), timeout=3)
        _s824.close()
    except Exception as _pe824:
        import logging as _lg824
        _lg824.warning("[COMPACT] fold skipped: server unreachable (%s)", _pe824)
        _emit(AgentEvent(type="compaction_noop", data={
            "error": f"server unreachable: {_pe824}",
            "keep_recent_tokens": keep_recent_tokens}))
        return messages
    try:  # 948: pre-fold token weight for the bar header
        _tf948 = sum(estimate_tokens(m) for m in to_summarize)
    except Exception:
        _tf948 = 0
    _emit(AgentEvent(type="compaction_start", data={
        "cut_index": cut_idx, "folded_count": len(to_summarize),
        "tokens_folded": _tf948}))

    # patch99: summarize ONLY this fold's new raw turns. Prior summaries are
    # standing segments and are never re-fed to the summarizer (no telephone
    # game; each region is summarized exactly once, ever).
    text = serialize_conversation(to_summarize)
    _acc = {"n": 0}

    def _on_delta(piece):
        _acc["n"] += len(piece)
        _emit(AgentEvent(type="compaction_progress",
                         data={"chars": _acc["n"], "delta": piece}))

    def _on_pp941(pp):
        _emit(AgentEvent(type="pp_progress", data=pp))
        _emit(AgentEvent(type="compaction_pp", data=pp))  # 943: in-container gauge
    summary = summarize_with_llm(model_config, text, on_delta=_on_delta, on_pp=_on_pp941)
    if summary.startswith("Error during summarization:"):  # patch822: no fold on failed summary
        import logging as _lg822
        _lg822.warning("[COMPACT] fold aborted: %s", summary)
        _emit(AgentEvent(type="compaction_noop", data={
            "error": summary, "keep_recent_tokens": keep_recent_tokens}))
        return messages

    # patch99: per-segment file ops — this fold's turns only, no carry-forward
    # from a prior segment (carry re-introduced accretion in a different column).
    new_read, new_modified = extract_file_ops(to_summarize)

    c_msg = CompactionMessage(
        summary=summary, first_kept_entry_id=first_kept_id,
        read_files=new_read, modified_files=new_modified)

    cf = ct = None
    try:
        from agentkern import session_store as _store
        try:
            _store.save_turns(to_summarize, session_id)
        except Exception:
            pass
        folded_ids = [getattr(m, "id", None) for m in to_summarize
                      if getattr(m, "id", None)
                      and not isinstance(m, CompactionMessage)]
        folded_seqs = []
        try:
            conn = _store.connect()
            try:
                for _fid in folded_ids:
                    _r = conn.execute("SELECT seq FROM events WHERE id=?",
                                      (_fid,)).fetchone()
                    if _r and _r[0] is not None:
                        folded_seqs.append(_r[0])
            finally:
                conn.close()
        except Exception:
            folded_seqs = []
        if folded_seqs:
            folded_seqs.sort()
            cf, ct = folded_seqs[0], folded_seqs[-1]
        # patch99: range is THIS fold's turns only. No union with prior
        # summaries; they stand as their own non-overlapping segments.
        c_msg.covers_from_seq = cf
        c_msg.covers_to_seq = ct
        # patch99: level-1 segment, NOT superseding anything. The supersedes=
        # path (93) is retained in session_store for level-2 selective roll-up;
        # a level-1 fold no longer triggers it.
        _store.save_compaction_summary(c_msg, cf, ct, session_id, level=1,
                                       supersedes=None)
        _store.mark_out_of_context(folded_ids, session_id)
    except Exception as _e:
        import logging
        logging.warning("[COMPACT] non-destructive persist failed: %s", _e)

    # 913 A3-pin: pinned raw turns (excluded from the fold by 912) ride
    # RAW between the summary and the kept tail — order preserved, never lost.
    new_messages = [c_msg] + _pinned_raw912 + to_keep

    _new_total = None
    try:
        _new_total = sum(estimate_tokens(m) for m in new_messages)
        _emit(AgentEvent(type="message_update",
                         data={"type": "usage", "tokens": _new_total}))
    except Exception:
        pass

    if on_messages_replaced:
        try:
            on_messages_replaced(new_messages)
        except Exception:
            pass

    _summary_tokens = None
    try:
        _summary_tokens = estimate_tokens(c_msg)
    except Exception:
        _summary_tokens = None
    _diag = {}
    try:
        from agentkern import session_store as _store
        _t, _ic, _fl = _store.context_diagnostics(session_id)
        _diag = {"active_total": _t, "in_context": _ic, "folded": _fl}
    except Exception:
        pass

    # patch86: post-fold coverage/tail diagnostic. Read-only; surfaces
    # summary accretion, overlapping coverage, gaps, and the remaining raw
    # tail every fold so the (known) stacked-summary state is visible.
    try:
        import logging as _lg86
        from agentkern import session_store as _store86
        _cd = _store86.coverage_diagnostics(session_id)
        if "error" in _cd:
            _lg86.warning("[COMPACT] post-fold diag failed: %s", _cd["error"])
        else:
            _map = " ".join(
                "%s-%s(L%s)" % (f, t, l) for (f, t, l, _s) in _cd["summaries"])
            _lg86.info(
                "[COMPACT] post-fold: this_fold=%s-%s | summaries=%d [%s] | "
                "tail(raw in_context)=%d folded=%d",
                cf, ct, _cd["n_summaries"], _map, _cd["tail"], _cd["folded"])
            if _cd["overlaps"]:
                _lg86.warning(
                    "[COMPACT] post-fold OVERLAP: %d overlapping summary "
                    "range(s) %s -- two bars claim the same turns; expand "
                    "will be ambiguous.", len(_cd["overlaps"]), _cd["overlaps"])
            if _cd["gaps"]:
                _lg86.warning(
                    "[COMPACT] post-fold GAP: holes between summary ranges "
                    "%s -- turns neither folded nor summarized.", _cd["gaps"])
            if _cd["n_summaries"] >= 4:
                _lg86.warning(
                    "[COMPACT] post-fold ACCRETION: %d level-1 summaries "
                    "stacked in context (none superseded into level-2). "
                    "Context grows each fold.", _cd["n_summaries"])
            if _cd["tail"] <= 1:
                _lg86.warning(
                    "[COMPACT] post-fold THIN TAIL: only %d raw turn(s) left "
                    "in context -- recency may be lost.", _cd["tail"])
    except Exception as _e86:
        try:
            import logging as _lg86b
            _lg86b.warning("[COMPACT] post-fold diag exception: %s", _e86)
        except Exception:
            pass
    # --- patch944: AUTO-L2 suggest (never enacts; curation ladder rung 1) ---
    try:
        _thr944 = int((options or {}).get("auto_l2_suggest_threshold", 8))
        if _thr944 > 0:
            from agentkern.store_compaction import summary_manifest as _sm944
            _l1s = _sm944(session_id)
            if len(_l1s) >= _thr944:
                _cand = [s["index"] for s in _l1s[:max(2, len(_l1s) - 2)]]
                _emit(AgentEvent(type="l2_suggestion", data={
                    "l1_count": len(_l1s),
                    "threshold": _thr944,
                    "candidate_indices": _cand,
                    "tokens": sum(s["tokens"] for s in _l1s)}))
    except Exception as _e944:
        import logging as _lg944
        _lg944.warning("[AUTO-L2] suggestion check failed: %s", _e944)
    _emit(AgentEvent(type="compaction_end", data={
        "summary": summary, "folded_count": len(to_summarize),  # patch821: rows folded, not the cut index
        "covers_from_seq": cf, "covers_to_seq": ct,
        "summary_tokens": _summary_tokens,
        "tokens_folded": _tf948, **_diag}))

    return new_messages


class AgentLoop:
    """The central Agent orchestrator (Pi Equivalent)."""
    def __init__(self, model_config, options, context):
        self.model_config = model_config
        self.options = options
        self.context = context
        try:
            # 940: freeze PER SESSION at module level - the options dict is
            # rebuilt per turn, so a dict-keyed freeze re-froze fresh index bytes
            # into the HEAD every turn (903b scar; byte-diff proof 2026-07-07).
            _sid940 = (context or {}).get("chat_session_id") or "qt_session"
            _g940 = globals().setdefault("_FINDINGS_FROZEN_BY_SESSION", {})
            if _sid940 not in _g940:
                _g940[_sid940] = _findings_index_block()
            self.options['_findings_index_frozen'] = _g940[_sid940]
        except Exception:
            pass
        try:
            self._stamp_session_config1015()
        except Exception:
            pass
        self.messages: list[AgentMessage] = []

        from agentkern.hooks import HookRegistry, HookEvent
        self.hooks = self.context.get("hooks") or HookRegistry()
        self.hooks.fire(HookEvent.SESSION_START, loop=self, context=context)

        self._subscribers: list[Callable] = []
        self._stop_requested = False
        self.total_tokens = 0
        self.is_running = False
        self._error_emitted = False

        # Extensions & Hooks
        self._steering_queue: queue.Queue = queue.Queue()
        self.before_tool_call: Callable[[str, dict], bool] | None = None
        self.on_messages_replaced: Callable[[list[AgentMessage]], None] | None = None

    def _stamp_session_config1015(self):
        """P0/1015: one-time provenance stamp from FROZEN init values (903b-safe)."""
        import json as _j, hashlib as _h
        try:
            from agentkern import __version__ as _akver
        except Exception:
            _akver = "unknown"
        mc = self.model_config if isinstance(self.model_config, dict) else {}
        opt = self.options if isinstance(self.options, dict) else {}
        model_card = {k: mc.get(k) for k in ("model", "name", "id", "n_ctx", "chat_template")
                      if k in mc}
        preset = opt.get("agent_mode") or opt.get("preset")
        flags = {k: opt.get(k) for k in ("curation_eagerness", "allow_agent_delete",
                 "context_hard_limit", "active_skill_name") if k in opt}
        prompt_set = opt.get("_findings_index_frozen", "")
        payload = {
            "model_card_hash": _h.sha1(_j.dumps(model_card, sort_keys=True).encode()).hexdigest()[:16],
            "preset": preset,
            "component_flags": flags,
            "prompt_set_hash": _h.sha1((prompt_set or "").encode()).hexdigest()[:16],
            "agentkern_version": _akver,
        }
        cfg_hash = _h.sha1(_j.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
        payload["config_hash"] = cfg_hash
        sid = (self.context or {}).get("chat_session_id") or "qt_session"
        from agentkern.store_db import connect as _connect, append_event as _append
        c = _connect()
        try:
            eid, _seq = _append(c, "session", "session_config", sid)
            c.execute("INSERT INTO documents(event_id, kind, path, body) VALUES (?,?,?,?)",
                      (eid, "session_config", "session_config/" + cfg_hash, _j.dumps(payload)))
            c.commit()
        finally:
            c.close()
        try:
            from craftwerk.ui_qt.shared import global_logs as _gl
            _gl.append("System Log", "[SESSION] config " + cfg_hash
                       + " (preset=" + str(preset) + ", ak=" + str(_akver) + ")")
        except Exception:
            pass
        return cfg_hash

    def subscribe(self, callback: Callable[[AgentEvent], None]):
        self._subscribers.append(callback)

    def emit(self, event: AgentEvent):
        for sub in self._subscribers:
            sub(event)

    def request_stop(self):
        self._stop_requested = True

    def steer(self, text: str):
        """Inject a steering message to be evaluated mid-run (on next turn)."""
        self._steering_queue.put(UserMessage(content=text))

    def _defer_allowed(self, current_tokens, hard):
        """patch852 A4.2: honor an agent DEFER only inside the agency band -
        below (hard - SERVER_MARGIN). At/above, defer is denied and the fold
        proceeds; the 831 pre-send guard is the hard backstop above that."""
        _SM852 = SERVER_MARGIN  # patch854: module-level here (293), not compaction
        _flag = getattr(self, "_defer_compaction", False) or (
            self.options or {}).get("defer_compaction", False)
        if not _flag:
            return False
        try:
            _h = int(hard) if hard else 0
        except (TypeError, ValueError):
            _h = 0
        if _h <= 0:
            return False
        return int(current_tokens) < (_h - _SM852)

    def compact_history(self):
        from agentkern.hooks import HookEvent
        self.hooks.fire(HookEvent.PRE_COMPACTIFY, loop=self)
        sid = getattr(self, "chat_session_id", None) or (
            self.context.get("chat_session_id") if self.context else None) or "qt_session"
        self.messages = compact_messages(
            self.messages, self.model_config, self.options, sid,
            emit=self.emit, on_messages_replaced=self.on_messages_replaced)
        self.total_tokens = 0
        self.hooks.fire(HookEvent.POST_COMPACTIFY, loop=self,
                        summary=getattr(self.messages[0], "summary", "")
                        if self.messages else "")


    def _hygiene803(self):
        from agentkern.hygiene import ContextHygiene
        sid = getattr(self, "chat_session_id", None) or (
            self.context.get("chat_session_id") if self.context else None) or "qt_session"
        return ContextHygiene(sid, options=self.options, emit=self.emit)

    def _cap_oversized_results(self):
        n = self._hygiene803().cap_oversized_results(self.messages)
        if n and self.context is not None:
            self.context["_evict_refresh"] = True  # patch102 rebuild
        return n

    def _sweep_ephemeral_results(self, keep_latest=False):
        n = self._hygiene803().sweep_ephemeral_results(self.messages, keep_latest=keep_latest)
        if n and self.context is not None:
            self.context["_evict_refresh"] = True  # reuse patch102 rebuild
        return n

    def _execute_tools_parallel(self, tool_calls: list[ToolCall]) -> list[ToolResultMessage]:
        """Execute tool calls respecting sequential/parallel mode, Pi-style."""
        force_sequential = any(
            getattr(registry.get_tool(tc.name), 'execution_mode', 'parallel') == 'sequential'
            for tc in tool_calls
        )
        is_batch = not force_sequential and len(tool_calls) > 1

        if is_batch:
            self.emit(AgentEvent(type="batch_start", data={
                "count": len(tool_calls), "names": [tc.name for tc in tool_calls]
            }))

        results_ordered = [None] * len(tool_calls)

        def _run_one(tc: ToolCall):
            import time as _t1035
            _t0_1035 = _t1035.monotonic()
            if getattr(tc, "args", None) is None:
                err = getattr(tc, "_json_error", "unknown JSON error")
                preview = getattr(tc, "_raw_args_preview", "")
                content = (
                    f"Error: tool '{tc.name}' received malformed JSON.\n"
                    f"Parser error: {err}\n"
                    f"Args preview: {preview}\n"
                    f"Re-emit the tool call with valid JSON."
                )
                from agentkern.tool_registry import ToolResult
                result = ToolResult(content=content, is_error=True)
                self.emit(AgentEvent(type="tool_execution_end", data={
                    "name": tc.name, "result": result.content, "is_error": True,
                    "details": result.content, "tool_call_id": tc.id,
                    "duration_ms": int((_t1035.monotonic() - _t0_1035) * 1000)
                }))
                return ToolResultMessage(
                    tool_call_id=tc.id, content=result.content, is_error=True,
                    details=result.content
                )

            self.emit(AgentEvent(type="tool_execution_start", data={
                "name": tc.name, "args": tc.args, "tool_call_id": tc.id
            }))

            # 1. Check permission hook
            if self.before_tool_call and not self.before_tool_call(tc.name, tc.args):
                from agentkern.tool_registry import ToolResult
                result = ToolResult(content=f"Tool '{tc.name}' was blocked by the user.", is_error=True)
            else:
                # 2. Execute
                result = registry.execute(tc.name, tc.args, self.context)
                # 1130: discipline_report emit (s5.7 - the scan annotates context; surface it)
                _dn1130 = self.context.pop("discipline_notes", None)
                if _dn1130:
                    self.emit(AgentEvent(type="discipline_report",
                                         data={"count": len(_dn1130),
                                               "notes": _dn1130,
                                               "tool": tc.name}))


            _dur1035 = int((_t1035.monotonic() - _t0_1035) * 1000)
            self.emit(AgentEvent(type="tool_execution_end", data={
                "name": tc.name, "result": result.content, "is_error": result.is_error,
                "details": result.details, "tool_call_id": tc.id,
                "args": tc.args, "live_diff": getattr(result, "live_diff", None),
                "duration_ms": _dur1035
            }))
            try:  # 1035: timing debug channel - greppable ground truth per call
                from agentkern import debug as _dbg1035
                _dbg1035.log("timing", "%s %dms%s" % (
                    tc.name, _dur1035, " ERROR" if result.is_error else ""))
            except Exception:
                pass
            # patch193: first-class skill spans. use_skill/end_skill are
            # execution_mode=sequential, so this never runs on a batch thread.
            # The tool's execute() already mutated context['active_skill']
            # synchronously above, so read it back here.
            if not result.is_error and tc.name in ("use_skill", "end_skill"):
                if tc.name == "use_skill":
                    _sk = self.context.get("active_skill")
                    if _sk is not None:
                        self.emit(AgentEvent(type="skill_start", data={
                            "name": getattr(_sk, "name", "?"),
                            "write_authority": getattr(_sk, "write_authority", "read"),
                        }))
                else:
                    self.emit(AgentEvent(type="skill_end", data={}))
            return ToolResultMessage(
                tool_call_id=tc.id,
                content=result.content,
                is_error=result.is_error,
                details=result.details
            )

        if force_sequential:
            for i, tc in enumerate(tool_calls):
                results_ordered[i] = _run_one(tc)
        else:
            with ThreadPoolExecutor() as pool:
                futures = {pool.submit(_run_one, tc): i for i, tc in enumerate(tool_calls)}
                for fut in as_completed(futures):
                    i = futures[fut]
                    results_ordered[i] = fut.result()

        if is_batch:
            self.emit(AgentEvent(type="batch_end", data={"count": len(tool_calls)}))

        self._apply_batch_budget(results_ordered)
        return results_ordered


    def _apply_batch_budget(self, results):
        """Cap the AGGREGATE token cost of a tool batch entering context.
        Trims each result proportionally only when the combined size exceeds
        the budget, so a single small result is never touched. Protects the
        context window from N-way parallel reads stacking past n_ctx."""
        try:
            budget = int((self.options or {}).get("max_batch_result_tokens", 24000) or 24000)
        except Exception:
            budget = 24000
        if budget <= 0 or not results:
            return
        sizes = [len(getattr(r, "content", "") or "") for r in results]
        total_chars = sum(sizes)
        budget_chars = budget * 4
        if total_chars <= budget_chars:
            return
        import logging
        logging.warning("[BATCH] aggregate %d tok exceeds budget %d tok; "
                        "trimming %d result(s).", total_chars // 4,
                        budget, len(results))
        for r in results:
            content = getattr(r, "content", "") or ""
            if not content:
                continue
            share = int(budget_chars * (len(content) / total_chars))
            if share < 200:
                share = 200
            if len(content) > share:
                kept = content[:share]
                trimmed_tok = (len(content) - share) // 4
                r.content = (kept +
                             f"\n\n[TRUNCATED: batch budget reached \u2014 "
                             f"~{trimmed_tok} tok omitted from this result. "
                             f"Read the file directly for the full contents.]")

    def run(self, prompt: str):
        _cancel = self._fire_prompt_hook(prompt)
        if _cancel is not None:
            self.emit(AgentEvent(type="agent_error", data={"error": _cancel}))
            return

        self.is_running = True
        try:
            self.messages.append(UserMessage(content=prompt))
            system_prompt = self._prepare_turn_frame()
            self.emit(AgentEvent(type="agent_start"))
            limit = self.options.get("tool_call_limit", 25)

            for i in range(limit):
                if self._stop_requested:
                    self.emit(AgentEvent(type="agent_end", data={"reason": "stopped_by_user"}))
                    break

                # ── 1. STEERING INJECTION ─────────────────────────────────────
                while not self._steering_queue.empty():
                    self.messages.append(self._steering_queue.get_nowait())

                self._compaction_check()
                self.emit(AgentEvent(type="turn_start"))
                _sid796 = getattr(self, "chat_session_id", None) or (
                    self.context.get("chat_session_id") if self.context else None) or "qt_session"
                from agentkern import session_store as _ss796
                from agentkern import store_compaction as _sc796
                _ss796.save_turns(self.messages, _sid796)
                _tstate1064 = {}
                llm_messages = convert_to_llm(_sc796.load_active_context(_sid796), options=getattr(self, 'options', None), thinking_state_out=_tstate1064)
                try:
                    self.emit(AgentEvent(type="thinking_state", data={"states": _tstate1064}))
                except Exception:
                    pass
                # patch799: ## CONTEXT rides the TAIL (587 stable-head rule), never the system frame
                _cl799 = getattr(self, "_ctx_line585", None)
                if _cl799:
                    for _m799 in reversed(llm_messages):
                        if _m799.get("role") == "user":
                            _m799["content"] = (_m799.get("content") or "") + _cl799
                            break
                tool_schemas = registry.get_schemas(exclude=set((self.context.get("options", {}) or {}).get("exclude_tools") or []))

                # patch831: PROACTIVE pre-send hard-ceiling guard.
                try:
                    from agentkern.compaction import compute_context_tokens as _cct831
                    _hard831 = self.options.get("context_hard_limit") or self.options.get("context_window") or 0
                    _hard831 = int(_hard831) if _hard831 else 0
                    if _hard831 > 0:
                        _asm831 = _cct831(self.messages, options=self.options)
                        if _asm831 > _hard831:
                            import logging as _lg831
                            _lg831.warning("[ceiling-guard] %d > hard %d -> force-fold", _asm831, _hard831)
                            self._hygiene803().cap_oversized_results_from_store()  # 828 net first
                            self.compact_history()
                            _sid831 = getattr(self, "chat_session_id", None) or (
                                self.context.get("chat_session_id") if self.context else None) or "qt_session"
                            from agentkern import session_store as _ss831
                            from agentkern import store_compaction as _sc831
                            _ss831.save_turns(self.messages, _sid831)
                            llm_messages = convert_to_llm(_sc831.load_active_context(_sid831), options=getattr(self, 'options', None))
                            _asm2831 = _cct831(self.messages, options=self.options)
                            if _asm2831 > _hard831:
                                self.emit(AgentEvent(type="agent_error", data={"error":
                                    "Context still over limit (%d > %d) after force-fold. "
                                    "Send refused - evict or delete a large turn to proceed."
                                    % (_asm2831, _hard831)}))
                                self.emit(AgentEvent(type="turn_end", data={"has_tools": False}))
                                break
                except Exception as _e831:
                    import logging as _lg831b
                    _lg831b.warning("[ceiling-guard] failed: %s", _e831)

                # ── 3. LLM STREAM WITH OVERFLOW RETRY ──────────── (1008 -> _stream_llm_turn)
                ast_msg, success, llm_messages = self._stream_llm_turn(
                    system_prompt, llm_messages, tool_schemas)

                if not success:
                    raise Exception("Failed to stream LLM response after retries.")

                self.messages.append(ast_msg)
                self.emit(AgentEvent(type="message_end", data=ast_msg))

                if self._stop_requested: break

                # ── 4. EXECUTE TOOLS (Parallel) ───────────────────────────────
                if not ast_msg.tool_calls:
                    self._sweep_ephemeral_results(keep_latest=False)  # 582
                    self._cap_oversized_results()  # 583
                    self._hygiene803().cap_oversized_results_from_store()  # 828
                    self.emit(AgentEvent(type="turn_end", data={"has_tools": False}))
                    break  # Natural exit

                tool_results = self._dispatch_tools(ast_msg)
                # Check if ALL tools requested termination
                should_terminate = all(getattr(r, "terminate", False) for r in tool_results) and bool(tool_results)
                if should_terminate: break

                # ── 5. LIMIT CATCH ────────────────────────────────────────────
                if i == limit - 1:
                    sys_msg = UserMessage(content="SYSTEM NOTIFICATION: Maximum consecutive tool calls reached. Summarize progress and await user input.")
                    self.messages.append(sys_msg)

        except Exception as e:
            import logging
            logging.exception("AgentLoop error")
            from agentkern.hooks import HookEvent
            self.hooks.fire(HookEvent.ERROR_OCCURRED, error=e)
            self._error_emitted = True
            self.emit(AgentEvent(type="agent_error", data={"error": str(e)}))

        finally:
            from agentkern.hooks import HookEvent
            self.hooks.fire(HookEvent.SESSION_END, loop=self)
            self.is_running = False
            if not self._stop_requested and not getattr(self, "_error_emitted", False):
                self.emit(AgentEvent(type="agent_end", data={"reason": "completed"}))

    def _dispatch_tools(self, ast_msg):
        # 1009 extract: turn_end(has_tools) emit + JSON arg-parse +
        # _execute_tools_parallel + 102 evict-refresh rebuild + 887 keep_result
        # hygiene_report emit. No breaks (natural-exit + terminate stay in run).
        self.emit(AgentEvent(type="turn_end", data={"has_tools": True}))

        # Parse JSON args
        for tc in ast_msg.tool_calls:
            try: tc.args = json.loads(tc._raw_args) if tc._raw_args else {}
            except json.JSONDecodeError as e:
                tc.args = None
                tc._json_error = str(e)
                tc._raw_args_preview = tc._raw_args[:200] if tc._raw_args else ""

        # Execute
        if self.context is not None:  # 1053: footer-grade number for get_context_status
            self.context["_server_exact_tokens"] = getattr(self, "total_tokens", 0) or None
        tool_results = self._execute_tools_parallel(ast_msg.tool_calls)
        self.messages.extend(tool_results)
        # 795: mid-turn sweep REMOVED - it evicted mid-body results
        # (~pos 8192), breaking the KV prefix on the next prefill.
        # Turn-end sweep (keep_latest=False) collapses all reversibly.

        # patch102: if a tool (evict_context) reclaimed context, rebuild
        # the in-memory message list from the store's assembler so the
        # evicted bytes stop counting toward the prompt on the NEXT
        # iteration. The tool flagged context['_evict_refresh']; it never
        # touched self.messages directly. Reuses on_messages_replaced.
        # 887 A4.5: surface a keep_result pin on the bus (the
        # tool set _pending_keep; tools cannot emit directly).
        if self.context and self.context.get("_pending_keep"):
            _pk = self.context.pop("_pending_keep", None) or {}
            self.emit(AgentEvent(type="hygiene_report", data={
                "action": "keep_result", "count": _pk.get("count", 1),
                "detail": _pk.get("reason", ""),
                "evicted_tcids": [_pk.get("tcid")] if _pk.get("tcid") else []}))
        if self.context and self.context.get("_evict_refresh"):
            self.context["_evict_refresh"] = False
            try:
                from agentkern import session_store as _store102
                _sid = getattr(self, "chat_session_id", None) or (
                    self.context.get("chat_session_id")
                    if self.context else None) or "qt_session"
                _rebuilt = _store102.load_active_context(_sid)
                if _rebuilt:
                    self.messages = _rebuilt
                    self.total_tokens = 0
                    if self.on_messages_replaced:
                        try:
                            self.on_messages_replaced(self.messages)
                        except Exception:
                            pass
            except Exception as _e102:
                import logging as _lg102
                _lg102.warning("[EVICT] context refresh failed: %s", _e102)

        return tool_results

    def _stream_llm_turn(self, system_prompt, llm_messages, tool_schemas):
        # 1008 extract: LLM stream + overflow-retry while (800 prefix guard,
        # message_start/update/tool_start/tool_arg/pp_progress/usage emits, 400/413 retry).
        # Inner breaks are stream-for/tail-inject scoped, not run-loop. Returns the
        # assistant message, stream success flag, and (possibly retried) llm_messages.
        stream_retries = 0
        success = False

        while stream_retries < 2 and not success:
            ast_msg = AssistantMessage()
            active_tools: dict[int, ToolCall] = {}
            self.emit(AgentEvent(type="message_start", data=ast_msg))

            try:
                # patch800: prefix-stability guard (587/792/799 class -> trace assertion)
                try:
                    import hashlib as _h800, json as _j800
                    _head800 = _h800.sha1((system_prompt + _j800.dumps(tool_schemas or [], sort_keys=True)).encode()).hexdigest()[:12]
                    _prev800 = getattr(self, '_prefix_hash800', None)
                    if _prev800 is not None and _prev800 != _head800:
                        self.emit(AgentEvent(type='prefix_break', data={'prev': _prev800, 'now': _head800}))
                    self._prefix_hash800 = _head800
                    # 1098: head_tokens (F1 - instrumentation only, no cap)
                    try:
                        from agentkern.tokenizer import count_text as _ct1098
                        if isinstance(self.options, dict):
                            self.options['_head_tokens'] = int(_ct1098(system_prompt + _j800.dumps(tool_schemas or [], sort_keys=True)))
                    except Exception:
                        pass
                except Exception as _e800:
                    import logging; logging.warning('[prefix-guard] %s', _e800)
                for etype, edata in stream_llama(self.model_config, system_prompt, llm_messages, tool_schemas, self.options):
                    if self._stop_requested: break

                    if etype == "text":
                        ast_msg.content += edata
                        self.emit(AgentEvent(type="message_update", data={"type": "text", "delta": edata}))
                    elif etype == "thinking":
                        ast_msg.thinking = (ast_msg.thinking or "") + edata
                        self.emit(AgentEvent(type="message_update", data={"type": "thinking", "delta": edata}))
                    elif etype == "tool_start":
                        tc = ToolCall(id=edata["id"], name=edata["name"], index=edata["index"])
                        ast_msg.tool_calls.append(tc)
                        active_tools[edata["index"]] = tc
                        self.emit(AgentEvent(type="tool_start", data={"id": tc.id, "name": tc.name}))
                    elif etype == "tool_arg":
                        tc = active_tools.get(edata["index"])
                        if tc:
                            tc._raw_args += edata["chunk"]
                            self.emit(AgentEvent(type="tool_arg", data={"id": tc.id, "raw_args": tc._raw_args, "chunk": edata["chunk"]}))
                    elif etype == "pp_progress":
                        self._last_pp1029 = edata  # 1029/E0
                        self.emit(AgentEvent(type="pp_progress", data=edata))
                    elif etype == "usage":
                        self.total_tokens = edata.get("total_tokens", 0)
                        self.emit(AgentEvent(type="message_update", data={"type": "usage", "tokens": edata.get("total_tokens", edata.get("output_tokens", 0))}))

                success = True # Stream completed normally
                # --- 1029/E0: pp_report from the turn's final prompt_progress ---
                _pp1029 = getattr(self, "_last_pp1029", None)
                self._last_pp1029 = None
                if _pp1029:
                    _v1029 = pp_verdict(_pp1029.get("total"), _pp1029.get("cache"))
                    if _v1029 and _v1029["verdict"] != "cached":
                        self.emit(AgentEvent(type="pp_report", data=_v1029))
                        try:
                            from craftwerk.ui_qt.shared import global_logs as _gl1029
                            _gl1029.append("System Log",
                                "[PP] reprocess: %d/%d tok (ratio %.2f) - cause in llama-server.log"
                                % (_v1029["prompt_n"], _v1029["total"], _v1029["ratio"]))
                        except Exception:
                            pass  # headless host has no System Log

            except requests.HTTPError as e:
                if hasattr(e, "response") and e.response.status_code in (400, 413) and "context" in e.response.text.lower():
                    self.emit(AgentEvent(type="message_end", data=ast_msg))
                    self.emit(AgentEvent(type="agent_error", data={"error": "Context Overflow caught! Emergency Compaction..."}))
                    self._error_emitted = False
                    self.compact_history()
                    _sid796 = getattr(self, "chat_session_id", None) or (
                        self.context.get("chat_session_id") if self.context else None) or "qt_session"
                    from agentkern import session_store as _ss796
                    from agentkern import store_compaction as _sc796
                    _ss796.save_turns(self.messages, _sid796)
                    _tstate1064 = {}
                llm_messages = convert_to_llm(_sc796.load_active_context(_sid796), options=getattr(self, 'options', None), thinking_state_out=_tstate1064)
                try:
                    self.emit(AgentEvent(type="thinking_state", data={"states": _tstate1064}))
                except Exception:
                    pass
                    # patch799: ## CONTEXT rides the TAIL (587 stable-head rule), never the system frame
                    _cl799 = getattr(self, "_ctx_line585", None)
                    if _cl799:
                        for _m799 in reversed(llm_messages):
                            if _m799.get("role") == "user":
                                _m799["content"] = (_m799.get("content") or "") + _cl799
                                break
                    stream_retries += 1
                else:
                    raise
        return ast_msg, success, llm_messages

    def _compaction_check(self):
        # 1007 extract: pre-call compaction trigger + context_tokens/compaction_status
        # emits (in order). Self-contained (ESCAPES=[]); mutates only self flags/options.
        # ── 2. COMPACTION CHECK (Pre-Call) ────────────────────────────
        # patch97: ONE number. Use compute_context_tokens — the
        # SAME function the UI label uses — so the compaction trigger
        # and the displayed counter can never diverge. server_exact
        # (last usage.prompt_tokens) wins when present; else estimate
        # = sum(estimate_tokens) + system/skills cost.
        from agentkern.compaction import compute_context_tokens
        _proot97 = None
        if self.context and self.context.get("project") is not None:
            _proot97 = getattr(self.context["project"], "project_root", None)
        _se97 = getattr(self, "total_tokens", 0) or None
        current_tokens = compute_context_tokens(
            self.messages, self.options, _proot97, server_exact=_se97)

        # patch836: server /props is the window source of truth
        # (YAML can be stale); reserve derives from it, never fixed.
        from agentkern.compaction import (resolve_window as _rw836,
            window_derived_defaults as _wdd836)
        _hard = _rw836(self.options, self.model_config, emit=self.emit)
        _hard = int(_hard)
        reserve = _wdd836(_hard)["reserve"]
        soft = min(_hard - reserve, int(_hard * 0.85))
        soft = max(soft, 1000)  # never negative/absurd
        # TEST OVERRIDE: compaction_trigger_tokens wins when set.
        _ovr = self.options.get("compaction_trigger_tokens", 0) or 0
        if _ovr and int(_ovr) > 0:
            threshold = int(_ovr)
            _mode = "OVERRIDE"
        else:
            threshold = soft
            _mode = "derived"
        import logging as _lg
        _lg.info("[COMPACT] check: tokens=%d trigger=%d (soft=%d hard=%d %s) %s",
                 current_tokens, threshold, soft, _hard, _mode,
                 "-> COMPACTING" if current_tokens > threshold
                 else "(under)")
        _forced = self.options.get("force_compact_now", False) or getattr(self, "_force_compact_now", False)
        _suspended = self.options.get("compaction_suspended", False)
        _skip = self.options.get("skip_next_compaction", False) or getattr(self, "_skip_next_compaction", False)
        from agentkern.compaction import window_derived_defaults as _wdd910
        _def910 = _wdd910(_hard)["keep_recent_tokens"]
        _krt = int((self.options or {}).get("keep_recent_tokens", _def910) or _def910)  # patch778/910
        _floor = compute_suspend_floor(_hard, _krt)
        _over = current_tokens > threshold
        _suppressed = False
        if _forced:
            self._force_compact_now = False
            self.compact_history()
        elif _suspended:
            if current_tokens >= _floor:
                _lg.info("[COMPACT] suspend floor reached (%d >= %d) -> forcing", current_tokens, _floor)
                self.compact_history()
            else:
                _suppressed = _over
        elif _skip:
            self._skip_next_compaction = False
            self.options["skip_next_compaction"] = False
            _suppressed = _over
        elif _over and self._defer_allowed(current_tokens, _hard):
            # patch852 A4.2: agent deferred this fold; BOUNDED by
            # (hard - SERVER_MARGIN). The 831 pre-send guard still
            # overrules near the cliff. One-shot: consumed here.
            self._defer_compaction = False
            self.options["defer_compaction"] = False
            _suppressed = _over
            self.emit(AgentEvent(type="compaction_status", data={
                "current_tokens": current_tokens, "threshold": threshold,
                "hard": _hard, "deferred": True,
                "defer_reason": getattr(self, "_defer_reason", "") or
                    (self.options or {}).get("defer_reason", "")}))
        elif _over:
            self.compact_history()
        # patch97: emit the authoritative context size so the UI
        # label tracks the trigger on EVERY checkpoint (incl. after a
        # file read) — not only on usage/turn_end. This is the single
        # number; the label is now a mirror of the decision input.
        self.emit(AgentEvent(type="context_tokens", data={
            "current_tokens": current_tokens, "threshold": threshold,
            "hard": _hard, "soft": soft, "floor": _floor,
            "suspended": bool(_suspended), "skip_next": bool(_skip),
            "over_soft": bool(_over), "suppressed": bool(_suppressed)}))
        self.emit(AgentEvent(type="compaction_status", data={
            "current_tokens": current_tokens, "threshold": threshold,
            "hard": _hard, "soft": soft, "floor": _floor,
            "suspended": bool(_suspended), "skip_next": bool(_skip),
            "over_soft": bool(_over), "suppressed": bool(_suppressed)}))


    def _fire_prompt_hook(self, prompt: str):
        # 1006 extract: USER_PROMPT_SUBMIT hook; returns cancel msg or None (no emit).
        from agentkern.hooks import HookEvent
        prompt_results = self.hooks.fire(HookEvent.USER_PROMPT_SUBMIT, prompt=prompt, messages=self.messages)
        if any(r.cancel for r in prompt_results):
            return next((r.message for r in prompt_results if r.cancel and r.message), "Blocked by hook")
        return None

    def _prepare_turn_frame(self) -> str:
        # 1006 extract: skill thinking-router (387) + system prompt + 585 ## CONTEXT line. No emit.
        project_root = None
        if self.context and self.context.get("project") is not None:
            project_root = getattr(self.context["project"], "project_root", None)
        try:
            _as = self.context.get("active_skill") if self.context else None
            self.options["active_skill_name"] = getattr(_as, "name", None) if _as else None
            _th = str(getattr(_as, "thinking", "on")).lower() if _as else "on"
            if _th in ("off", "false", "no", "0"):
                self.options.update({"enable_thinking": False,
                                     "temperature": 0.7, "top_p": 0.8,
                                     "_skill_sampling": True})
            elif self.options.pop("_skill_sampling", None):
                for _k in ("enable_thinking", "temperature", "top_p"):
                    self.options.pop(_k, None)
        except Exception:
            pass
        system_prompt = _build_system(self.options, project_root)
        try:
            from agentkern.tool_registry import context_status
            _sid585 = getattr(self, "chat_session_id", None) or (
                self.context.get("chat_session_id") if self.context else None) or "qt_session"
            _st = context_status(_sid585, self.messages, self.options)
            if not _st.get("error"):
                _uq = (int(_st['used_tokens']) // 2000) * 2
                _pq = f" (~{int(_st['pct'] // 5) * 5}%)" if _st.get("pct") is not None else ""
                _w = _st.get("window") or "?"
                _wk = f"{int(_w) // 1000}k" if _w != "?" else "?"
                _whq = (int(_st['whales_gt4k']) // 3) * 3
                _stq = (int(_st['stale_candidates']) // 3) * 3
                self._ctx_line585 = (f"\n\n## CONTEXT\n~{_uq}k/{_wk} tok{_pq} | "
                                  f"~{_whq}+ results >4k, ~{_stq}+ stale. "
                                  "Awareness only - evict/distill when YOU judge it useful, "
                                  "at any fill level; prefer extract-then-evict (save_finding).")
        except Exception:
            pass
        return system_prompt
