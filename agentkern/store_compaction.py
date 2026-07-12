"""Compaction family — the reversible compaction pyramid (L1 segment /
L2 rollup / supersession) + the assembler load_active_context. Extracted
from session_store.py (patch323). System reduction is overlay, never
mutation (§0): folds append summaries, rollup supersedes, the assembler
honors in_context/status flags. One-way dep: imports the spine primitives
back from session_store (git_tools shape, no cycle)."""
import json as _json
from agentkern.store_db import connect, next_seq, append_event, _now
from agentkern.store_db import _message_from_row, _serialize_tool_calls


def save_compaction_turn(comp_msg, covers_from_seq, covers_to_seq, session_id):
    """Persist a CompactionMessage as a chat turn (role='compaction'),
    stamping the seq range it covers into its payload. Idempotent on the
    message id. Returns the turn's seq. The summary is itself a spine event
    (stream='chat', type='compaction'), so it is durable and timeline-visible.

    The covering range lets load_active_context know which raw turns this
    summary stands in for, and lets a future expand/restore find them."""
    c = connect()
    try:
        mid = getattr(comp_msg, "id", None)
        if not mid:
            import uuid as _uuid
            mid = str(_uuid.uuid4())
        existing = c.execute(
            "SELECT 1 FROM chat_turns WHERE event_id=?", (mid,)).fetchone()
        # Build the payload the same shape _row_from_message uses for
        # compaction, plus the covering seq range (new in patch 35).
        payload = _json.dumps({
            "first_kept_entry_id": getattr(comp_msg, "first_kept_entry_id", ""),
            "read_files": getattr(comp_msg, "read_files", []),
            "modified_files": getattr(comp_msg, "modified_files", []),
            "covers_from_seq": covers_from_seq,
            "covers_to_seq": covers_to_seq,
        })
        if existing:
            # Update the range payload only; never duplicate the row.
            c.execute("UPDATE chat_turns SET content=?, tool_calls_json=? "
                      "WHERE event_id=?",
                      (getattr(comp_msg, "summary", "") or "", payload, mid))
            seq = c.execute("SELECT seq FROM events WHERE id=?",
                            (mid,)).fetchone()[0]
        else:
            seq = next_seq(c)
            c.execute(
                "INSERT INTO events(id, ts, seq, stream, type, session_id) "
                "VALUES (?,?,?,?,?,?)",
                (mid, _now(), seq, "chat", "compaction", session_id))
            c.execute(
                "INSERT INTO chat_turns(event_id, role, content, thinking, "
                "tool_calls_json, details, status, pinned, in_context) "
                "VALUES (?, 'compaction', ?, NULL, ?, NULL, 'active', 0, 1)",
                (mid, getattr(comp_msg, "summary", "") or "", payload))
        c.commit()
        return seq
    finally:
        c.close()


def save_compaction_summary(comp_msg, covers_from_seq, covers_to_seq,
                            session_id, level=1, supersedes=None):
    """patch54a: persist a summary into the `summaries` table (the proper home),
    parallel to save_compaction_turn but level-aware. Creates a spine event
    (stream='chat', type='compaction' for level 1, 'checkpoint' for level>=2)
    and a summaries row carrying the covered seq range + in_context=1.

    Idempotent on the message id. Returns the summary's seq. Sorted into the
    active context at covers_from_seq-0.5 by load_active_context, exactly like
    the old chat_turns compaction row, so the assembled shape is unchanged."""
    c = connect()
    try:
        mid = getattr(comp_msg, "id", None)
        if not mid:
            import uuid as _uuid
            mid = str(_uuid.uuid4())
        if covers_from_seq is None:
            covers_from_seq = getattr(comp_msg, "covers_from_seq", None)
        if covers_to_seq is None:
            covers_to_seq = getattr(comp_msg, "covers_to_seq", None)
        ev_type = "compaction" if level < 2 else "checkpoint"
        existing = c.execute(
            "SELECT 1 FROM summaries WHERE event_id=?", (mid,)).fetchone()
        body = getattr(comp_msg, "summary", "") or ""
        if existing:
            _sup_json = _json.dumps(list(supersedes)) if supersedes else None
            c.execute(
                "UPDATE summaries SET body=?, covers_from_seq=?, "
                "covers_to_seq=?, level=?, supersedes_json=COALESCE(?, supersedes_json) "
                "WHERE event_id=?",
                (body, covers_from_seq, covers_to_seq, level, _sup_json, mid))
            seq = c.execute("SELECT seq FROM events WHERE id=?",
                            (mid,)).fetchone()[0]
        else:
            seq = next_seq(c)
            c.execute(
                "INSERT INTO events(id, ts, seq, stream, type, session_id) "
                "VALUES (?,?,?,?,?,?)",
                (mid, _now(), seq, "chat", ev_type, session_id))
            _sup_json = _json.dumps(list(supersedes)) if supersedes else None
            c.execute(
                "INSERT INTO summaries(event_id, stream, level, "
                "covers_from_seq, covers_to_seq, body, supersedes_json, "
                "in_context) VALUES (?,?,?,?,?,?,?,1)",
                (mid, "chat", level, covers_from_seq, covers_to_seq,
                 body, _sup_json))
        c.commit()
        return seq
    finally:
        c.close()


def _summary_message_from_row(event_id, body, level,
                              covers_from_seq=None, covers_to_seq=None):
    """Rebuild a CompactionMessage carrying its covered range (patch54a-fix)."""
    from agentkern.agent_types import CompactionMessage
    return CompactionMessage(summary=body or "", id=event_id,
                             covers_from_seq=covers_from_seq,
                             covers_to_seq=covers_to_seq, level=level or 1)



def _seq807(msg, seq):
    """patch807b: additive seq attr (contract-safe); menu/inspector consumer."""
    try:
        msg.seq = seq
    except Exception:
        pass
    return msg

# --- patch1020: scrubber self-count (the 528 split detector's truth source) ---
_SPLIT_DROP_LOG = []  # seqs the 528 scrubber dropped in the last assembly


def split_drop_count(session_id):
    """Clear the log, run a REAL assembly, return (count, seqs) the 528 scrubber
    dropped - live callers with all-folded partners. s11 asserts count==0."""
    global _SPLIT_DROP_LOG
    _SPLIT_DROP_LOG = []
    load_active_context(session_id)
    dropped = [s for s in _SPLIT_DROP_LOG if s is not None]
    return len(dropped), dropped


def _assemble_active_context(session_id, include_hidden=False, max_seq=None):
    """THE assembler. Rebuild the live conversation honoring BOTH axes:
      - skip turns with status != 'active' (user hide/drop)
      - skip turns with in_context=0 (folded into a summary) UNLESS pinned
      - emit compaction summaries (which carry in_context=1) in seq order
    The result is the bounded [summary][recent raw] shape the agent loop
    expects. Used by the controller on restart; mirrors what compact_history
    produces in memory, so live and reloaded contexts agree.
    patch343: max_seq=None resolves the active restore ceiling from the
    spine (§0.1) so every read site truncates after a restore."""
    if max_seq is None:
        max_seq = active_restore_ceiling(session_id)
    c = connect()
    try:
        # Source 1: raw turns from chat_turns. patch54a: summaries no longer
        # live here, so role=='compaction' rows are legacy (pre-54a sessions)
        # and are IGNORED by the main path — a fresh session has none. (Use the
        # optional backfill script to migrate an old DB into `summaries`.)
        rows = c.execute(
            "SELECT t.event_id, t.role, t.content, t.thinking, "
            "       t.tool_calls_json, t.details, t.status, "
            "       COALESCE(t.in_context, 1), COALESCE(t.pinned, 0), e.seq, "
            "       t.evict_stub "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id = ? AND t.status IN ('active','dropped') "
            + ("AND e.seq <= ? " if max_seq is not None else "") +
            "ORDER BY e.seq ASC",
            ((session_id, max_seq) if max_seq is not None else (session_id,))).fetchall()
        # patch219: render path passes include_hidden=True to KEEP hidden turns
        # (greyed in-place); every other caller (context/tokens/LLM) omits the
        # flag and we drop hidden rows here so behaviour is byte-identical.
        _hidden_ids = set()
        if not include_hidden:
            rows = [r for r in rows if r[6] == 'active']
        else:
            _hidden_ids = {r[0] for r in rows if r[6] == 'dropped'}
        ordered = []
        attribution = {"items": {}, "scrubbed": []}  # patch1024
        for (tid, role, content, thinking, tcj, details,
             status, in_ctx, pinned, seq, evict_stub) in rows:
            if role == "compaction":
                continue  # patch54a: legacy home; summaries table is canonical
            if in_ctx == 0 and not pinned:
                continue  # folded raw turn — its summary carries the content
            if in_ctx == 2 and not pinned:
                # patch100: evicted — emit the short stub in place of the raw
                # bytes, preserving the message + tool_call_id so the
                # assistant<->tool_result pairing stays valid for the LLM API.
                _stub = evict_stub or "[evicted from context]"
                _attr1024(attribution, tid, "stub", seq)
                ordered.append((float(seq), _seq807(_message_from_row(
                    tid, role, _stub, None, tcj, details), seq)))
                continue
            _attr1024(attribution, tid, "turn", seq)
            ordered.append((float(seq), _seq807(_message_from_row(
                tid, role, content, thinking, tcj, details), seq)))

        # Source 2: summaries from the `summaries` table. Each in_context=1
        # summary sorts to covers_from_seq-0.5 so it occupies the position of
        # the region it replaces (same rule the old chat_turns path used).
        srows = c.execute(
            "SELECT s.event_id, s.body, s.level, s.covers_from_seq, "
            "       COALESCE(s.in_context, 1), e.seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat'"
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        for (sid_, body, level, cf, in_ctx, seq) in srows:
            if in_ctx == 0:
                continue  # folded-out summary (54b checkbox); skip
            sort_key = (cf - 0.5) if cf is not None else float(seq)
            _ct = c.execute(
                "SELECT covers_to_seq FROM summaries WHERE event_id=?",
                (sid_,)).fetchone()
            _ctv = _ct[0] if _ct else None
            _attr1024(attribution, sid_, "summary", seq)
            ordered.append((sort_key, _summary_message_from_row(
                sid_, body, level, covers_from_seq=cf, covers_to_seq=_ctv)))

        ordered.sort(key=lambda x: x[0])
        _msgs = [m for _, m in ordered]
        _msgs_attr = attribution  # patch1024
        # patch528: HEAL split call/result pairs. A fold can cut between an
        # assistant tool-call turn and its tool_result (results folded, call
        # left live) -> dangling calls = malformed LLM context + forever-
        # 'running' replay containers. Drop calls without an emitted result;
        # drop the turn if that leaves no calls and no content. NB: can strip
        # a legitimately in-flight call if invoked mid-stream pre-result -
        # acceptable (callers reload at quiescent points). Prevention (atomic
        # fold boundaries) is logged in ROADMAP s9.
        _res528 = {getattr(m, "tool_call_id", None) for m in _msgs}
        _healed = []
        for m in _msgs:
            tcs = getattr(m, "tool_calls", None)
            if tcs:
                kept = [tc for tc in tcs if tc.id in _res528]
                if len(kept) != len(tcs):
                    m.tool_calls = kept
                    if not kept and not (getattr(m, "content", "") or "").strip():
                        _SPLIT_DROP_LOG.append(getattr(m, "seq", None))  # patch1020
                        attribution["scrubbed"].append(getattr(m, "seq", None))  # patch1024
                        continue
            _healed.append(m)
        _msgs = _healed
        # patch530: mirror heal - a fold can also swallow the CALL and leave
        # the result (live or evicted-stub): a tool_result without its
        # assistant call is equally malformed for the LLM and invisible to
        # replay (no container ever opens). Drop orphan results symmetrically.
        _calls530 = {tc.id for m in _msgs
                     for tc in (getattr(m, "tool_calls", None) or [])}
        _msgs = [m for m in _msgs
                 if not getattr(m, "tool_call_id", None)
                 or m.tool_call_id in _calls530]
        if include_hidden:
            return _msgs, _hidden_ids
        return _msgs, attribution
    finally:
        c.close()


def context_diagnostics(session_id):
    """Return (active_total, in_context, folded) counts so the agent loop can
    log a divergence line — makes the 'Response ended prematurely' failure
    inspectable (raw turns now persist; you can see what got folded)."""
    c = connect()
    try:
        total = c.execute(
            "SELECT COUNT(*) FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.status='active'", (session_id,)).fetchone()[0]
        folded = c.execute(
            "SELECT COUNT(*) FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "AND COALESCE(t.in_context,1)=0", (session_id,)).fetchone()[0]
        return total, total - folded, folded
    finally:
        c.close()


# --- patch41b:load_folded_range ---
# --- patch322: cleanup family extracted to core/store_cleanup.py
# Re-export shims keep every caller (the _store.* handle in ai_client/
# agent_controller AND the direct name-imports at agent_controller 1679)
# byte-identical. Same pattern as the patch308 git_tools re-export.
from agentkern.store_cleanup import (
    drop_turns, _delete_eligible, delete_turns, collect_dropped, context_manifest,
)
def folded_turn_dom_ids(session_id):
    """patch234: DOM ids of every folded (in_context=0) chat_turn for the
    session: event_ids (match data-turn-id) + tool_call_ids (match a tool
    container #id). Used to detach folded turns from #chat after a fold so
    the DOM stays bounded (OOM fix). Pure read; never raises."""
    import json as _j
    out_eids, out_tcids = [], []
    c = connect()
    try:
        rows = c.execute(
            "SELECT t.event_id, t.tool_calls_json "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id = ? AND COALESCE(t.in_context, 1) = 0",
            (session_id,)).fetchall()
        for eid, tcj in rows:
            if eid:
                out_eids.append(eid)
            if tcj:
                try:
                    tcid = _j.loads(tcj).get("tool_call_id")
                    if tcid:
                        out_tcids.append(tcid)
                except Exception:
                    pass
    except Exception:
        pass
    finally:
        c.close()
    return {"event_ids": out_eids, "tool_call_ids": out_tcids}


def history_ui(session_id):
    """UI projection (rldeck upstream): raw in-context turns + standing
    summaries (full body, TITLE split) tagged kind+seq for the chat render.
    Folded raw omitted (lives behind 'show original'). Pure read, never raises."""
    from agentkern.store_db import connect
    c = connect()
    try:
        rows = c.execute(
            "SELECT t.event_id, t.role, t.content, COALESCE(t.in_context,1), "
            "       COALESCE(t.pinned,0), e.seq, t.evict_stub, "
            "       t.thinking, t.tool_calls_json, COALESCE(t.token_count,0) "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id = ? AND t.status = 'active' "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        out = []
        for (tid, role, content, in_ctx, pinned, seq, stub, thinking, tcj, tok) in rows:
            if role == "compaction":
                continue
            if in_ctx == 0 and not pinned:
                continue
            _kind = "tool" if role == "tool_result" else role
            if in_ctx == 2 and not pinned:
                content = stub or "[evicted from context]"
            _state = "folded" if in_ctx == 0 else ("evicted" if in_ctx == 2 else "live")
            _prev = (content or "")[:80]
            _entry = {"seq": float(seq), "kind": "turn",
                      "role": role, "content": content or "",
                      "event_id": tid, "pinned": bool(pinned),
                      "in_context": in_ctx, "state": _state,
                      "preview": _prev, "thinking": thinking or "",
                      "token_count": int(tok or 0)}
            if role == "assistant":
                _calls = []
                try:
                    import json as _j
                    for _d in (_j.loads(tcj or "[]") or []):
                        _calls.append({"id": _d.get("id", ""), "name": _d.get("name", ""),
                                       "args": _d.get("args", {}) or {}})
                except Exception:
                    _calls = []
                _entry["tool_calls"] = _calls
            elif role == "tool_result":
                try:
                    import json as _j
                    _p = _j.loads(tcj or "{}") or {}
                except Exception:
                    _p = {}
                _entry["tool_call_id"] = _p.get("tool_call_id", "")
                _entry["is_error"] = bool(_p.get("is_error", False))
            out.append(_entry)
        srows = c.execute(
            "SELECT s.event_id, s.body, s.level, s.covers_from_seq, "
            "       s.covers_to_seq, COALESCE(s.in_context,1), e.seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        for (sid_, body, level, cf, ct, in_ctx, seq) in srows:
            if in_ctx == 0:
                continue
            sort_key = (cf - 0.5) if cf is not None else float(seq)
            _ft = c.execute(
                "SELECT COALESCE(SUM(LENGTH(t.content)),0) "
                "FROM chat_turns t JOIN events e ON e.id = t.event_id "
                "WHERE e.session_id = ? AND e.seq BETWEEN ? AND ? "
                "AND COALESCE(t.in_context,1) = 0",
                (session_id, cf if cf is not None else -1,
                 ct if ct is not None else (1 << 62))).fetchone()[0]
            _title = None
            _b = body or ""
            _parts = _b.split("\n", 1)
            if _parts and _parts[0].strip().upper().startswith("TITLE:"):
                _title = _parts[0].split(":", 1)[1].strip()
                _b = _parts[1].lstrip("\n") if len(_parts) > 1 else ""
            out.append({"seq": sort_key, "kind": "compaction",
                        "role": "compaction", "content": _b,
                        "title": _title,
                        "covers_from_seq": cf, "covers_to_seq": ct,
                        "level": level,
                        "folded_tokens": int(_ft or 0) // 4,
                        "summary_tokens": len(_b) // 4})
        out.sort(key=lambda x: x["seq"])
        return out
    except Exception:
        return []
    finally:
        c.close()


def load_folded_range(session_id, from_seq, to_seq):
    """VISUAL-EXPAND read (§3.2): return the raw turns a compaction folded,
    for the inclusive seq range [from_seq, to_seq], as agent_types dataclasses.

    Pure read — touches no flags, costs no context tokens. These are the turns
    flagged in_context=0 by mark_out_of_context(); status is left orthogonal
    (a turn the user also hid is still part of the folded record). Returned in
    seq order so the expand area reads chronologically.

    Bounds may be None (best-effort range resolution upstream); a None bound is
    treated as open on that side. Never raises into the UI — returns [] on any
    error path the caller can render as 'nothing to expand'."""
    if from_seq is None and to_seq is None:
        return []
    c = connect()
    try:
        lo = from_seq if from_seq is not None else -1
        hi = to_seq if to_seq is not None else (1 << 62)
        rows = c.execute(
            "SELECT t.event_id, t.role, t.content, t.thinking, "
            "       t.tool_calls_json, t.details "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id = ? AND e.seq BETWEEN ? AND ? "
            "AND COALESCE(t.in_context, 1) = 0 "
            "ORDER BY e.seq ASC", (session_id, lo, hi)).fetchall()
        return [_message_from_row(r[0], r[1], r[2], r[3], r[4], r[5])
                for r in rows]
    except Exception:
        return []
    finally:
        c.close()


def active_summary_event_ids(session_id):
    """patch93: event_ids of level-1 summaries currently standing in context
    (in_context=1), seq order. Used by compaction to know which prior summaries
    a new fold absorbs (so it can union their range and supersede them)."""
    c = connect()
    try:
        rows = c.execute(
            "SELECT s.event_id, s.covers_from_seq, s.covers_to_seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "AND COALESCE(s.in_context,1) = 1 "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        return [(r[0], r[1], r[2]) for r in rows]
    except Exception:
        return []
    finally:
        c.close()


def summary_manifest(session_id):
    """patch146: cheap read-only manifest of standing (in_context=1) level-1
    summaries for the agent roll-up policy. One dict per summary:
      {index, event_id, from, to, level, tokens, peek}
    `index` is the stable position (seq order) the agent selects by; `peek` is
    the first ~120 chars of the body (NOT the full body — the point is cheap).
    `tokens` via the per-message estimator. Seq order. Never raises -> []."""
    c = connect()
    try:
        rows = c.execute(
            "SELECT s.event_id, s.body, s.covers_from_seq, s.covers_to_seq, "
            "       COALESCE(s.level,1), e.seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "AND COALESCE(s.in_context,1) = 1 AND COALESCE(s.level,1) = 1 "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        try:
            from agentkern.compaction import _heuristic_tokens  # cheap, no model
        except Exception:
            _heuristic_tokens = None
        out = []
        for idx, (eid, body, cf, ct, lvl, _seq) in enumerate(rows):
            body = body or ""
            toks = (len(body) // 4)
            peek = body[:120].replace(chr(10), " ").strip()
            out.append({"index": idx, "event_id": eid,
                        "from": cf, "to": ct, "level": int(lvl),
                        "tokens": toks, "peek": peek})
        return out
    except Exception:
        return []
    finally:
        c.close()


def rollup_summaries(event_ids, model_config, session_id, on_delta=None, on_pp=None):
    """patch146: THE synchronous Level-2 roll-up core. Summarizes the bodies of
    the given standing level-1 summaries into ONE level-2 covering their unioned
    seq range, supersedes them (in_context=0, recoverable). Append-only.

    Shared by BOTH the UI button (_L2RollupThread) and the rollup_summaries agent
    tool — one ALGORITHM, two callers. `on_delta(piece)` streams summary text if
    given (the UI thread uses it to drive the live bar). Returns a result dict
    {folded_count, covers_from_seq, covers_to_seq, summary, summary_tokens,
     level, [error]}. Never raises."""
    from agentkern.compaction import summarize_with_llm, estimate_tokens
    from agentkern.agent_types import CompactionMessage
    result = {"folded_count": 0, "level": 2, "tokens_folded": 0}
    ids = list(event_ids or [])
    if len(ids) < 2:
        result["error"] = "need >=2 level-1 summaries"
        return result
    try:
        c = connect()
        try:
            qmarks = ",".join("?" * len(ids))
            rows = c.execute(
                "SELECT s.event_id, s.body, s.covers_from_seq, "
                "       s.covers_to_seq, e.seq "
                "FROM summaries s JOIN events e ON e.id = s.event_id "
                "WHERE s.event_id IN (" + qmarks + ") "
                "AND COALESCE(s.in_context,1)=1 AND COALESCE(s.level,1)=1 "
                "ORDER BY e.seq ASC", ids).fetchall()
        finally:
            c.close()
        if len(rows) < 2:
            result["error"] = "fewer than 2 eligible level-1 summaries resolved"
            return result
        cf = min(r[2] for r in rows if r[2] is not None)
        ct = max(r[3] for r in rows if r[3] is not None)
        parts = []
        for r in rows:
            parts.append("[Summary seq " + str(r[2]) + "-" + str(r[3])
                         + "]: " + (r[1] or ""))
        text = (chr(10) + chr(10)).join(parts)
        result["tokens_folded"] = sum(len(r[1] or "") // 4 for r in rows)  # 948
        body = summarize_with_llm(model_config, text, on_delta=on_delta, on_pp=on_pp)
        eligible_ids = [r[0] for r in rows]
        cmsg = CompactionMessage(summary=body, covers_from_seq=cf,
                                 covers_to_seq=ct, level=2)
        save_compaction_summary(cmsg, cf, ct, session_id,
                                level=2, supersedes=eligible_ids)
        supersede_summaries(eligible_ids, session_id)
        stoks = None
        try:
            # 397: count the actual summary text — count_message switches on
            # role and never reads CompactionMessage.summary (gave 1 tok).
            from agentkern.tokenizer import count_text as _ct
            stoks = _ct(body, "qwen3")
        except Exception:
            try: stoks = max(1, len(body) // 4)
            except Exception: pass
        result.update({"folded_count": len(rows), "covers_from_seq": cf,
                       "covers_to_seq": ct, "summary": body,
                       "summary_tokens": stoks, "level": 2})
        return result
    except Exception as _e:
        result["error"] = str(_e)
        return result


def summaries_by_ranges(pairs, session_id):
    """patch145: resolve [(from_seq,to_seq),...] -> event_ids of standing
    (in_context=1) level-1 summaries whose covered range matches each pair.
    Level-2 roll-up maps bar data-from/data-to seqs back to event_ids here
    (no DOM id contract). Only level-1 in-context summaries are eligible.
    Returns event_ids in seq order. Never raises -> [] on error."""
    if not pairs:
        return []
    c = connect()
    try:
        rows = c.execute(
            "SELECT s.event_id, s.covers_from_seq, s.covers_to_seq, e.seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "AND COALESCE(s.in_context,1) = 1 AND COALESCE(s.level,1) = 1 "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        want = set()
        for p in pairs:
            try:
                want.add((int(p[0]), int(p[1])))
            except Exception:
                continue
        out = []
        for eid, cf, ct, _seq in rows:
            if cf is None or ct is None:
                continue
            if (int(cf), int(ct)) in want:
                out.append(eid)
        return out
    except Exception:
        return []
    finally:
        c.close()


def supersede_summaries(event_ids, session_id):
    """patch93: fold prior level-1 summaries OUT of context (in_context=0).
    Append-only-safe: the rows + their covered seq ranges survive on the spine,
    only the assembly flag changes, so load_active_context stops emitting them.
    This is what keeps level-1 FLAT (one standing summary) instead of accreting
    a new summary every fold. No-op for ids not present. Returns rows changed."""
    if not event_ids:
        return 0
    c = connect()
    try:
        n = 0
        for eid in event_ids:
            cur = c.execute(
                "UPDATE summaries SET in_context=0 WHERE event_id=?", (eid,))
            n += cur.rowcount
        c.commit()
        return n
    finally:
        c.close()


# --- patch947: B5 distill-span (L2 absorber; supersede into digest) ---
DISTILL_PROMPT = (
    "You are distilling a retired conversation segment into ONE durable "
    "knowledge-base entry. Below are the RAW turns of that segment. Produce "
    "dense FINDINGS about the project (facts, decisions, architecture, "
    "gotchas, code anchors). NEVER a transcript recap - drop who-said-what, "
    "keep what-is-true. Sectioned, <=500 words. FIRST LINE of your reply "
    "MUST be: TITLE: <a 4-8 word title for this segment>.\n\n")


def reindex_distillates(session_id="qt_session"):
    """K2(995): backfill active distillate documents into search_index
    (idempotent: skips event_ids already indexed). Returns count added."""
    from agentkern import store_db as _db
    try:
        from agentkern.compaction import split_summary_title as _sst
    except Exception:
        _sst = None
    c = _db.connect()
    added = 0
    try:
        have = {r[0] for r in c.execute(
            "SELECT event_id FROM search_index WHERE kind='distillate'").fetchall()}
        rows = c.execute(
            "SELECT d.event_id, d.path, d.body FROM documents d "
            "JOIN events e ON e.id=d.event_id "
            "WHERE d.kind='distillate' AND e.session_id=?", (session_id,)).fetchall()
        for eid, path, body in rows:
            if eid in have or not body:
                continue
            _t = (_sst(body)[0] if _sst else "") or (path or "")
            c.execute("INSERT INTO search_index(event_id, kind, title, body) "
                      "VALUES (?, 'distillate', ?, ?)", (eid, _t, body))
            added += 1
        c.commit()
    finally:
        c.close()
    return added


def distill_span(event_ids, model_config, session_id, on_delta=None, on_pp=None):
    """955: distill-from-raw. For each selected summary, load its RAW folded
    turns (load_folded_range) and distill THOSE into one distillate entry
    (documents kind='distillate'; entries coexist, nothing superseded except
    the input summaries' in_context flag). Ranges chunked to a window-derived
    budget (s16: no baked constants)."""
    result = {"distilled_count": 0}
    if not event_ids:
        result["error"] = "no summaries selected"
        return result
    from agentkern import store_db as _db
    from agentkern.compaction import serialize_conversation
    c = _db.connect()
    try:
        qmarks = ",".join("?" * len(event_ids))
        rows = c.execute(
            "SELECT s.event_id, s.covers_from_seq, s.covers_to_seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE s.event_id IN (%s) AND e.session_id = ? "
            "AND COALESCE(s.in_context,1) IN (0,1)" % qmarks,  # 961: redistill
            (*event_ids, session_id)).fetchall()
    finally:
        c.close()
    if not rows:
        result["error"] = "no matching standing summaries"
        return result
    cf = min(r[1] for r in rows if r[1] is not None)
    ct = max(r[2] for r in rows if r[2] is not None)
    raw = load_folded_range(session_id, cf, ct)
    if not raw:
        result["error"] = "no raw turns in range %s-%s" % (cf, ct)
        return result
    text = serialize_conversation(raw)
    try:  # window-derived char budget (~half the window in chars)
        _win = int((model_config or {}).get("context_window")
                   or (model_config or {}).get("n_ctx") or 96000)
    except Exception:
        _win = 96000
    _budget = _win * 2  # tokens*4 chars / 2
    if len(text) > _budget:
        text = text[:_budget] + "\n[...segment truncated to distill budget...]"
    from agentkern.compaction import summarize_with_llm
    body = summarize_with_llm(model_config, DISTILL_PROMPT + text,
                              on_delta=on_delta, on_pp=on_pp)
    if not body or body.startswith("Error during summarization:"):
        result["error"] = body or "empty distillate"
        return result
    try:
        from agentkern.compaction import split_summary_title as _sst
        _title, _rest = _sst(body)
    except Exception:
        _title, _rest = "", body
    c = _db.connect()
    try:
        eid, _seq = _db.append_event(c, stream="session", type_="distillate",
                                     session_id=session_id)
        _src = "distillate?sources=" + ",".join(r[0] for r in rows)
        c.execute("INSERT INTO documents(event_id, kind, path, body) "
                  "VALUES (?,?,?,?)", (eid, "distillate", _src, body))
        # K2(995): index distillate into FTS so recall/reconcile can reach it
        try:
            from agentkern.compaction import split_summary_title as _sst2
            _dt, _ = _sst2(body)
        except Exception:
            _dt = ""
        c.execute("INSERT INTO search_index(event_id, kind, title, body) VALUES (?, 'distillate', ?, ?)", (eid, _dt or _src, body))
        c.commit()
    finally:
        c.close()
    n = supersede_summaries([r[0] for r in rows], session_id)
    result.update({"distilled_count": n, "digest_event_id": eid,
                   "tokens": len(body) // 4,
                   "ranges": [[r[1], r[2]] for r in rows],
                   "digest_title": _title,
                   "digest_body": _rest or body})
    return result


distill_to_kb = distill_span  # 1099 shim: K9 rename; remove at repo split


DIGEST_PROMPT = (
    "You maintain the PROJECT KNOWLEDGE DIGEST. Below is the current digest "
    "(may be empty) followed by conversation summaries being retired. "
    "Produce ONE updated digest: durable FINDINGS about the project (facts, "
    "decisions, architecture, gotchas). NEVER a transcript recap - drop "
    "who-said-what, keep what-is-true. Dense, sectioned, <=600 words. "
    "FIRST LINE of your reply MUST be: TITLE: <a 4-8 word title for this "
    "digest>.\n\n")


def distilled_tombstones(session_id):
    """952b/954: distilled summaries for the REPLAY tombstone paint (never
    the assembler). ALL source-stamped digests (current + superseded) - each
    tombstone carries ITS OWN digest's title/body. History renders."""
    from agentkern import store_db as _db
    try:
        from agentkern.compaction import split_summary_title as _sst
    except Exception:
        _sst = lambda b: ("", b or "")
    c = _db.connect()
    try:
        digs = c.execute(
            "SELECT d.path, d.body FROM documents d "
            "JOIN events e ON e.id = d.event_id "
            "WHERE d.kind IN ('distillate','digest','digest_superseded') "
            "AND e.session_id = ? AND d.path LIKE '%sources=%' "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        # 969: digs is seq ASC; a later digest with the same source eid
        # SUPERSEDES the earlier render (redistill). Keep newest per eid.
        by_eid = {}
        for path, body in digs:
            srcs = [s for s in path.split("sources=", 1)[1].split(",") if s]
            title, rest = _sst(body)
            for eid in srcs:
                by_eid[eid] = (title, rest or body)  # later overwrites earlier
        if not by_eid:
            return []
        eids = list(by_eid.keys())
        qmarks = ",".join("?" * len(eids))
        srows = c.execute(
            "SELECT s.event_id, s.covers_from_seq, s.covers_to_seq, "
            "COALESCE(s.level,1) FROM summaries s WHERE s.event_id IN (%s) "
            "AND COALESCE(s.in_context,1) = 0" % qmarks, eids).fetchall()
        out = []
        seen = set()
        for eid, cf, ct, lvl in srows:
            key = (cf, ct)
            if key in seen:  # 969: one bar per range, no phantom dupes
                continue
            seen.add(key)
            title, body = by_eid.get(eid, ("", ""))
            out.append({"from": cf, "to": ct, "level": lvl,
                        "title": title, "body": body})
        return out
    except Exception:
        return []
    finally:
        c.close()


# --- patch339: B1 snapshots (pointers + manifest; append-only, no copies) ---
def create_snapshot(session_id, name, chat_until_seq, fs_sha, manifest_json=""):
    """Record a labeled instant: a chat seq ceiling + a git SHA + manifest.
    Appended event on the session stream; copies nothing."""
    from agentkern import store_db as _db
    c = _db.connect()
    try:
        eid, _seq = _db.append_event(c, stream="session", type_="snapshot",
                                     session_id=session_id)
        c.execute("INSERT INTO snapshots(event_id, name, created_by, "
                  "chat_until_seq, fs_sha, manifest_json) VALUES(?,?,?,?,?,?)",
                  (eid, name, "user", chat_until_seq, fs_sha, manifest_json))
        c.commit()
        return eid
    finally:
        c.close()

def list_snapshots(session_id):
    """All snapshots for the session, newest first."""
    from agentkern import store_db as _db
    c = _db.connect()
    try:
        rows = c.execute(
            "SELECT s.event_id, s.name, s.chat_until_seq, s.fs_sha, e.seq, e.ts "
            "FROM snapshots s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? ORDER BY e.seq DESC",
            (session_id,)).fetchall()
        return [{"event_id": r[0], "name": r[1], "chat_until_seq": r[2],
                 "fs_sha": r[3], "seq": r[4], "ts": r[5]} for r in rows]
    finally:
        c.close()

def get_snapshot(event_id):
    """One snapshot row by event_id (the restore target)."""
    from agentkern import store_db as _db
    c = _db.connect()
    try:
        r = c.execute(
            "SELECT event_id, name, chat_until_seq, fs_sha, manifest_json "
            "FROM snapshots WHERE event_id = ?", (event_id,)).fetchone()
        if not r:
            return None
        return {"event_id": r[0], "name": r[1], "chat_until_seq": r[2],
                "fs_sha": r[3], "manifest_json": r[4]}
    finally:
        c.close()


def active_restore_ceiling(session_id):
    """The current chat-view ceiling for the session, or None (no restore active).
    = chat_until_seq of the snapshot targeted by the latest `restore` event.
    Append-only: a later restore supersedes by being newer. One read; every
    assembler call inherits it."""
    from agentkern import store_db as _db
    c = _db.connect()
    try:
        # patch366: honor an un-restore. The latest of {restore:* , restore_clear}
        # wins; a clear returns None (live session, no ceiling).
        r = c.execute(
            "SELECT e.type, e.seq "
            "FROM events e "
            "WHERE e.session_id = ? AND e.stream = 'session' "
            "  AND (e.type LIKE 'restore:%' OR e.type = 'restore_clear') "
            "ORDER BY e.seq DESC LIMIT 1", (session_id,)).fetchone()
        if not r or r[0] == 'restore_clear':
            return None
        snap_id = r[0][8:]  # strip 'restore:'
        s = c.execute(
            "SELECT chat_until_seq FROM snapshots WHERE event_id = ?",
            (snap_id,)).fetchone()
        return s[0] if s else None
    finally:
        c.close()

def active_restore_snapshot_id(session_id):
    """1122: event_id of the snapshot the latest restore points at, or None.
    Twin of active_restore_ceiling (same event query), returning the ID."""
    from agentkern import store_db as _db
    c = _db.connect()
    try:
        r = c.execute(
            "SELECT e.type FROM events e "
            "WHERE e.session_id = ? AND e.stream = 'session' "
            "  AND (e.type LIKE 'restore:%' OR e.type = 'restore_clear') "
            "ORDER BY e.seq DESC LIMIT 1", (session_id,)).fetchone()
        if not r or r[0] == 'restore_clear':
            return None
        return r[0][8:]
    finally:
        c.close()


def restore_snapshot(session_id, snapshot_event_id):
    """Append a `restore` event targeting a snapshot. Does NOT touch git or rewind
    the log (§0.1) — the caller drives git via restore_to_sha; this records the
    intent so the assembler truncates the chat view. Returns the restore event_id."""
    from agentkern import store_db as _db
    c = _db.connect()
    try:
        eid, _seq = _db.append_event(
            c, stream="session", type_=f"restore:{snapshot_event_id}",
            session_id=session_id)
        c.commit()
        return eid
    finally:
        c.close()


# ---- patch1024: attribution map (P5) ----
def _attr1024(attribution, event_id, kind, seq):
    attribution["items"][event_id] = {"kind": kind, "seq": int(seq) if seq is not None else -1}

def _finalize_attr1024(messages, attribution, options=None):  # 1073
    from .compaction import estimate_tokens
    by_eid = {}
    for m in messages:
        eid = getattr(m, "event_id", None) or getattr(m, "turn_id", None) or getattr(m, "id", None)
        if eid is not None:
            by_eid[eid] = by_eid.get(eid, 0) + estimate_tokens(m, options)
    kept = {}
    for eid, rec in attribution["items"].items():
        if eid in by_eid:
            rec["tokens"] = by_eid[eid]; kept[eid] = rec
    attribution["items"] = kept
    return attribution

def assemble_with_attribution(session_id, include_hidden=False, max_seq=None, options=None):  # 1073
    """(messages, attribution): {'items': {event_id:{tokens,kind,seq}}, 'scrubbed':[seqs]}."""
    msgs, attribution = _assemble_active_context(session_id, include_hidden, max_seq)
    return msgs, _finalize_attr1024(msgs, attribution, options)

def load_active_context(session_id, include_hidden=False, max_seq=None):
    """FROZEN wrapper (twin-host): messages only, byte-identical to pre-1024."""
    return _assemble_active_context(session_id, include_hidden, max_seq)[0]
