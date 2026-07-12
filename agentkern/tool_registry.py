# craftwerk/core/tool_registry.py

import json
import re
from pathlib import Path
from typing import Dict, Any, List, Type, Optional, Literal
from dataclasses import dataclass
from pydantic import BaseModel, Field

# =========================================================================
# PI-INSPIRED DATA TYPES
# =========================================================================

@dataclass
class ToolResult:
    """Standardized return type for all tools, mapping to Pi's ToolResult."""
    content: str
    is_error: bool = False
    terminate: bool = False
    details: str | None = None # LLM-invisible output for the UI
    live_diff: object | None = None  # patch361: (old,new) tuple for animation; NEVER persisted


class Tool:
    """
    Base protocol for all Autopilot tools.
    """
    name: str = ""
    description: str = ""
    args_schema: type[BaseModel] | None = None
    execution_mode: Literal["parallel", "sequential"] = "parallel"
    requires_confirmation: bool = False

    def confirmation_message(self, args: dict) -> str:
        """Human-readable description of what's about to happen."""
        return f"Allow agent to run '{self.name}'?"

    def execute(self, args: BaseModel | None, context: dict[str, Any]) -> ToolResult:
        raise NotImplementedError

    @classmethod
    def to_schema(cls) -> dict[str, Any]:
        props = {}
        req = []
        if cls.args_schema:
            schema = cls.args_schema.model_json_schema() if hasattr(cls.args_schema, "model_json_schema") else cls.args_schema.schema()
            props = schema.get("properties", {})
            req = schema.get("required", [])

        return {
            "type": "function",
            "function": {
                "name": cls.name,
                "description": cls.description,
                "parameters": {
                    "type": "object",
                    "properties": props,
                    "required": req
                }
            }
        }

class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool_cls: type[Tool]):
        tool_instance = tool_cls()
        if not tool_instance.name:
            raise ValueError(f"Tool {tool_cls.__name__} must define a 'name'.")
        self._tools[tool_instance.name] = tool_instance
        return tool_cls

    def get_schemas(self, exclude=None) -> list[dict[str, Any]]:
        # 684: schema-level filter (grandchild guard) - NOT a second gate;
        # excluded tools simply never reach the child model.
        _ex = exclude or set()
        return [tool.to_schema() for n, tool in self._tools.items() if n not in _ex]

    def get_tool(self, name: str) -> Tool | None:
        return self._tools.get(name)

    # Tools that mutate the filesystem, the selection, or run code.
    # Blocked when agent_mode != 'agent'.
    # patch423: tools subject to the G2 deny-list (.craftwerk/ignore)
    READ_TOOLS = {"read_file", "search_file_content", "search_files"}

    WRITE_TOOLS = {
        "apply_supersede",  # K1 rung-3: mutates recall overlay
        "propose_skill",

        "write_file", "apply_patch", "replace_text", "replace_regex",
        "execute_bash", "select_files", "clear_selection",
        "save_context", "add_files_to_context", "load_context",
        "open_in_workspace",
        "cleanup_duplicates",
        "proc_start", "proc_write", "proc_kill",  # 1083 F11 (proc_read stays read-class)
    }

    def execute(self, name: str, args_dict: dict[str, Any], context: dict[str, Any]) -> ToolResult:
        tool = self.get_tool(name)
        if not tool:
            return ToolResult(content=f"Error: Tool '{name}' is not registered.", is_error=True)

        # patch688: runtime DEPTH GUARD - a harness child (HARNESS_CHILD_OPTS
        # set by the parent, cli.py 684) may never spawn grandchildren. Schema
        # exclude_tools is soft; this is the hard stop, IN the one gate.
        import os as _os688
        if name in ("run_scenario", "sub_agent") and _os688.environ.get("HARNESS_CHILD_OPTS"):
            return ToolResult(
                content=f"Blocked: '{name}' is unavailable inside a harness "
                        f"child run (depth guard - no grandchildren).",
                is_error=True,
            )
        # 1128: tier-0 discipline scan (advisory annotate; procedural-memory s4.5 Tier-0).
        # Scans WRITE-tool text args pre-dispatch; a hit emits gate_fired and
        # rides context for the host's System-Log leg. Fail-open: an advisory
        # scan error must never block dispatch.
        if name in self.WRITE_TOOLS:
            try:
                from agentkern import discipline as _disc1128
                _draft = " ".join(str(v) for v in (args_dict or {}).values()
                                  if isinstance(v, str))
                _surface = "shell" if name == "execute_bash" else "patch"  # 1129: shell surface
                _hits = _disc1128.scan_draft(_draft, _surface)
                if _hits:
                    _note = _disc1128.record_fires(
                        _hits, context.get("session_id", "qt_session"))
                    context.setdefault("discipline_notes", []).append(_note)
                    print("[DISCIPLINE] " + str(len(_hits))
                          + " advisory gate(s) fired on '" + name + "'")
            except Exception as _e1128:
                print("[DISCIPLINE] scan error (fail-open): " + repr(_e1128))

        # Read-only enforcement. The mode is set per-session via the
        # dropdown in the chat panel and flows through opts → context.
        mode = (context.get("options", {}) or {}).get("agent_mode", "agent")
        if mode in ("ask", "plan") and name in self.WRITE_TOOLS:
            return ToolResult(
                content=f"Blocked: tool '{name}' is not available in '{mode}' mode. "
                        f"Switch the agent mode dropdown to 'agent' to enable writes.",
                is_error=True,
            )

        # patch191: skill-scoped read-only enforcement. A skill activated via
        # use_skill carries write_authority; 'read' blocks all WRITE_TOOLS for as
        # long as it is active (until end_skill). Same set as the mode gate above.
        _askill = context.get("active_skill")
        if _askill is not None and getattr(_askill, "write_authority", "read") == "read" \
                and name in self.WRITE_TOOLS:
            _sname = getattr(_askill, "name", "?")
            return ToolResult(
                content=f"Blocked: skill '{_sname}' is read-only (write_authority="
                        f"read) and cannot run '{name}'. Call end_skill('{_sname}') "
                        f"first if this skill's work is complete and you must write.",
                is_error=True,
            )
        # K6(997): curation-matrix autonomy gate. DORMANT until a tool declares
        # decision_kind (none do in 997) - so this is behavior-preserving. When a
        # kind is set and the verdict needs authorization without a grant, pause
        # for confirmation (same confirm-pause shape delete uses today).
        _dkind = getattr(tool, "decision_kind", None)
        if _dkind:
            from agentkern.curation import decision_for as _df
            _verdict = _df(_dkind, context.get("options", {}) or {})
            if _verdict != "autonomous":
                # K6(1000): a 'confirm' verdict on a tool that ALREADY renders its
                # own per-call prompt (requires_confirmation) must NOT pre-empt it -
                # fall through so the host shows the SPECIFIC prompt (seqs/reason),
                # not the gate's generic string. suggest/human-only always pause here;
                # confirm on a prompt-less tool pauses here too. Keeps armed-delete
                # byte-parity (grant->autonomous->requires_confirmation).
                if not (_verdict == "confirm"
                        and getattr(tool, "requires_confirmation", False)):
                    try:
                        from agentkern.store_db import connect as _c997, append_event as _ae997
                        _cc = _c997()
                        try:
                            _ae997(_cc, stream="session", type_="autonomy_decision",
                                   session_id=context.get("session_id", "nosession"))
                            _cc.commit()
                        finally:
                            _cc.close()
                    except Exception:
                        pass  # event is diagnostic; never block the gate on it
                    return ToolResult(
                        content=f"Confirmation required ({_verdict}) for '{name}' "
                                f"[decision_kind={_dkind}]. Enable an autonomy grant "
                                f"or confirm this action.", is_error=False)

        # patch423: G2 deny-list - read/search hygiene, SAME gate, fires first.
        _opts0 = (context.get("options", {}) or {})
        if _opts0.get("sandbox_jail") and name in self.READ_TOOLS:
            from agentkern import sandbox_policy as _sp0
            _root0 = context.get("project_root") or _opts0.get("project_root") or "."
            _p0 = ((args_dict or {}).get("path") or (args_dict or {}).get("file_path")
                   or (args_dict or {}).get("directory"))
            if _p0:
                _d0 = _sp0.check_read(
                    str(Path(_root0) / _p0) if not str(_p0).startswith("/") else str(_p0),
                    _root0)
                if not _d0.allowed:
                    return ToolResult(
                        content=f"Blocked by deny-list [{_d0.rule}]: {_d0.reason}",
                        is_error=True)

        # patch412: G1 sandbox jail - pure policy, ONE gate (s7). Fires only
        # when the session runs jailed (options.sandbox_jail, embedded default).
        _opts = (context.get("options", {}) or {})
        if _opts.get("sandbox_jail") and name in self.WRITE_TOOLS:
            from agentkern import sandbox_policy as _sp
            _root = context.get("project_root") or _opts.get("project_root") or "."
            _jr = _opts.get("jail_roots") or _sp.DEFAULT_JAIL_ROOTS
            _d = None
            if name == "execute_bash":
                _d = _sp.check_bash(str((args_dict or {}).get("command", "")), _root)
            else:
                _p = (args_dict or {}).get("path") or (args_dict or {}).get("file_path")
                if _p:
                    _d = _sp.check_write(str(Path(_root) / _p) if not str(_p).startswith("/") else _p,
                                         _root, jail_roots=_jr)
            if _d is not None and not _d.allowed:
                return ToolResult(
                    content=f"Blocked by sandbox policy [{_d.rule}]: {_d.reason}",
                    is_error=True,
                )

        hooks = context.get("hooks")
        if hooks:
            from agentkern.hooks import HookEvent
            pre_results = hooks.fire(HookEvent.PRE_TOOL_USE, tool_name=name, args=args_dict, context=context)
            for r in pre_results:
                if r.cancel:
                    return ToolResult(content=r.message or f"Tool {name} blocked by hook.", is_error=True)
                if r.modify:
                    if args_dict is None: args_dict = {}
                    args_dict.update(r.modify)

        try:
            if tool.args_schema:
                parsed_args = tool.args_schema(**(args_dict or {}))
                result = tool.execute(parsed_args, context)
            else:
                result = tool.execute(None, context)
        except Exception as e:
            import logging
            logging.exception(f"Tool Execution Error ({name})")
            result = ToolResult(content=f"Tool Execution Error ({name}): {str(e)}", is_error=True)

        if hooks:
            from agentkern.hooks import HookEvent
            post_results = hooks.fire(HookEvent.POST_TOOL_USE, tool_name=name, args=args_dict, result=result)
            for r in post_results:
                if r.modify and "content" in r.modify:
                    result.content = r.modify["content"]

        # patch446: G2-2 boundary redaction - SAME gate, fires on read/bash
        # OUTPUT before it enters context or the spine (s0.2: boundary
        # transform, never stored-row mutation). Off-switch: options.secret_redaction.
        if (_opts0.get("secret_redaction", True)
                and (name in self.READ_TOOLS or name == "execute_bash")
                and result is not None
                and isinstance(result.content, str)):
            from agentkern.secret_scan import redact as _redact446
            _rc, _rn = _redact446(result.content)
            if _rn:
                result.content = _rc + f"\n[secret-redaction: {_rn} secret(s) replaced at the tool boundary]"


        return result

# Singleton instance
registry = ToolRegistry()

# ... (Keep all existing tool definitions below this point untouched) ...


# =========================================================================
# FILE SYSTEM TOOLS
# =========================================================================

class ReadFileArgs(BaseModel):
    path: str = Field(..., description="Path RELATIVE TO THE PROJECT ROOT. Always. Even if you just listed a parent directory, do NOT prepend its name again - the listing output already includes the prefix. Example: after `list_directory(\"src\")` returns `src/craftwerk`, the next call is `list_directory(\"src/craftwerk\")`, NOT `list_directory(\"src/src/craftwerk\")`.")
    line_start: int | None = Field(None, description="Starting line number (1-indexed).")
    line_end: int | None = Field(None, description="Ending line number.")
    force: bool = Field(False, description="Almost always leave false. If the file is already in context and unchanged on disk, the read returns a short UNCHANGED notice instead of duplicate bytes - that notice IS a successful re-read confirmation. Set true ONLY if the user explicitly demands re-loading identical bytes.")


# [polish-r2] duplicate-segment detection for path arguments
def _suggest_path_fix(path):
    """If `path` has an adjacent duplicated segment like 'src/src/foo',
    return the de-duplicated form 'src/foo'. Returns None if no
    duplicate-adjacent segment is found."""
    if not path:
        return None
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    cleaned = []
    changed = False
    i = 0
    while i < len(parts):
        if i + 1 < len(parts) and parts[i] == parts[i + 1]:
            cleaned.append(parts[i])
            i += 2
            changed = True
        else:
            cleaned.append(parts[i])
            i += 1
    if not changed:
        return None
    return "/".join(cleaned)
# [/polish-r2]

class ListSummariesArgs(BaseModel):
    pass


@registry.register
class ListSummariesTool(Tool):
    """patch146: agent reads the cheap summary manifest (index/range/level/
    ~tokens/peek) of standing level-1 summaries, to decide which to roll up."""
    name = "list_summaries"
    description = ("List standing level-1 conversation summaries with their "
                   "index, covered seq range, ~token cost, and a short peek. "
                   "Use before rollup_summaries to choose which to combine. "
                   "Disposable bugfix-noise segments are good roll-up "
                   "candidates; a precious early roadmap/readme segment is not.")
    args_schema = ListSummariesArgs
    execution_mode = "sequential"

    def execute(self, args, context):
        import json as _json
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        man = _store.summary_manifest(sid)
        if not man:
            return ToolResult(content="No standing level-1 summaries.")
        return ToolResult(content=_json.dumps(man, indent=2))


class RollupSummariesArgs(BaseModel):
    indices: list[int] = Field(
        description="Indices (from list_summaries) of the level-1 summaries to "
                    "roll into ONE level-2. Provide >=2.")


@registry.register
class RollupSummariesTool(Tool):
    """patch146: roll selected level-1 summaries into one level-2 (segmented
    append-only; supersedes the selected, recoverable). Drives the SAME core as
    the UI 'compact selected summaries' button."""
    name = "rollup_summaries"
    description = ("Combine >=2 level-1 summaries (by their list_summaries "
                   "index) into one level-2 summary covering their unioned "
                   "range. The originals are superseded but recoverable. Use to "
                   "compress disposable summary segments; never roll up a "
                   "precious early-context segment.")
    args_schema = RollupSummariesArgs
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        mc = context.get("model_config")
        if not mc:
            return ToolResult(content="Error: model_config unavailable in tool "
                                      "context.", is_error=True)
        man = _store.summary_manifest(sid)
        if not man:
            return ToolResult(content="No standing level-1 summaries to roll up.",
                              is_error=True)
        by_index = {m["index"]: m["event_id"] for m in man}
        ids = []
        bad = []
        for i in (args.indices or []):
            if i in by_index:
                ids.append(by_index[i])
            else:
                bad.append(i)
        if bad:
            return ToolResult(content="Unknown summary index(es): " + str(bad)
                              + ". Call list_summaries for current indices.",
                              is_error=True)
        if len(ids) < 2:
            return ToolResult(content="Provide >=2 valid indices to roll up.",
                              is_error=True)
        res = _store.rollup_summaries(ids, mc, sid)
        if res.get("error"):
            return ToolResult(content="Roll-up failed: " + res["error"],
                              is_error=True)
        return ToolResult(content=(
            "Rolled up " + str(res.get("folded_count")) + " summaries into one "
            "level-2 covering seq " + str(res.get("covers_from_seq")) + "-"
            + str(res.get("covers_to_seq")) + " (~"
            + str(res.get("summary_tokens")) + " tok). Originals superseded "
            "(recoverable)."))


class DropTurnsArgs(BaseModel):
    seqs: list[int] = Field(
        description="Spine seq positions (from context_manifest) of turns to "
                    "drop from context. Each drops its WHOLE turn group "
                    "(user->assistant->tool_results), recoverable. Pass the "
                    "seq of any row in a turn; the group resolves automatically.")


@registry.register
class DropTurnsTool(Tool):
    """patch268 (A3/L1): drop whole-turn groups from context (status='dropped',
    append-only, recoverable). Reuses the store's set_turn_status_range grouping
    (user->next-user, snapped outward around skill spans). Dedupes overlapping
    seqs to distinct groups so a group is never dropped twice. NOT a WRITE_TOOL:
    this curates the chat log (§2.6 agent-exposable), it does not touch the
    filesystem or run code. L3 hard-delete is UI-only — no agent tool."""
    name = "drop_turns"
    description = ("Drop one or more chat turns from the live context to "
                   "reclaim tokens (e.g. obvious duplicates flagged by "
                   "context_manifest's is_duplicate_of). Pass seqs from the "
                   "manifest; each drops its whole turn group, RECOVERABLE "
                   "(the user can restore). Use for routine cleanup of "
                   "redundant context; never drop a turn you may still need.")
    args_schema = DropTurnsArgs
    execution_mode = "sequential"
    requires_confirmation = True

    def confirmation_message(self, args):
        seqs = args.get("seqs") if isinstance(args, dict) else getattr(args, "seqs", [])
        return f"Allow agent to drop {len(seqs or [])} turn(s) from context (recoverable)?"

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        seqs = list(args.seqs or [])
        if not seqs:
            return ToolResult(content="No seqs provided.", is_error=True)
        # map each seq -> its turn event_id (events join; chat_turns has no seq)
        c = _store.connect()
        try:
            seq_to_eid = {}
            for s in seqs:
                row = c.execute(
                    "SELECT t.event_id FROM chat_turns t JOIN events e "
                    "ON e.id=t.event_id WHERE e.session_id=? AND e.seq=?",
                    (sid, s)).fetchone()
                if row:
                    seq_to_eid[s] = row[0]
        finally:
            c.close()
        bad = [s for s in seqs if s not in seq_to_eid]
        if bad:
            return ToolResult(
                content="Unknown seq(s) (not chat turns in this session): "
                        + str(bad) + ". Call context_manifest for valid seqs.",
                is_error=True)
        # drop each group; dedupe — skip a seq already swept into a prior group
        already = set()
        dropped_groups = 0
        total_rows = 0
        for s in sorted(seq_to_eid):
            if seq_to_eid[s] in already:
                continue
            n, aff = _store.drop_turns(seq_to_eid[s], sid)
            if n:
                dropped_groups += 1
                total_rows += n
            already.update(aff)
        context["_evict_refresh"] = True  # ask the loop to rebuild from store
        return ToolResult(
            content=f"Dropped {dropped_groups} turn group(s) "
                    f"({total_rows} row(s)) from context. Recoverable by the "
                    f"user via the chat menu.",
            details=f"dropped_groups={dropped_groups} rows={total_rows}")


@registry.register
class CollectDroppedTool(Tool):
    """patch268 (A3/L2 enumeration): list the dropped turns so the agent can
    review the recoverable pile. The collapsed-container UI (true L2 collect)
    is blocked on per-container IDs (§8-B2); this is the core enumeration."""
    name = "collect_dropped"
    description = ("List all turns currently dropped from context (the "
                   "recoverable pile), in seq order, with a short preview. "
                   "Use to review what has been dropped before deciding "
                   "whether to restore or leave it.")
    args_schema = None
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        rows = _store.collect_dropped(sid)
        if not rows:
            return ToolResult(content="No dropped turns; the context is "
                                      "fully active.")
        lines = [f"  seq {seq:>5}  {role:<11} {prev!r}"
                 for (eid, seq, role, prev) in rows]
        return ToolResult(
            content=f"{len(rows)} dropped turn(s) (recoverable):\n"
                    + "\n".join(lines))


class DeleteTurnsArgs(BaseModel):
    seqs: list[int] = Field(
        description="Spine seq positions (from context_manifest) of turns to "
                    "HARD-DELETE from the database. Each removes its WHOLE turn "
                    "group, UNRECOVERABLE. Pass the seq of any row in a turn.")
    reason: str = Field(
        description="Why these turns are being deleted (e.g. 'loaded only to "
                    "test tool triggering, throwaway'). Stored as append-only "
                    "provenance — required, this is a destructive act.")


@registry.register
class DeleteTurnsTool(Tool):
    """patch332 (L3, §0.1 carve-out): hard-delete whole turns from the DB,
    UNRECOVERABLE. The ONE sanctioned destructive op — guarded three ways:
    (1) USER opt-in per session (options.allow_agent_delete) — the trigger the
    user pulls; off by default. (2) requires_confirmation — each call still
    prompts. (3) the store's _delete_eligible gate — never a referenced seq,
    whole turns only. NOT a WRITE_TOOL: it is a context op, and a read-authority
    skill (context-cleanup) must be able to call it once the user has armed it.
    Acts ONLY on explicit seqs — never auto-triggered off staleness (§4.5)."""
    name = "delete_turns"
    description = ("Permanently delete chat turns from the database "
                   "(UNRECOVERABLE, unlike drop_turns). Use ONLY for content "
                   "the user has explicitly judged throwaway (e.g. a file "
                   "loaded just to test a tool). Requires the user to have "
                   "enabled agent deletion for this session; each call is also "
                   "user-confirmed. Pass seqs + a reason (stored as provenance).")
    args_schema = DeleteTurnsArgs
    execution_mode = "sequential"
    requires_confirmation = True

    def confirmation_message(self, args):
        seqs = args.get("seqs") if isinstance(args, dict) else getattr(args, "seqs", [])
        reason = args.get("reason") if isinstance(args, dict) else getattr(args, "reason", "")
        return (f"PERMANENTLY delete {len(seqs or [])} turn group(s) from the DB "
                f"(UNRECOVERABLE)? Reason: {reason!r}")

    def execute(self, args, context):
        from agentkern import session_store as _store
        from agentkern import store_cleanup as _clean
        sid = context.get("session_id", "nosession")
        # GATE 1: user session opt-in (the trigger the user pulls)
        allow = (context.get("options", {}) or {}).get("allow_agent_delete", False)
        if not allow:
            return ToolResult(
                content="Blocked: agent hard-delete is OFF for this session. "
                        "The user must enable 'allow agent delete' to permit it. "
                        "Use drop_turns (recoverable) instead.", is_error=True)
        seqs = list(args.seqs or [])
        reason = (args.reason or "").strip()
        if not seqs:
            return ToolResult(content="No seqs provided.", is_error=True)
        if not reason:
            return ToolResult(content="A reason is required for deletion.", is_error=True)
        c = _store.connect()
        try:
            seq_to_eid = {}
            for s in seqs:
                row = c.execute(
                    "SELECT t.event_id FROM chat_turns t JOIN events e "
                    "ON e.id=t.event_id WHERE e.session_id=? AND e.seq=?",
                    (sid, s)).fetchone()
                if row:
                    seq_to_eid[s] = row[0]
        finally:
            c.close()
        bad = [s for s in seqs if s not in seq_to_eid]
        if bad:
            return ToolResult(
                content="Unknown seq(s): " + str(bad)
                        + ". Call context_manifest for valid seqs.", is_error=True)
        deleted_groups, total_rows, blocked = 0, 0, []
        for s in sorted(seq_to_eid):
            n, why = _clean.delete_turns_with_log(seq_to_eid[s], sid, reason)
            if why:
                blocked.append(f"seq {s}: {why}")
            elif n:
                deleted_groups += 1
                total_rows += n
        context["_evict_refresh"] = True
        msg = (f"Permanently deleted {deleted_groups} turn group(s) "
               f"({total_rows} row(s)). Reason logged: {reason!r}.")
        if blocked:
            msg += " BLOCKED (referenced, not deleted): " + "; ".join(blocked)
        return ToolResult(content=msg,
                          details=f"deleted_groups={deleted_groups} rows={total_rows} "
                                  f"blocked={len(blocked)}")


@registry.register
class ContextManifestTool(Tool):
    """patch330 (A5 read side): the agent's view of context_manifest — one cheap
    read returning every context item with the metadata to decide a cleanup
    (seq, status, tokens, is_duplicate_of, staleness_score, preview). Pure read,
    NOT a WRITE_TOOL. is_duplicate_of is the deterministic exact-match signal to
    act on directly; staleness_score RANKS candidates only (never a trigger).
    Pair with drop_turns (pass the seqs) / collect_dropped (review the dropped pile)."""
    name = "context_manifest"
    description = ("List every item currently in the chat context with per-item "
                   "metadata for cleanup decisions: seq, role, status, tokens, "
                   "in_assembler (counts toward the live context?), "
                   "is_duplicate_of (exact duplicate's seq, deterministic — drop "
                   "the higher-seq dup directly), staleness_score (0..1 soft RANK "
                   "only), and a short preview. Call this first to find redundant "
                   "or stale turns, then drop_turns(seqs=...) to reclaim tokens.")
    args_schema = None
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        items = _store.context_manifest(sid)
        if not items:
            return ToolResult(content="Context manifest empty.")
        turns, summaries = [], []
        for it in items:
            if it.get("kind") == "turn":
                turns.append({
                    "seq": it.get("seq"), "role": it.get("role"),
                    "status": it.get("status"), "in_context": it.get("in_context"),
                    "in_assembler": it.get("in_assembler"), "tokens": it.get("tokens"),
                    "is_duplicate_of": it.get("is_duplicate_of"),
                    "staleness_score": it.get("staleness_score"),
                    "skill_span": it.get("skill_span"),
                    "preview": it.get("preview"),
                })
            elif it.get("kind") == "summary":
                summaries.append({
                    "seq": it.get("seq"), "level": it.get("level"),
                    "covers": [it.get("covers_from_seq"), it.get("covers_to_seq")],
                    "in_assembler": it.get("in_assembler"), "tokens": it.get("tokens"),
                })
        import json as _j
        active = sum(t["tokens"] or 0 for t in turns if t["in_assembler"])
        dups = [t["seq"] for t in turns if t["is_duplicate_of"] is not None]
        payload = {
            "active_token_total": active,
            "duplicate_seqs": dups,
            "turns": turns,
            "summaries": summaries,
        }
        return ToolResult(
            content=json.dumps(payload, indent=2),
            details=f"turns={len(turns)} summaries={len(summaries)} dups={len(dups)} active_tok={active}")


class ProtectPathsArgs(BaseModel):
    pattern: str = Field(description="Relative path or gitignore-LITE pattern to protect (no negation).")
    reason: str = Field(description="Why this path must never enter context (one line).")


@registry.register
class ProtectPathsTool(Tool):
    """patch448 (G2-4): ONE-WAY append to .craftwerk/ignore - the agent may
    TIGHTEN the deny-list, never loosen it. No removal tool exists (enforcement
    by absence, ROADMAP s8 G2-4); the file itself is POLICY-BEARING (G1-denied
    to every generic write tool). Deliberately NOT in WRITE_TOOLS: tightening
    is safe in any mode, including read-authority spans."""
    name = "protect_paths"
    description = ("Protect a path from ever being read into context: appends "
                   "pattern + reason to the project deny-list (.craftwerk/ignore). "
                   "ONE-WAY - there is no tool to remove a protection; only the "
                   "human can loosen. No negation patterns.")
    args_schema = ProtectPathsArgs

    def execute(self, args, context):
        pat = (args.pattern or "").strip()
        reason = (args.reason or "").strip().replace("\n", " ")
        if not pat:
            return ToolResult(content="protect_paths: empty pattern.", is_error=True)
        if pat.startswith("!"):
            return ToolResult(content="protect_paths: negation is unsupported "
                              "by design (G2-1) - protections only ADD.", is_error=True)
        if not reason:
            return ToolResult(content="protect_paths: a reason is required.", is_error=True)
        root = Path(context.get("project_root")
                    or (context.get("options", {}) or {}).get("project_root") or ".")
        from agentkern.config import dc_dir as _dc665
        ig = _dc665(root) / "ignore"
        ig.parent.mkdir(parents=True, exist_ok=True)
        existing = ig.read_text().splitlines() if ig.exists() else []
        if any(l.split("#")[0].strip() == pat for l in existing):
            return ToolResult(content=f"protect_paths: '{pat}' already protected.")
        with ig.open("a") as f:
            f.write(f"{pat}  # {reason} (agent, patch448 tool)\n")
        return ToolResult(
            content=f"Protected '{pat}' ({reason}). One-way: removal is human-only.",
            details=f"deny-list now {len(existing) + 1} lines")


@registry.register
class SubAgentTool(Tool):
    """H5 sub-agent: child AgentLoop in a SUBPROCESS (same isolation reason as
    683). Jail inherited via env-passed options; NO grandchildren (child gets
    exclude_tools={run_scenario, sub_agent}); hard turn budget + timeout; only
    output = the child's final message, returned through THIS (parent) gate.
    Child DB is tmp - it never writes the parent store; parent decides any
    save_finding.
    """
    name = "sub_agent"
    description = ("Delegate a bounded task to a disposable child agent (live model, "
                   "isolated temp store, jail inherited, no nesting). Returns the "
                   "child's final answer as a finding-shaped text. budget_turns "
                   "caps tool calls (default 10); hard timeout 300s.")

    class Args(BaseModel):
        task: str
        budget_turns: int = 10

    args_schema = Args

    def execute(self, args, context):
        import subprocess, os, json as _j, sys as _sys
        import time as _t763
        _start763 = _t763.monotonic()
        _root = context.get("project_root") or (context.get("options", {}) or {}).get("project_root") or "."
        _popts = (context.get("options", {}) or {})
        _child_opts = {
            "tool_call_limit": max(1, min(int(args.budget_turns), 25)),
            "sandbox_jail": _popts.get("sandbox_jail", True),
            "jail_roots": _popts.get("jail_roots"),
            "exclude_tools": ["run_scenario", "sub_agent"],
            "project_root": str(_root),  # patch689: child works the REAL tree
        }
        env = {**os.environ, "PYTHONPATH": "src",
               "HARNESS_CHILD_OPTS": _j.dumps(_child_opts)}
        try:
            proc = subprocess.run(
                [_sys.executable, "-m", "agentkern.harness.cli",
                 "--task", args.task, "--live"],
                capture_output=True, text=True, timeout=300, cwd=str(_root), env=env)
        except subprocess.TimeoutExpired:
            return ToolResult(content="Error: sub-agent timed out (300s budget).", is_error=True)
        out = (proc.stdout or "").strip()
        if proc.returncode != 0:
            tail = (proc.stderr or "")[-800:]
            return ToolResult(content=f"sub-agent FAILED (rc={proc.returncode}):\n{out[-2000:]}\n[stderr]\n{tail}", is_error=True)
        if len(out) > 6000:
            out = out[:6000] + "\n...[truncated]"
        _dt = _t763.monotonic() - _start763
        # patch763: contention meter — parent llama server was blocked this long (587 KV-thrash)
        return ToolResult(content=f"SUB-AGENT FINDING (wall {_dt:.1f}s, budget {_child_opts['tool_call_limit']} turns — parent server blocked + KV prefix likely thrashed):\n{out}")


@registry.register
class RunScenarioTool(Tool):
    """H5: run a harness scenario headless in a SUBPROCESS (HarnessRun
    monkeypatches db_path/stream_llama module-globals - never in-process
    inside a live parent loop). Read-only: tmp-DB + tmp project, real store
    untouched. Scenario path jail-checked via check_read (READ_TOOLS set).
    """
    name = "run_scenario"
    description = ("Run a headless harness scenario file (JSON: name/prompt/script/expect) "
                   "and return graded per-expectation verdicts. Path is relative to the "
                   "project root. Runs isolated (temp DB, stubbed LLM); the real store is "
                   "never touched. Hard timeout 120s.")

    class Args(BaseModel):
        path: str

    args_schema = Args

    def execute(self, args, context):
        import subprocess, sys as _sys
        _root = context.get("project_root") or (context.get("options", {}) or {}).get("project_root") or "."
        _p = Path(args.path)
        _abs = _p if _p.is_absolute() else Path(_root) / _p
        if not _abs.exists():
            return ToolResult(content=f"Error: scenario file not found: {args.path}", is_error=True)
        try:
            proc = subprocess.run(
                [_sys.executable, "-m", "agentkern.harness.cli", str(_abs)],
                capture_output=True, text=True, timeout=120,
                cwd=str(_root), env={**__import__("os").environ, "PYTHONPATH": "src"})
        except subprocess.TimeoutExpired:
            return ToolResult(content="Error: scenario timed out (120s budget).", is_error=True)
        out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
        if len(out) > 6000:
            out = out[:6000] + "\n...[truncated]"
        fails = proc.returncode
        verdict = "ALL GREEN" if fails == 0 else f"{fails} expectation(s) FAILED"
        return ToolResult(content=f"scenario verdict: {verdict}\n{out}",
                          is_error=(fails != 0 and proc.returncode >= 2))


@registry.register
class SnapshotListTool(Tool):
    """patch348 (B1): list the session's snapshots — labeled recovery points
    (a chat-seq ceiling + a git sha). Pure read, NOT a WRITE_TOOL. Use before a
    destructive cleanup/delete so a restore target exists."""
    name = "list_snapshots"
    description = ("List saved snapshots for this session: each a recovery point "
                   "(name, chat_until_seq, fs_sha, when). Read-only. Use to find a "
                   "restore target before a risky cleanup.")
    args_schema = None
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        snaps = _store.list_snapshots(sid)
        if not snaps:
            return ToolResult(content="No snapshots.")
        import json as _j
        payload = [{"event_id": s["event_id"], "name": s["name"],
                    "chat_until_seq": s["chat_until_seq"],
                    "fs_sha": (s["fs_sha"] or "")[:8], "ts": s["ts"]}
                   for s in snaps]
        return ToolResult(content=_j.dumps(payload, indent=2),
                          details=f"snapshots={len(snaps)}")


# ── patch190: skill execution as a governed, bracketed span ──────────────────
class UseSkillArgs(BaseModel):
    name: str = Field(..., description="The skill name from the Available skills catalog to begin operating under.")


@registry.register
class UseSkillTool(Tool):
    name = "use_skill"
    description = (
        "Begin operating under a named skill (a reusable procedural recipe). "
        "Loads the skill's full body and returns it — read it and follow it. The "
        "skill stays ACTIVE (governing your permissions and shown in the Workshop "
        "skill panel) until you call end_skill. A skill whose write_authority is "
        "'read' BLOCKS all write/shell tools while active — honor that. Each skill "
        "defines its own stop-condition in its body; call end_skill when that "
        "condition is met. ALWAYS call use_skill when asked to start or use a "
        "skill, even if you believe it is already active — your belief about "
        "active state from prior conversation is NOT authoritative; only the "
        "tool call activates a skill and opens its span. Prefer use_skill over "
        "reading a skill file directly: it "
        "is what makes the skill's permissions and activity tracking take effect."
    )
    args_schema = UseSkillArgs
    execution_mode = "sequential"  # mutates context['active_skill']; must not race.

    def execute(self, args, context):
        from agentkern import session_store as _store
        from agentkern.skills import discover_skills
        sid = context.get("session_id", "nosession")
        proj = context.get("project")
        proot = getattr(proj, "project_root", None) if proj else None
        try:
            skills = discover_skills(Path(proot) if proot else None)
        except Exception as e:
            return ToolResult(content=f"use_skill: catalog load failed: {e}",
                              is_error=True)
        skill = next((s for s in skills if s.name == args.name), None)
        if skill is None:
            names = ", ".join(s.name for s in skills) or "(none)"
            return ToolResult(
                content=f"use_skill: no skill named '{args.name}'. Available: {names}",
                is_error=True)
        try:
            body = Path(skill.path).read_text(encoding="utf-8")
        except Exception as e:
            return ToolResult(content=f"use_skill: body unreadable: {e}",
                              is_error=True)
        context["active_skill"] = skill
        try:
            from agentkern import debug as _dbg
            _dbg.log("skill", f"use_skill '{skill.name}' "
                     f"(write_authority={getattr(skill, 'write_authority', 'read')}) "
                     f"sid={sid}")
        except Exception:
            pass
        try:
            c = _store.connect()
            try:
                _seid, _ = _store.append_event(c, "session", "skill_start", sid)
                _store.record_skill_start(
                    c, _seid, skill.name,
                    getattr(skill, "write_authority", "read"),
                    getattr(skill, "relative_path", None))
                c.commit()
            finally:
                c.close()
        except Exception:
            pass  # span event is best-effort; activation already took effect.
        _auth = f" [write_authority={skill.write_authority}]" if skill.write_authority != "read" else " [read-only]"
        _sp = getattr(skill, "script_paths", []) or []
        _scripts_note = ("\n\nRunnable project-local scripts (call via execute_bash):\n"
                         + "\n".join(f"  - {p}" for p in _sp)) if _sp else ""
        return ToolResult(
            content=f"Now operating under skill '{skill.name}'{_auth}. Follow it; "
                    f"call end_skill('{skill.name}') when its stop-condition is met."
                    + _scripts_note +
                    f"\n\n--- skill body ---\n{body}")


class EndSkillArgs(BaseModel):
    name: str = Field("", description="The active skill's name (optional; clears the active skill regardless).")


@registry.register
class EndSkillTool(Tool):
    name = "end_skill"
    description = (
        "Stop operating under the currently active skill — call this when the "
        "skill's stop-condition is met. Releases its permission governance and "
        "closes its span in the Workshop skill panel."
    )
    args_schema = EndSkillArgs
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        prev = context.get("active_skill")
        prev_name = getattr(prev, "name", None) if prev else None
        context["active_skill"] = None
        try:
            from agentkern import debug as _dbg
            _dbg.log("skill", f"end_skill prev={prev_name!r} sid={sid}")
        except Exception:
            pass
        try:
            c = _store.connect()
            try:
                _store.append_event(c, "session", "skill_end", sid)
                c.commit()
            finally:
                c.close()
        except Exception:
            pass
        if prev_name:
            return ToolResult(content=f"Ended skill '{prev_name}'. Write/shell "
                                      f"tools are no longer skill-governed.")
        return ToolResult(content="No skill was active; nothing to end.")


@registry.register
class ReadFileTool(Tool):
    name = "read_file"
    description = "Read a file from the project. Returns content. Path must be relative to project root."
    args_schema = ReadFileArgs

    def execute(self, args: ReadFileArgs, context: dict[str, Any]) -> ToolResult:
        from agentkern.file_tools import read_file
        app_config = context.get("config", {})

        from agentkern.compaction import (resolve_window as _rw911,
            window_derived_defaults as _wdd911)
        _def911 = _wdd911(_rw911(context.get("options", {}) or {},
            context.get("model_config", {}) or {}))["max_read_tokens"]
        _rt = app_config.get("max_read_tokens", _def911)  # 911: resolver default, no baked constant
        base_limit = int(_rt * 4)  # tokens -> chars at the byte-slice boundary
        is_research = context.get("options", {}).get("research_mode", False)
        max_chars = base_limit * 3 if is_research else base_limit

        # Resolve project_root from the live context. See hotfix52 —
        # never rely on file_tools.PROJECT_ROOT (frozen at import).
        project = context.get("project")
        project_root = getattr(project, "project_root", None) if project else None

        # patch520: unchanged-skip. Full-file re-read of an in-context,
        # byte-identical file returns a stub instead of re-paying the tokens.
        if (not args.force and args.line_start is None
                and args.line_end is None):
            try:
                from agentkern import store_files as _sf520
                sid520 = context.get("session_id", "nosession")
                if _sf520.disk_delta(args.path, sid520, max_chars,
                                     project_root) == "unchanged":
                    return ToolResult(content=(
                        "[UNCHANGED - '%s' is already in context and identical "
                        "on disk; not re-read. Use force=true to re-read "
                        "anyway.]" % args.path))
            except Exception:
                pass  # never block a read on the optimization path
        content, err = read_file(args.path, max_chars=max_chars, line_start=args.line_start, line_end=args.line_end, hooks=context.get("hooks"), project_root=project_root)
        # patch832: token-budget stub. Whole-file read over budget -> stub, not bytes.
        if content and not err and args.line_start is None and args.line_end is None and not args.force:
            try:
                from agentkern.tokenizer import count_text as _ct832
                _opts832 = context.get("options", {}) or {}
                _hard832 = _opts832.get("context_hard_limit") or _opts832.get("context_window") or 0
                _hard832 = int(_hard832) if _hard832 else 0
                _used832 = int(_opts832.get("_assembled_tokens", 0) or 0)
                _remain832 = (_hard832 - _used832) if (_hard832 and _used832) else _hard832
                _ftok832 = _ct832(content)
                _frac832 = float(_opts832.get("read_budget_frac", 0.6) or 0.6)
                if _remain832 > 0 and _ftok832 > _remain832 * _frac832:
                    return ToolResult(content=(
                        "[FILE TOO LARGE: '%s' is ~%d tokens; remaining budget ~%d. "
                        "NOT loaded. Recover with the task goal in mind: "
                        "search_file_content(query, file_pattern='%s') for the "
                        "specific thing, or read_file with line_start/line_end for a "
                        "range. force=true loads the whole file only if truly needed.]"
                        % (args.path, _ftok832, _remain832, args.path)))
            except Exception as _e832:
                import logging as _lg832
                _lg832.warning("[read-budget] %s", _e832)

        if err:
            return ToolResult(content=err, is_error=True)
        # patch103: inject-on-read. Prepend a FRESH prior finding (if any) so the
        # agent reuses durable knowledge instead of re-analyzing. Stale findings
        # (file edited since) are suppressed by active_finding_for_path's SHA
        # gate — it returns None — so nothing is injected for changed files.
        # Default is note + bytes: the full content is always returned below.
        try:
            from agentkern import session_store as _store103
            sid = context.get("session_id", "nosession")
            note = _store103.active_finding_for_path(args.path, sid)
            if note and note.get("body"):
                _kb = str(note.get("event_id", ""))[:8]
                _sk = note.get("skill")
                _skill_txt = (f", via skill '{_sk}'" if _sk else "")
                banner = (
                    f"[Prior finding (#{_kb}, file unchanged since it was "
                    f"recorded{_skill_txt}) — reuse this analysis instead of "
                    f"re-deriving it; the full current file follows below]:\n"
                    f"{note['body']}\n"
                    f"{'-' * 60}\n")
                return ToolResult(content=banner + content)
        except Exception as _e103:
            import logging as _lg103
            _lg103.warning("[INJECT] finding lookup failed for %s: %s",
                           args.path, _e103)
        return ToolResult(content=content)


class WriteFileArgs(BaseModel):
    path: str = Field(..., description="Path must be relative to project root.")
    content: str = Field(..., description="The full content to write to the file.")

@registry.register
class WriteFileTool(Tool):
    name = "write_file"
    description = "Write or overwrite a file. Python files are syntax-checked before saving."
    args_schema = WriteFileArgs

    def execute(self, args: WriteFileArgs, context: dict[str, Any]) -> ToolResult:
        from agentkern.file_tools import write_file
        sid = context.get("session_id", "nosession")

        # See hotfix52 — resolve project_root dynamically.
        project = context.get("project")
        project_root = getattr(project, "project_root", None) if project else None

        ok, msg = write_file(args.path, args.content, sid, hooks=context.get("hooks"), project_root=project_root, dry_run=context.get("dry_run", False))
        if context.get("dry_run"):
            return ToolResult(content="dry_run_ok" if ok else msg, details=msg if ok else None, is_error=not ok)
        return ToolResult(content=msg, is_error=not ok)


class SearchFileContentArgs(BaseModel):
    query: str = Field(..., description="The text or regex to search for.")
    directory: str = Field("", description="Relative directory path to restrict the search.")
    file_pattern: str = Field("", description="Filename pattern to filter (e.g., '*.json' or '*.py').")
    use_regex: bool = Field(False, description="If true, treats query as a regular expression.")

@registry.register
class SearchFileContentTool(Tool):
    name = "search_file_content"
    description = "Search for a specific text string or regex pattern inside the contents of files (like grep). Returns snippets."
    args_schema = SearchFileContentArgs

    def execute(self, args: SearchFileContentArgs, context: dict[str, Any]) -> ToolResult:
        import re as _re
        import fnmatch as _fnmatch
        from pathlib import Path as _P

        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer context missing.", is_error=True)

        # hotfix53: refresh the project context's file cache so files
        # dropped into the project after launch are searchable. The TTL
        # guard means parallel tool batches share a single scan.
        if hasattr(tree_view, "_refresh_file_cache_if_stale"):
            tree_view._refresh_file_cache_if_stale()

        if not args.query:
            return ToolResult(content="Error: query is empty.", is_error=True)

        if args.use_regex:
            try: comp_query = _re.compile(args.query)
            except Exception as e: return ToolResult(content=f"Regex error: {e}", is_error=True)
        else:
            comp_query = args.query.lower()

        matches = []
        root_p = _P(".").resolve()
        # patch424: G2 deny-list filter inside the walk (the 423 hole: an
        # allowed-dir search still descended into ignored files).
        _opts0 = (context.get("options", {}) or {})
        _ign = ()
        if _opts0.get("sandbox_jail"):
            from agentkern import sandbox_policy as _sp0
            _ign = _sp0.load_ignore_patterns(str(root_p))

        for rel_path in tree_view.file_cache:
            p_str = rel_path.as_posix()
            norm_dir = args.directory.replace("\\", "/") if args.directory else ""

            if norm_dir and not p_str.startswith(norm_dir): continue
            if args.file_pattern and not _fnmatch.fnmatch(rel_path.name, args.file_pattern): continue

            full_path = root_p / rel_path
            if _ign and not _sp0.check_read(str(full_path), str(root_p), patterns=_ign):
                continue
            if not full_path.exists() or not full_path.is_file(): continue

            try:
                text = full_path.read_text(encoding="utf-8", errors="ignore")
                found = False
                snippet = ""

                if args.use_regex:
                    m = comp_query.search(text)
                    if m:
                        found = True
                        start = max(0, m.start() - 30)
                        end = min(len(text), m.end() + 30)
                        snippet = text[start:end].replace('\n', ' ')
                else:
                    idx = text.lower().find(comp_query)
                    if idx != -1:
                        found = True
                        start = max(0, idx - 30)
                        end = min(len(text), idx + len(args.query) + 30)
                        snippet = text[start:end].replace('\n', ' ')

                if found:
                    matches.append(f"- {p_str}: ...{snippet}...")
                    if len(matches) >= 40: break
            except Exception: pass

        if matches:
            if len(matches) == 40:
                matches.append("... (results truncated at 40 matches)")
            return ToolResult(content=f"Found {len(matches)} matches for '{args.query}':\n" + "\n".join(matches))
        return ToolResult(content=f"No files found containing '{args.query}'.")


# =========================================================================
# WORKSPACE & SELECTION TOOLS
# =========================================================================

class OpenInWorkspaceArgs(BaseModel):
    path: str = Field(..., description="File path relative to project root.")

@registry.register
class OpenInWorkspaceTool(Tool):
    name = "open_in_workspace"
    description = "Open a file in the Workspace editor panel so the user can view or edit it."
    args_schema = OpenInWorkspaceArgs

    def execute(self, args: OpenInWorkspaceArgs, context: dict[str, Any]) -> ToolResult:
        # See hotfix52 — resolve project_root from context, not cwd.
        project = context.get("project")
        if project is not None and hasattr(project, "project_root"):
            root = Path(project.project_root).resolve()
        else:
            import os as _os
            root = Path(_os.environ.get("CRAFTWERK_PROJECT_ROOT", ".")).resolve()  # patch135
        full = (root / args.path).resolve()
        if full.exists():
            return ToolResult(content=f"Successfully queued '{args.path}' to open in workspace.")
        return ToolResult(content=f"Error: file not found: {args.path}", is_error=True)

class SelectFilesArgs(BaseModel):
    pattern: str = Field(..., description="The regex pattern to match relative file paths.")
    action: Literal["replace", "add", "remove"] = Field("replace", description="Whether to replace, add to, or remove from selection.")

class SaveFindingArgs(BaseModel):
    path: str
    title: str
    body: str
    tags: list[str] = []


class SearchFindingsArgs(BaseModel):
    query: str = Field(..., description="FTS5 keyword query over saved findings (title + body). Non-stemming: use the word form as stored.")
    limit: int = Field(10, description="Max findings to return.")

@registry.register
class SaveFindingTool(Tool):
    name = "save_finding"
    description = ("Save a durable finding (a fact about a file's CONTENT) to the "
                   "findings store. title = short searchable handle; body = the "
                   "detail; tags = subsystem names. Use after analyzing a file, "
                   "before evicting the read.")
    args_schema = SaveFindingArgs
    def execute(self, args: "SaveFindingArgs", context: dict) -> ToolResult:
        from agentkern.store_files import save_finding as _sf
        if not args.title or not args.title.strip():
            return ToolResult(content="Error: title is empty.", is_error=True)
        if not args.body or not args.body.strip():
            return ToolResult(content="Error: body is empty.", is_error=True)
        sid = context.get("session_id")
        try:
            eid = _sf(args.path, args.title, args.body, sid,
                      tags=list(args.tags or []))
        except Exception as e:
            return ToolResult(content=f"save_finding failed: {e}", is_error=True)
        return ToolResult(content=f"Finding saved (event_id={eid}) for {args.path}; "
                                  f"searchable via search_findings.")


@registry.register
class SuggestSupersedeTool(Tool):
    name = "suggest_supersede"
    description = ("K1 reconcile: list distillate redistills that are safe to "
                   "supersede (identical source-set FACT verdicts, not already "
                   "dropped). Read-only - proposes; apply_supersede executes.")
    args_schema = None
    def execute(self, args, context: dict) -> ToolResult:
        sid = context.get("session_id", "qt_session")
        from agentkern.reconcile import reconcile_dossier, standing_dropped
        dossier = reconcile_dossier(sid)
        already = standing_dropped(sid)
        facts = [f for f in dossier["facts"] if str(f["target"]) not in already]
        n_judg = len(dossier["judgments"])
        if not facts:
            return ToolResult(content=(
                f"No supersedable redistills ({dossier['total_distillates']} "
                f"distillates; {n_judg} need agent judgment, not auto-supersede)."))
        lines = [f"{len(facts)} redistill(s) safe to supersede "
                 f"(FACT: identical source-set):"]
        for f in facts:
            lines.append(f"  eid {f['target']} (seq {f['target_seq']}) "
                         f"'{f['title']}' -> canonical eid {f['canonical']} "
                         f"[{f['reason']}]")
        if n_judg:
            lines.append(f"\n({n_judg} JUDGMENT pair(s) NOT listed - those need "
                         f"your review, never auto-supersede.)")
        lines.append("\nApply with apply_supersede(eids=[...]) - reversible.")
        return ToolResult(content="\n".join(lines))


class ApplySupersedeArgs(BaseModel):
    eids: list[str] = Field(..., description="Distillate event_ids to supersede. "
                            "Only FACT-verdict eids from suggest_supersede are "
                            "accepted; others are refused.")


@registry.register
class ApplySupersedeTool(Tool):
    name = "apply_supersede"
    description = ("K1 reconcile: supersede (drop from recall) the given distillate "
                   "redistills. Reversible overlay - never deletes. FACT-only: refuses "
                   "any eid not in the current suggest_supersede FACT set.")
    args_schema = ApplySupersedeArgs
    decision_kind = "supersede"   # K6-gated (s8.2 default: confirm)
    def execute(self, args: "ApplySupersedeArgs", context: dict) -> ToolResult:
        sid = context.get("session_id", "qt_session")
        want = {str(e) for e in (args.eids or [])}
        if not want:
            return ToolResult(content="No eids provided.", is_error=True)
        # FACT-only rail: re-derive the safe set; refuse anything outside it, so a
        # granted (autonomous) path can NEVER touch a JUDGMENT-verdict distillate.
        from agentkern.reconcile import (reconcile_dossier, standing_dropped,
                                         apply_supersede as _apply)
        dossier = reconcile_dossier(sid)
        already = standing_dropped(sid)
        safe = {str(f["target"]) for f in dossier["facts"]
                if str(f["target"]) not in already}
        refused = sorted(want - safe)
        if refused:
            return ToolResult(content=(
                f"Refused {len(refused)} eid(s) not in the FACT set "
                f"(not an identical-source-set redistill, or already dropped): "
                f"{refused}. Run suggest_supersede for the safe list."),
                is_error=True)
        done = _apply(list(want), sid)
        return ToolResult(content=(
            f"Superseded {len(done)} redistill(s): {sorted(done)}. Reversible via "
            f"restore_supersede. Dropped from recall + dedup."))


@registry.register
class SearchFindingsTool(Tool):
    name = "search_findings"
    description = "Search your saved findings by keyword (FTS5). Returns matching findings the agent has collected over time."
    args_schema = SearchFindingsArgs
    def execute(self, args: SearchFindingsArgs, context: dict[str, Any]) -> ToolResult:
        from agentkern.store_db import connect as _connect, _has_fts5 as _hf
        if not args.query or not args.query.strip():
            return ToolResult(content="Error: query is empty.", is_error=True)
        c = _connect()
        try:
            if not _hf(c):
                return ToolResult(content="Findings search unavailable (no FTS5).", is_error=True)
            rows = c.execute(
                "SELECT s.event_id, s.title, s.body, n.relates_to_paths "
                "FROM search_index s LEFT JOIN findings n ON n.event_id=s.event_id "
                "WHERE s.kind='finding' AND n.status='active' AND search_index MATCH ? "
                "LIMIT ?", (args.query, int(args.limit))).fetchall()
        except Exception as e:
            return ToolResult(content=f"Findings search error: {e}", is_error=True)
        finally:
            c.close()
        # K2(995): distillate recall branch - no findings join; honor rung-2 overlay
        try:
            from agentkern.reconcile import standing_dropped as _sd
            _dropped = _sd(context.get("session_id") or "qt_session")
        except Exception:
            _dropped = set()
        c2 = _connect()
        drows = []
        try:
            drows = c2.execute(
                "SELECT s.event_id, s.title, s.body FROM search_index s "
                "WHERE s.kind='distillate' AND search_index MATCH ? LIMIT ?",
                (args.query, int(args.limit))).fetchall()
        except Exception:
            drows = []
        finally:
            c2.close()
        drows = [r for r in drows if str(r[0]) not in _dropped]
        if not rows and not drows:
            return ToolResult(content=f"No findings matched: {args.query}")
        parts = []
        for _eid, title, body, rel in rows:
            _p = ""
            try:
                import json as _j
                _paths = _j.loads(rel or "[]")
                _p = f" ({_paths[0]})" if _paths else ""
            except Exception:
                pass
            parts.append(f"### {title}{_p}\n{body}")
        for _de, _dt, _db2 in drows:
            parts.append(f"### [distilled] {_dt}\n{_db2}")
        _n = len(rows) + len(drows)
        return ToolResult(content=f"{_n} finding(s):\n\n" + "\n\n".join(parts))

@registry.register
class SelectFilesTool(Tool):
    name = "select_files"
    description = "Select files in the File Explorer using a Python regex matched against relative file paths."
    args_schema = SelectFilesArgs

    def execute(self, args: SelectFilesArgs, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer missing.", is_error=True)

        matched = tree_view.select_files_by_pattern(args.pattern, args.action)
        count = len(matched)
        preview = "\n".join(matched[:10])
        verb = "deselected" if args.action == "remove" else "selected"

        if count:
            return ToolResult(content=f"{count} files {verb} (mode: {args.action}):\n{preview}" + ("\n..." if count > 10 else ""))
        return ToolResult(content=f"No files matched pattern: {args.pattern}")


@registry.register
class GetSelectedFilesTool(Tool):
    name = "get_selected_files"
    description = "Returns a list of all currently selected files in the File Explorer."

    def execute(self, args: BaseModel | None, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer missing.", is_error=True)

        sel = [str(p) for p in tree_view.get_selected_files()]
        if not sel:
            return ToolResult(content="No files are currently selected.")
        return ToolResult(content=f"{len(sel)} files currently selected:\n" + "\n".join(sel[:50]) + ("\n... (truncated)" if len(sel) > 50 else ""))

@registry.register
class ListContextTool(Tool):
    name = "list_context"
    description = "List all available contexts with their names and paths."

    def execute(self, args: BaseModel | None, context: dict[str, Any]) -> ToolResult:
        from agentkern.ai_client import _load_context_list
        data = _load_context_list()
        if data:
            return ToolResult(content=json.dumps(data, indent=2))
        return ToolResult(content="No presets found. Check craftwerk/user/context/ directory.")

class LoadContextArgs(BaseModel):
    name: str = Field(..., description="Preset name as returned by list_context")

@registry.register
class LoadContextTool(Tool):
    name = "load_context"
    description = "Apply a context by name, selecting its files in the explorer."
    args_schema = LoadContextArgs

    def execute(self, args: LoadContextArgs, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer missing.", is_error=True)

        result = tree_view._load_context_by_name(args.name)
        return ToolResult(content=result)

# =========================================================================
# EDITING & PATCHING TOOLS
# =========================================================================

class ApplyPatchArgs(BaseModel):
    path: str = Field(..., description="Path to the file to patch, relative to project root.")
    diff: str = Field(..., description="The unified diff to apply. Must have standard --- and +++ headers.")

@registry.register
class ApplyPatchTool(Tool):
    name = "apply_patch"
    description = "Apply a unified diff (patch) to a file. The file is backed up before patching."
    args_schema = ApplyPatchArgs

    def execute(self, args: ApplyPatchArgs, context: dict[str, Any]) -> ToolResult:
        from agentkern.file_tools import apply_patch
        sid = context.get("session_id", "nosession")

        # See hotfix52 — resolve project_root dynamically.
        project = context.get("project")
        project_root = getattr(project, "project_root", None) if project else None

        ok, msg = apply_patch(args.path, args.diff, sid, hooks=context.get("hooks"), project_root=project_root, dry_run=context.get("dry_run", False))
        if context.get("dry_run"):
            return ToolResult(content="dry_run_ok" if ok else msg, details=msg if ok else None, is_error=not ok)
        return ToolResult(content=msg, is_error=not ok)


class ReplaceRegexArgs(BaseModel):
    path: str = Field(..., description="File path relative to project root.")
    pattern: str = Field(..., description="The regex pattern to search for.")
    replacement: str = Field(..., description="The string to replace the matches with. Can use backreferences like \\1.")

@registry.register
class ReplaceRegexTool(Tool):
    name = "replace_regex"
    description = "Replace text in a file using a Python regular expression (re.sub). Useful for complex replacements."
    args_schema = ReplaceRegexArgs

    def execute(self, args: ReplaceRegexArgs, context: dict[str, Any]) -> ToolResult:
        from agentkern.file_tools import _jail, write_file
        sid = context.get("session_id", "nosession")

        # See hotfix52 — resolve project_root dynamically.
        project = context.get("project")
        project_root = getattr(project, "project_root", None) if project else None

        try:
            full = _jail(args.path, project_root=project_root)
            if not full.exists():
                return ToolResult(content=f"file not found: {args.path}", is_error=True)

            content = full.read_text(encoding="utf-8", errors="replace")
            compiled = re.compile(args.pattern)
            count = len(compiled.findall(content))

            if count == 0:
                return ToolResult(content=f"Error: regex pattern '{args.pattern}' found no matches in the file.", is_error=True)

            new_content = compiled.sub(args.replacement, content)
            if context.get("dry_run"):
                return ToolResult(content="dry_run_ok", details=(content, new_content), is_error=False)
            ok, msg = write_file(args.path, new_content, sid, hooks=context.get("hooks"), project_root=project_root)
            return ToolResult(content=f"Replaced {count} matches successfully using regex. {msg}", live_diff=(content, new_content), is_error=not ok)
        except Exception as e:
            return ToolResult(content=f"Error replacing via regex: {e}", is_error=True)


class ReplaceTextArgs(BaseModel):
    path: str = Field(..., description="File path relative to project root.")
    old_text: str = Field(..., description="Exact text to replace.")
    new_text: str = Field(..., description="New text to insert.")
    occurrence: int = Field(0, description="Which occurrence to replace: 0 for all (default), 1 for first, -1 for last.")

@registry.register
class ReplaceTextTool(Tool):
    name = "replace_text"
    description = "Replace an exact text string in a file."
    args_schema = ReplaceTextArgs

    def execute(self, args: ReplaceTextArgs, context: dict[str, Any]) -> ToolResult:
        from agentkern.file_tools import _jail, write_file
        sid = context.get("session_id", "nosession")

        # See hotfix52 — resolve project_root dynamically.
        project = context.get("project")
        project_root = getattr(project, "project_root", None) if project else None

        try:
            full = _jail(args.path, project_root=project_root)
            if not full.exists():
                return ToolResult(content=f"file not found: {args.path}", is_error=True)

            content = full.read_text(encoding="utf-8", errors="replace")
            count = content.count(args.old_text)

            if count == 0:
                return ToolResult(content="Error: old_text not found in file. Make sure you matched it exactly.", is_error=True)

            if args.occurrence == 0:
                new_content = content.replace(args.old_text, args.new_text)
            elif args.occurrence == -1:
                parts = content.rsplit(args.old_text, 1)
                new_content = args.new_text.join(parts)
            elif args.occurrence > count:
                return ToolResult(content=f"Error: '{args.old_text}' only appears {count} times.", is_error=True)
            else:
                parts = content.split(args.old_text)
                before = args.old_text.join(parts[:args.occurrence])
                after = args.old_text.join(parts[args.occurrence:])
                new_content = before + args.new_text + after

            if context.get("dry_run"):
                return ToolResult(content="dry_run_ok", details=(content, new_content), is_error=False)
            ok, msg = write_file(args.path, new_content, sid, hooks=context.get("hooks"), project_root=project_root)
            occ_str = "all" if args.occurrence == 0 else ("last" if args.occurrence == -1 else str(args.occurrence))
            echo = ""
            try:
                idx = new_content.find(args.new_text) if args.new_text else -1
                if idx >= 0:
                    ln = new_content.count("\n", 0, idx)  # 0-based line of first change
                    lines = new_content.splitlines()
                    n_new = max(1, args.new_text.count("\n") + 1)
                    lo = max(0, ln - 2); hi = min(len(lines), ln + n_new + 2)
                    body = "\n".join(f"{i+1}: {lines[i]}" for i in range(lo, hi))
                    echo = ("\n--- changed region (lines " + str(lo + 1) + "-" + str(hi)
                            + ", ground truth - no re-read needed) ---\n" + body)
            except Exception:
                echo = ""
            return ToolResult(content=f"Replaced text successfully (occurrence: {occ_str}, {count} match(es)). {msg}{echo}", live_diff=(content, new_content), is_error=not ok)
        except Exception as e:
            return ToolResult(content=f"Error replacing text: {e}", is_error=True)


# =========================================================================
# ADDITIONAL EXPLORER TOOLS
# =========================================================================

class SearchFilesArgs(BaseModel):
    query: str = Field(..., description="Filename or partial path to search for.")

@registry.register
class SearchFilesTool(Tool):
    name = "search_files"
    description = "Search for files by name or path fragment. Returns matching relative paths."
    args_schema = SearchFilesArgs

    def execute(self, args: SearchFilesArgs, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer context missing.", is_error=True)

        # hotfix53: see SearchFileContentTool — same stale cache fix.
        if hasattr(tree_view, "_refresh_file_cache_if_stale"):
            tree_view._refresh_file_cache_if_stale()

        query = args.query.lower()
        matches = [str(p) for p in tree_view.file_cache if query in str(p).lower()][:40]
        if matches:
            return ToolResult(content="\n".join(matches))
        return ToolResult(content=f"no files found matching: {query}")


@registry.register
class ClearSelectionTool(Tool):
    name = "clear_selection"
    description = "Deselect all currently selected files."

    def execute(self, args: BaseModel | None, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer context missing.", is_error=True)

        tree_view.clear_selection()
        return ToolResult(content="Selection cleared successfully.")


class SaveContextArgs(BaseModel):
    name: str = Field(..., description="Preset name.")
    folder: str = Field("Workflows", description="Subfolder inside presets/ (default: Workflows)")

@registry.register
class SaveContextTool(Tool):
    name = "save_context"
    description = "Save the current file selection as a named context."
    args_schema = SaveContextArgs

    def execute(self, args: SaveContextArgs, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer context missing.", is_error=True)

        tree_view._save_context_from_llm(args.name, args.folder)
        return ToolResult(content=f"context saved: {args.name}")


class AddFilesToContextArgs(BaseModel):
    context_name: str = Field(..., description="Name of the existing preset.")
    files: list[str] = Field(default_factory=list, description="Exact relative paths to add.")
    patterns: list[str] = Field(default_factory=list, description="Regex/glob patterns to add.")

@registry.register
class AddFilesToContextTool(Tool):
    name = "add_files_to_context"
    description = "Add file paths or patterns to an existing context without overwriting it."
    args_schema = AddFilesToContextArgs

    def execute(self, args: AddFilesToContextArgs, context: dict[str, Any]) -> ToolResult:
        tree_view = context.get("tree_view")
        if not tree_view: return ToolResult(content="Error: Explorer context missing.", is_error=True)

        result = tree_view._add_files_to_context(args.context_name, args.files, args.patterns)
        return ToolResult(content=result)


# =========================================================================
# EXECUTION SANDBOX TOOL
# =========================================================================

# --- 1083: F11 interactive process tools (agentkern/proc.py layer) ---
def _proc_pressure():
    from agentkern import proc as _proc
    return f"[sessions {len(_proc.list_sessions())}/{_proc.MAX_SESSIONS}]"


class ProcStartArgs(BaseModel):
    command: str = Field(..., description="Shell command to start interactively (pty). For quick run-to-completion commands use execute_bash instead.")


@registry.register
class ProcStartTool(Tool):
    name = "proc_start"
    description = ("Start a long-running or INTERACTIVE command in a pty. Returns "
                   "proc_id + first output. Poll with proc_read; answer prompts "
                   "(y/N etc) with proc_write; stop with proc_kill. Hard cap on "
                   "concurrent sessions - kill finished ones.")
    args_schema = ProcStartArgs
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import proc as _proc
        import time as _t
        root = context.get("project_root") or "."
        try:
            s = _proc.start(args.command, cwd=root)
        except _proc.SessionCapError as e:
            return ToolResult(content=str(e), is_error=True)
        except Exception as e:
            return ToolResult(content=f"proc_start failed: {e}", is_error=True)
        _t.sleep(0.3)
        out = s.read(4096)
        return ToolResult(content=f"proc_id={s.proc_id} alive={s.alive} {_proc_pressure()}\n{out}")


class ProcReadArgs(BaseModel):
    proc_id: str = Field(..., description="Session id from proc_start")


@registry.register
class ProcReadTool(Tool):
    name = "proc_read"
    description = ("Read pending output from a proc session (budgeted; pending_bytes "
                   "in the tail tells you if another read is needed). Reports alive/exit.")
    args_schema = ProcReadArgs

    def execute(self, args, context):
        from agentkern import proc as _proc
        s = _proc.get(args.proc_id)
        if s is None:
            return ToolResult(content=f"no session {args.proc_id} {_proc_pressure()}", is_error=True)
        _opts = context.get("options", {}) or {}
        _win = int(_opts.get("n_ctx") or _opts.get("context_limit") or 32768)
        _cap_tok = max(1000, int(_win * 0.04))  # 828-837b: fraction, never baked
        out = s.read(_cap_tok * 4)
        tail = (f"\n[alive={s.alive} exit={s.exit_code} "
                f"pending_bytes={s.pending_bytes()}] {_proc_pressure()}")
        return ToolResult(content=(out or "(no output)") + tail)


class ProcWriteArgs(BaseModel):
    proc_id: str = Field(..., description="Session id from proc_start")
    text: str = Field(..., description="Text for the process stdin; include \\n to submit a line")


@registry.register
class ProcWriteTool(Tool):
    name = "proc_write"
    description = ("Write to a proc session's stdin - answer a y/N prompt, feed a "
                   "REPL. CONSEQUENTIAL: matrix-gated (proc_stdin).")
    args_schema = ProcWriteArgs
    execution_mode = "sequential"
    decision_kind = "proc_stdin"  # K6: confirm-tier default

    def confirmation_message(self, args):
        return f"Send {args.get('text', '')!r} to process {args.get('proc_id', '?')}?"

    def execute(self, args, context):
        from agentkern import proc as _proc
        import time as _t
        s = _proc.get(args.proc_id)
        if s is None:
            return ToolResult(content=f"no session {args.proc_id}", is_error=True)
        if not s.alive:
            return ToolResult(content=f"session {args.proc_id} exited ({s.exit_code}) - stdin closed", is_error=True)
        try:
            n = s.write(args.text)
        except OSError as e:
            return ToolResult(content=f"write failed: {e}", is_error=True)
        _t.sleep(0.3)
        out = s.read(4096)
        return ToolResult(content=f"wrote {n} bytes\n{out}")


class ProcKillArgs(BaseModel):
    proc_id: str = Field(..., description="Session id, or 'all' to kill every session")


@registry.register
class ProcKillTool(Tool):
    name = "proc_kill"
    description = "Terminate a proc session (SIGTERM->SIGKILL) and free its slot. proc_id='all' kills everything."
    args_schema = ProcKillArgs
    execution_mode = "sequential"

    def execute(self, args, context):
        from agentkern import proc as _proc
        if args.proc_id == "all":
            ok = _proc.reap("all")
            return ToolResult(content=f"{'killed all sessions' if ok else 'no sessions'} {_proc_pressure()}")
        s = _proc.get(args.proc_id)
        if s is None:
            return ToolResult(content=f"no session {args.proc_id} {_proc_pressure()}", is_error=True)
        code = s.kill()
        _proc.reap(args.proc_id)
        return ToolResult(content=f"killed {args.proc_id} (exit={code}) {_proc_pressure()}")


class ExecuteBashArgs(BaseModel):
    command: str = Field(
        ...,
        description=(
            "The bash command to run inside the Docker sandbox. "
            "The /workspace directory is the project root. "
            "Examples: 'python craftwerk/user/scripts/test.py', "
            "'python -m pytest tests/ -x -q', "
            "'pip list | grep torch'."
        )
    )
    timeout: int = Field(
        60,
        description="Maximum seconds to wait for the command. Default 60. Max 300."
    )
    workdir: str = Field(
        "/workspace",
        description="Working directory inside the container. Default is /workspace (project root)."
    )


@registry.register
class ExecuteBashTool(Tool):
    """
    Executes a bash command inside a disposable Docker sandbox container.

    Architecture:
        - The Dev Center runs on the HOST (never inside Docker).
        - This tool spins up a temporary container per-call.
        - The rldeck project root is mounted at /workspace (read-write).
        - The container is destroyed immediately after the command exits.
        - stdout + stderr are captured and returned to the agent.

    Docker image requirements (build once):
        The image named in SANDBOX_IMAGE must have Python, pip, and any
        project dependencies pre-installed. A minimal Dockerfile is:

            FROM python:3.11-slim
            WORKDIR /workspace
            COPY requirements.txt .
            RUN pip install -r requirements.txt
            CMD ["/bin/bash"]

        Build it with:
            docker build -t craftwerk-sandbox .

    Security model:
        - Container runs as non-root (uid 1000) by default.
        - Network is disabled (--network none) to prevent outbound calls.
        - Memory is capped at 4GB (--memory 4g).
        - The mount is read-write so the agent can write output files,
          but the host filesystem outside the project root is not exposed.
        - Each call gets a fresh container — no state leaks between calls.
    """

    name = "execute_bash"
    description = (
        "Run a bash command inside a secure Docker sandbox that has the full "
        "rldeck project mounted at /workspace. Use this to run Python scripts, "
        "execute tests, check dependencies, or validate code the agent just wrote. "
        "stdout and stderr are returned. The container is destroyed after each call. "
        "Tip: for long training runs, write output to a file and read it afterward."
    )
    args_schema = ExecuteBashArgs
    execution_mode = "sequential"   # Shell commands touching the filesystem must be serial

    # ── Configuration ──────────────────────────────────────────────────────
    # Override these via context["config"] or change the defaults here.
    SANDBOX_IMAGE   = "craftwerk-sandbox"
    MAX_OUTPUT_CHARS = 12_000   # truncate very long outputs before sending to LLM
    MAX_TIMEOUT     = 300

    def execute(self, args: ExecuteBashArgs, context: dict[str, Any]) -> "ToolResult":
        import subprocess
        import shutil

        cfg            = context.get("config", {})
        use_docker     = cfg.get("sandbox_use_docker", False)
        image          = cfg.get("sandbox_docker_image", self.SANDBOX_IMAGE)
        timeout        = min(int(args.timeout), self.MAX_TIMEOUT)

        project = context.get("project")
        if project is not None and hasattr(project, "project_root"):
            host_root = str(Path(project.project_root).resolve())
        else:
            import os as _os
            host_root = str(Path(_os.environ.get("CRAFTWERK_PROJECT_ROOT", ".")).resolve())  # patch135

        try:
            if use_docker:
                if not shutil.which("docker"):
                    return ToolResult(
                        content="Error: Docker is not installed or not in PATH.",
                        is_error=True
                    )
                daemon_check = subprocess.run(
                    ["docker", "info"], capture_output=True
                )
                if daemon_check.returncode != 0:
                    return ToolResult(
                        content=(
                            "Error: Docker daemon is not running. "
                            "Disable 'Docker Sandbox' in Settings to run directly on the host."
                        ),
                        is_error=True
                    )
                check = subprocess.run(
                    ["docker", "image", "inspect", image],
                    capture_output=True, text=True
                )
                if check.returncode != 0:
                    return ToolResult(
                        content=f"Error: Docker image '{image}' not found. Build it first with: docker build -t {image} .",
                        is_error=True
                    )
                docker_cmd = [
                    "docker", "run", "--rm",
                    "--network", "none",
                    "--memory", "4g",
                    "--cpus", "2",
                    "--user", "1000:1000",
                    "--workdir", args.workdir,
                    "-v", f"{host_root}:/workspace",
                    image,
                    "/bin/bash", "-c", args.command
                ]
                proc = subprocess.run(
                    docker_cmd,
                    capture_output=True, text=True, timeout=timeout
                )

            else:
                # Host fallback — map /workspace to project root
                workdir = args.workdir
                if workdir.startswith("/workspace"):
                    workdir = workdir.replace("/workspace", "", 1).lstrip("/")
                cwd = str(Path(host_root) / workdir) if workdir else host_root

                command = args.command
                if "/workspace/" in command:
                    command = command.replace("/workspace/", "")
                if "/workspace " in command or command.endswith("/workspace"):
                    command = command.replace("/workspace", ".")

                proc = subprocess.run(
                    ["/bin/bash", "-c", command],
                    capture_output=True, text=True,
                    timeout=timeout, cwd=cwd
                )

            stdout    = proc.stdout or ""
            stderr    = proc.stderr or ""
            exit_code = proc.returncode

            parts = []
            if stdout.strip(): parts.append(f"[stdout]\n{stdout.rstrip()}")
            if stderr.strip(): parts.append(f"[stderr]\n{stderr.rstrip()}")
            if not parts:      parts.append("(no output)")

            full_output = "\n\n".join(parts)
            truncated   = len(full_output) > self.MAX_OUTPUT_CHARS
            if truncated:
                full_output = full_output[:self.MAX_OUTPUT_CHARS]

            mode_str    = "Docker" if use_docker else "Host"
            status_line = f"[exit code: {exit_code}] [mode: {mode_str}]"
            if truncated:
                status_line += f" [truncated at {self.MAX_OUTPUT_CHARS} chars]"

            result_text = f"{status_line}\n\n{full_output}"

            try:
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("Agent Shell", f"\n--- 🤖 Agent Executed: {args.command} ---\n{status_line}\n{full_output}\n")
            except Exception:
                pass

            return ToolResult(
                content=result_text,
                is_error=exit_code != 0,
                details=result_text,
            )

        except subprocess.TimeoutExpired:
            return ToolResult(
                content=f"Error: Command timed out after {timeout}s. "
                        f"For long jobs redirect output: command > /workspace/out.log 2>&1",
                is_error=True
            )
        except Exception as e:
            return ToolResult(
                content=f"Error spawning execution environment: {e}",
                is_error=True
            )


# =========================================================================
# PROJECT PRESET TOOLS (rldeck YAML presets)
# =========================================================================

class ReadProjectPresetsArgs(BaseModel):
    folder: str = Field(
        "",
        description=(
            "Optional subfolder inside presets/ to limit the scan. "
            "E.g. 'snake' to scan presets/snake/ only. "
            "Leave empty to scan all presets/ subfolders."
        )
    )
    include_content: bool = Field(
        False,
        description=(
            "If True, returns the full YAML content of each preset file. "
            "If False (default), returns only the file list and names. "
            "Use False first to browse, True only when you need the details."
        )
    )

@registry.register
class ReadProjectPresetsTool(Tool):
    """
    Scans the rldeck project's own preset YAML files (presets/ directory).
    These are the run configuration presets — not the Dev Center file-selection
    presets. They define training hyperparameters, agent configs, game setups etc.

    Use this when the user asks about:
    - Available training configurations
    - DQN / Rainbow / PPO / MARL preset parameters
    - What run configs exist for a specific game or agent
    - Base presets and inheritance chains (_base_preset)
    """
    name = "read_project_presets"
    description = (
        "Scan the rldeck project presets/ directory for YAML run configuration "
        "files. Returns file paths and names. Set include_content=True to also "
        "return the YAML content of each file. Use this to browse training configs, "
        "agent hyperparameters, and game setups — NOT for Dev Center file-selection "
        "presets (use list_context() for those)."
    )
    args_schema = ReadProjectPresetsArgs
    execution_mode = "sequential"

    def execute(self, args: ReadProjectPresetsArgs, context: dict[str, Any]) -> ToolResult:
        import yaml as _yaml

        base = Path("presets")
        if args.folder:
            base = base / args.folder

        if not base.exists():
            return ToolResult(
                content=f"Directory not found: {base}. "
                        f"Available: {[d.name for d in Path('presets').iterdir() if d.is_dir()] if Path('presets').exists() else 'presets/ not found'}",
                is_error=True
            )

        yaml_files = sorted(base.rglob("*.yaml")) + sorted(base.rglob("*.yml"))

        if not yaml_files:
            return ToolResult(content=f"No YAML files found in {base}.")

        results = []
        errors  = []

        for f in yaml_files:
            rel = str(f.relative_to(Path(".")))
            if args.include_content:
                try:
                    content = f.read_text(encoding="utf-8")
                    # Truncate very large presets
                    if len(content) > 3000:
                        content = content[:3000] + "\n... (truncated)"
                    results.append(f"### {rel}\n```yaml\n{content}\n```")
                except Exception as e:
                    errors.append(f"{rel}: {e}")
            else:
                try:
                    data = _yaml.safe_load(f.read_text(encoding="utf-8")) or {}
                    name = data.get("name") or data.get("run_name") or f.stem
                    base_preset = data.get("_base_preset", "")
                    base_str = f" (inherits: {base_preset})" if base_preset else ""
                    results.append(f"  {rel}  —  {name}{base_str}")
                except Exception:
                    results.append(f"  {rel}")

        header = f"Found {len(yaml_files)} preset files in {base}/:\n"
        body   = "\n".join(results)
        if errors:
            body += "\n\nErrors:\n" + "\n".join(errors)

        return ToolResult(content=header + body)


# =========================================================================
# DIRECTORY LISTING (added by hotfix48)
# =========================================================================

class ListDirectoryArgs(BaseModel):
    path: str = Field(
        "",
        description=(
            "Path RELATIVE TO THE PROJECT ROOT. Always. Even if you just listed a parent directory, do NOT prepend its name again - the listing output already includes the prefix. Example: after `list_directory(\"src\")` returns `src/craftwerk`, the next call is `list_directory(\"src/craftwerk\")`, NOT `list_directory(\"src/src/craftwerk\")`. "
            "Pass NO argument or omit this field entirely to list the "
            "project root. Do not pass an empty string literal - just "
            "leave it out. Example: list_directory() lists the root; "
            "list_directory(path=\"src\") lists src/."
        )
    )
    recursive: bool = Field(False, description="If true, descend into subdirectories.")
    max_entries: int = Field(200, description="Cap on entries returned. Default 200.")

@registry.register
class ListDirectoryTool(Tool):
    """List files and folders in a directory. The right tool for 'what's
    in folder X' or 'list root files' — NOT search_files (which is for
    finding files by name fragment).

    Honors the project's excludes.txt so node_modules, __pycache__, .git
    etc. don't pollute the output.

    Project root is resolved from context['project'].project_root at
    EXECUTION time — not from a cached module-level path. This is what
    makes the tool see the project the user actually opened in the
    picker, not the cwd the IDE was launched from.
    """
    name = "list_directory"
    description = (
        "List files and folders in a directory. Use this for 'what's in folder X' "
        "or 'list root files' style questions. Returns entries marked [dir] or [file]. "
        "Honors project excludes (.git, node_modules, __pycache__, etc.). "
        "For finding files by name use search_files; for finding text inside files "
        "use search_file_content. To list the project root pass no path argument."
    )
    args_schema = ListDirectoryArgs

    def execute(self, args: ListDirectoryArgs, context: dict[str, Any]) -> ToolResult:
        from pathlib import Path as _P
        from agentkern.scanner import get_excludes, is_excluded

        # Dynamic project root — read from the live context, NOT the
        # module-level PROJECT_ROOT constant in file_tools.py (which gets
        # frozen at import time before the user picks a project).
        project = context.get("project")
        root = None
        if project is not None and hasattr(project, "project_root"):
            root = _P(project.project_root).resolve()
        if root is None:
            # Last-resort fallback. Should never trigger in normal flow.
            import os as _os
            root = _P(_os.environ.get("CRAFTWERK_PROJECT_ROOT", ".")).resolve()  # patch135

        # Defensive arg cleanup: some models pass the literal string '""'
        # (two quote chars) when they mean "no path". Strip surrounding
        # quote characters so the tool DTRT either way.
        raw_path = (args.path or "").strip()
        if len(raw_path) >= 2 and raw_path[0] == raw_path[-1] and raw_path[0] in ('"', "'"):
            raw_path = raw_path[1:-1]
        raw_path = raw_path.strip()

        target = (root / raw_path).resolve() if raw_path else root

        try:
            target.relative_to(root)
        except ValueError:
            return ToolResult(content=f"Path outside project: {raw_path!r}", is_error=True)
        if not target.exists():
            # [polish-r2] suggest a fix when the agent duplicated a segment
            suggestion = _suggest_path_fix(raw_path)
            if suggestion is not None:
                hint_target = (root / suggestion).resolve()
                try:
                    hint_target.relative_to(root)
                    if hint_target.exists() and hint_target.is_dir():
                        return ToolResult(
                            content=(
                                f"Not found: {raw_path!r}. "
                                f"Did you mean {suggestion!r}? Paths are "
                                f"project-root-relative, not relative to "
                                f"your previous listing."
                            ),
                            is_error=True,
                        )
                except ValueError:
                    pass
            return ToolResult(content=f"Not found: {raw_path!r}", is_error=True)
        if not target.is_dir():
            return ToolResult(content=f"Not a directory: {raw_path!r}", is_error=True)

        # get_excludes() reads RLDECK_PROJECT_ROOT env var. Make sure it's
        # set correctly for this call so the right excludes.txt is read.
        import os as _os
        _saved_env = _os.environ.get("CRAFTWERK_PROJECT_ROOT")
        _os.environ["CRAFTWERK_PROJECT_ROOT"] = str(root)  # patch135
        try:
            excludes = get_excludes()
        finally:
            if _saved_env is None:
                _os.environ.pop("CRAFTWERK_PROJECT_ROOT", None)
            else:
                _os.environ["CRAFTWERK_PROJECT_ROOT"] = _saved_env  # patch135

        entries = []
        if args.recursive:
            iterator = sorted(target.rglob("*"))
        else:
            iterator = sorted(target.iterdir())

        for p in iterator:
            if is_excluded(p, root, excludes):
                continue
            try:
                rel = p.relative_to(root)
            except ValueError:
                continue
            kind = "dir " if p.is_dir() else "file"
            entries.append(f"[{kind}] {rel}")
            if len(entries) >= args.max_entries:
                entries.append(f"... (truncated at {args.max_entries} entries)")
                break

        if not entries:
            label = raw_path or "project root"
            return ToolResult(content=f"(empty: {label})")

        header = f"Listing of '{raw_path or '(project root)'}' under {root}"
        if args.recursive:
            header += " (recursive)"
        header += f" — {len(entries)} entries:"
        return ToolResult(content=header + "\n" + "\n".join(entries))


class EvictContextArgs(BaseModel):
    path: str = Field(..., description="Project-relative path whose loaded bytes to evict from context.")
    finding: str = Field(..., description="The DURABLE FACT you learned about this file's CONTENT (stored in your findings). A fact, true regardless of the current task — NOT a verdict about whether the file is useful for this task.")
    rating: Literal["important", "keep_if_low", "discard"] = Field(..., description="Context-aware rating for THIS task: 'important' (keep), 'keep_if_low' (evict only under pressure), 'discard' (safe to evict now). Transient — informs you/the panel, never stored as a property of the file.")
    reason: str = Field(..., description="One line: why this rating, for the active-file panel and debugging. Transient.")
    tags: List[str] = Field(default_factory=list, description="Subsystem names this finding concerns (e.g. compaction, token-counter, persistence-spine). Queryable; not just the file path.")
    skill: str = Field("", description="The skill you used to produce this finding, if any.")


def context_status(session_id, messages=None, options=None, server_exact=None):  # 1053
    """585: ONE status algorithm - tool AND injection line call this (s6 rule).
    Pure read; never raises. window resolved from options n_ctx/context_limit."""
    try:
        from agentkern.compaction import compute_context_tokens
        from agentkern.store_cleanup import context_manifest
        used = 0
        if messages is not None:
            try:
                used = int(compute_context_tokens(messages, options=options, server_exact=server_exact))  # 1053: same number as the footer
            except Exception:
                used = 0
        window = None
        if options:
            for k in ("context_hard_limit", "context_window", "n_ctx"):  # 586: patch58 keys
                v = options.get(k) if isinstance(options, dict) else getattr(options, k, None)
                if v and int(v) > 0:
                    window = int(v); break
        whales = stale = evictable = 0
        try:
            for i in context_manifest(session_id):
                if i.get("kind") != "turn" or not i.get("in_assembler"):
                    continue
                if i.get("role") == "tool_result" and not i.get("pinned"):
                    evictable += 1
                    if (i.get("tokens") or 0) > 4000:
                        whales += 1
                    if (i.get("staleness_score") or 0) >= 0.6:
                        stale += 1
        except Exception:
            pass
        pct = round(100.0 * used / window, 1) if window and used else None
        sp = None  # 1049 server_params: host-frozen merged launch params (options seam)
        if options:
            sp = options.get("server_params") if isinstance(options, dict) else getattr(options, "server_params", None)
        ht = None  # 1098 head_tokens (stamped by the loop at the 800 hash site)
        if options:
            ht = options.get("_head_tokens") if isinstance(options, dict) else getattr(options, "_head_tokens", None)
        out = {"used_tokens": used, "window": window, "pct": pct,
               "headroom": (window - used) if window else None,
               "evictable_results": evictable, "whales_gt4k": whales,
               "stale_candidates": stale}
        if sp:
            out["server_params"] = sp
        if ht:
            out["head_tokens"] = int(ht)  # 1098
        return out
    except Exception as e:
        return {"error": str(e)}


@registry.register
class GetContextStatusTool(Tool):
    """585: the agent's own budget - cheap, bounded, through the one gate."""
    name = "get_context_status"
    description = ("Returns YOUR OWN context budget: used_tokens (as of turn "
                   "start), window, pct, headroom, evictable_results, whales_gt4k "
                   "(results >4k tok), stale_candidates, and server_params (the "
                   "live llama-server launch parameters: n_ctx, template, flags, "
                   "overrides) - call THIS for any question about the running "
                   "server's configuration. Cheap and bounded. Awareness only - "
                   "YOU decide if/when to evict, distill (save_finding) or "
                   "propose compaction; no automatic action is attached.")  # 1053
    requires_confirmation = False

    def execute(self, args, context=None):
        import json as _json
        sid = (context or {}).get("chat_session_id") or "qt_session"
        msgs = (context or {}).get("_loop_messages")
        if msgs is None:  # 586: self-serve - the gate passes no live message list
            try:
                from agentkern.session_store import load_active_context
                msgs = load_active_context(sid)
            except Exception:
                msgs = None
        opts = (context or {}).get("options")
        _se = (context or {}).get("_server_exact_tokens")  # 1053: host/loop-threaded
        return ToolResult(content=_json.dumps(context_status(sid, msgs, opts, server_exact=_se), indent=1))


class DeferCompactionArgs(BaseModel):
    reason: str = Field(..., description="One line: why defer the fold now (e.g. 'mid-investigation, 40% headroom').")


@registry.register
class DeferCompactionTool(Tool):
    """879 A4.2: the agent's ACTIVE consult - seeing ## CONTEXT pressure at the
    soft trigger, it may DEFER the next fold with a reason. One-shot; consumed
    at the honor path (ai_client 845). BOUNDED: the 831 pre-send guard overrules
    near the cliff (agency in the band, guard wins). The decision is VISIBLE -
    returned here AND (at the honor path) emitted as compaction_status."""
    name = "defer_compaction"
    description = ("DEFER the next automatic compaction/fold by one trigger, "
                   "with a REASON (e.g. 'mid-investigation, 40% headroom'). Use "
                   "when the soft trigger would fold context you still need. "
                   "BOUNDED: near the hard ceiling the pre-send guard folds "
                   "anyway. One-shot - re-call each time to keep deferring. "
                   "Your reason is surfaced to the human.")
    requires_confirmation = False
    args_schema = DeferCompactionArgs

    def execute(self, args, context):
        reason = (getattr(args, "reason", "") or "").strip()
        if not reason:
            return ToolResult(content="defer_compaction: a reason is required.",
                              is_error=True)
        opts = context.get("options")
        if opts is None:
            opts = context["options"] = {}
        opts["defer_compaction"] = True
        opts["defer_reason"] = reason
        return ToolResult(
            content=f"Deferred the next compaction: {reason}. (One-shot; the "
                    f"pre-send guard still folds near the hard ceiling.)",
            details=reason)


class KeepResultArgs(BaseModel):
    tool_call_id: str = Field(..., description="The tool_call_id of the result to keep (the DOM container id / tcid from the context manifest).")
    reason: str = Field(..., description="One line: why this result must survive the auto-evict (e.g. 'still comparing against this file').")


@registry.register
class KeepResultTool(Tool):
    """880 A4.2: the agent's veto over an auto-evict. The reflex caps
    (582/583/828) evict oversized/read-only results at turn-end with no consult;
    pinning exempts a result from every sweep (they skip pinned). One consult
    surface, TWO decision points (defer_compaction = the fold; keep_result = the
    evict). Reversible - a later unpin re-arms the cap. Decision VISIBLE here."""
    name = "keep_result"
    description = ("PIN a tool result so the automatic eviction sweeps do NOT "
                   "evict it at turn-end, with a REASON. Use when a big read-only "
                   "result would be auto-evicted but you still need its bytes "
                   "live (e.g. mid-comparison). Reversible. Your reason is "
                   "surfaced to the human.")
    requires_confirmation = False
    args_schema = KeepResultArgs

    def execute(self, args, context):
        from agentkern.store_files import live_tool_result_ids, set_pinned
        tcid = (getattr(args, "tool_call_id", "") or "").strip()
        reason = (getattr(args, "reason", "") or "").strip()
        if not tcid:
            return ToolResult(content="keep_result: a tool_call_id is required.",
                              is_error=True)
        if not reason:
            return ToolResult(content="keep_result: a reason is required.",
                              is_error=True)
        sid = (context.get("chat_session_id")
               or context.get("session_id") or "nosession")
        try:
            eids = live_tool_result_ids(sid, [tcid])
        except Exception as e:
            return ToolResult(content=f"keep_result: lookup failed: {e}",
                              is_error=True)
        if not eids:
            return ToolResult(
                content=f"keep_result: no live tool_result found for '{tcid}'.",
                is_error=True)
        try:
            n = set_pinned(eids, sid, pinned=True)
        except Exception as e:
            return ToolResult(content=f"keep_result: pin failed: {e}",
                              is_error=True)
        context["_pending_keep"] = {"tcid": tcid, "reason": reason, "count": n}
        return ToolResult(
            content=f"Pinned {n} result ({tcid}) - exempt from auto-evict: "
                    f"{reason}. (Reversible; unpin to re-arm the cap.)",
            details=reason)


@registry.register
class CleanupDuplicatesTool(Tool):
    """Evict every turn flagged is_duplicate_of an earlier identical turn. The
    earlier canonical copy stays in context; only the redundant later copies are
    evicted (reversible overlay, one gate). Pinned + already-evicted/folded turns
    are skipped. Ported from rldeck (RLDECK_LEARNINGS s5)."""
    name = "cleanup_duplicates"
    description = (
        "Evict every turn that is an EXACT duplicate of an earlier turn "
        "(is_duplicate_of in the context manifest). Reversible; never touches "
        "pinned or already-evicted turns; the earlier canonical copy of each "
        "duplicate stays in context. Reclaims tokens lost to repeated reads or "
        "tool results. Call context_manifest first if you want to preview which."
    )
    args_schema = None
    execution_mode = "sequential"  # mutates context state; must not race.

    def execute(self, args, context):
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        try:
            rows = _store.context_manifest(sid)
        except Exception as e:
            return ToolResult(content=f"cleanup_duplicates: manifest read failed: {e}",
                              is_error=True)
        # live (in_context==1), flagged, unpinned turns only - folded/evicted skipped.
        dups = [r["event_id"] for r in rows
                if r.get("kind") == "turn"
                and r.get("is_duplicate_of") is not None
                and r.get("in_context") == 1
                and not r.get("pinned")]
        if not dups:
            return ToolResult(content="No live duplicate turns to clean up.",
                              details="0 evicted")
        try:
            n = _store.evict_turns(dups, sid, stub="[duplicate of an earlier turn]")
        except Exception as e:
            return ToolResult(content=f"cleanup_duplicates: evict failed: {e}",
                              is_error=True)
        # same refresh flag EvictContextTool sets - rebuild the loop's message list next safe point.
        context["_evict_refresh"] = True
        return ToolResult(
            content=f"Evicted {n} duplicate turn(s); earlier canonical copies kept.",
            details=f"{n} duplicate turn(s) evicted (reversible)")


@registry.register  # 1115: was undecorated - tool invisible
class EvictContextTool(Tool):
    name = "evict_context"
    description = (
        "Reclaim the context tokens a file's bytes cost once you are DONE with "
        "them, while keeping your reasoning. Stores your FINDING (a durable fact "
        "about the file's content) in your findings and replaces the loaded "
        "bytes with a short stub. Use after analyzing a file you no longer need "
        "in full. NOTE: the reclaim takes effect on the NEXT turn's context "
        "(this turn already has the bytes); your finding + the stub persist. "
        "Do not evict a file you must still EDIT — read it fresh when needed."
    )
    args_schema = EvictContextArgs
    execution_mode = "sequential"  # mutates context state; must not race.

    def execute(self, args, context):
        import logging
        from agentkern import session_store as _store
        sid = context.get("session_id", "nosession")
        # Resolve the tool_result turns holding this path's bytes.
        try:
            tids = _store.tool_result_ids_for_path(args.path, sid)
        except Exception as e:
            return ToolResult(content=f"evict_context: lookup failed: {e}",
                              is_error=True)
        # Persist the FINDING (fact only) — rating/reason are NOT stored here.
        finding_id = None
        try:
            finding_id = _store.save_finding(
                args.path, args.path, args.finding, sid,
                skill=(args.skill or None),
                tags=list(args.tags or []))
        except Exception as e:
            logging.warning("[EVICT] save_finding failed for %s: %s",
                            args.path, e)
        # Soft refusal: 'important' + evict is a likely mistake — do it, but loudly.
        if args.rating == "important":
            logging.warning("[EVICT] rating=important but evict requested for "
                            "%s — evicting anyway; verify this was intended.",
                            args.path)
        # Transient CAR store (this session only; panel reads it; never persisted).
        try:
            car = context.setdefault("car_ratings", {})
            car[args.path] = {"rating": args.rating, "reason": args.reason,
                              "finding_id": finding_id}
        except Exception:
            pass
        if not tids:
            # Nothing in context to reclaim (already evicted/folded, or read in
            # the current unpersisted turn). Finding still saved; report honestly.
            stub = _store.render_eviction_stub(
                args.path, finding_event_id=finding_id, finding_peek=args.finding)
            return ToolResult(
                content=stub + " (no loaded bytes found in context to reclaim "
                "now; finding saved).",
                details=f"finding #{str(finding_id)[:8]}; 0 turns evicted")
        stub = _store.render_eviction_stub(
            args.path, finding_event_id=finding_id, finding_peek=args.finding)
        try:
            n = _store.evict_turns(tids, sid, stub=stub, finding_event_id=finding_id,
                                   skill=(args.skill or None),
                                   tags=list(args.tags or []))
        except Exception as e:
            return ToolResult(content=f"evict_context: evict failed: {e}",
                              is_error=True)
        # Flag the loop to rebuild its in-memory message list from the store on
        # the next safe point (the tool never touches AgentLoop.messages).
        context["_evict_refresh"] = True
        return ToolResult(
            content=stub,
            details=(f"evicted {n} turn(s) for {args.path}; "
                     f"rating={args.rating}; finding #{str(finding_id)[:8]}"))
