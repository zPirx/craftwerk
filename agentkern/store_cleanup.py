"""Destructive cleanup family — the §0.1 carve-out (the ONE place the
system genuinely removes rows). Extracted from session_store.py (patch322).
drop/collect mutate chat_turns.status; delete does DELETE+VACUUM gated by
_delete_eligible; context_manifest is a pure read. Every op rides the
`cleanup` debug channel (off by default) so the destructive path is the
best-instrumented code in the system. One-way dep: imports connect back
from session_store (git_tools shape, no cycle)."""
from agentkern.store_db import connect, append_event, next_seq
from agentkern import debug


def drop_turns(event_id, session_id):
    debug.log('cleanup', 'drop_turns event_id=%s session=%s' % (event_id, session_id))
    """L1 (§2.6): user-drop a whole turn. Thin wrapper over
    set_turn_status_range — reuses its whole-turn + skill-outward-snap grouping
    so a drop is byte-identical to the B1 hide. Recoverable (restore = set
    status back to 'active'). Returns (rowcount, affected_event_ids)."""
    return set_turn_status_range(event_id, "dropped", session_id)


def _delete_eligible(c, event_id, session_id):
    """§0.1 eligibility: an event_id is hard-delete-eligible ONLY if no
    surviving pointer references it. Returns (ok: bool, reason: str|None).
    Pointers checked (queried defensively even when a table is empty today):
      1. summaries.supersedes_json — a superseded L1 under a live L2 (deleting
         it would dangle undo_rollup §8-C1). NOTE supersedes_json lists
         EVENT_IDS (rollup_summaries passes eligible_ids), so compare by id.
      2. fs_commits.chat_seq — an edit attributed to this turn's seq.
      3. snapshots.chat_until_seq — a snapshot whose replay spans this seq
         (B1 unbuilt -> empty today, but correct the day it lands)."""
    import json as _j
    seq_row = c.execute("SELECT seq FROM events WHERE id=?", (event_id,)).fetchone()
    if not seq_row:
        return False, "no such event"
    seq = seq_row[0]
    # 1. summaries.supersedes_json (event_id membership)
    for (sj,) in c.execute(
            "SELECT s.supersedes_json FROM summaries s JOIN events e "
            "ON e.id=s.event_id WHERE e.session_id=? AND s.supersedes_json "
            "IS NOT NULL", (session_id,)).fetchall():
        try:
            if event_id in (_j.loads(sj) or []):
                return False, "referenced by a live summary supersedes_json"
        except Exception:
            continue
    # 2. fs_commits.chat_seq
    fc = c.execute(
        "SELECT 1 FROM fs_commits WHERE chat_seq=? LIMIT 1", (seq,)).fetchone()
    if fc:
        return False, "referenced by an fs_commit.chat_seq"
    # 3. snapshots.chat_until_seq
    try:
        sn = c.execute(
            "SELECT 1 FROM snapshots WHERE chat_until_seq>=? LIMIT 1",
            (seq,)).fetchone()
        if sn:
            return False, "spanned by a snapshot.chat_until_seq"
    except Exception:
        pass  # snapshots table absent on a very old DB — vacuously eligible
    return True, None


def delete_turns(event_id, session_id):
    """L3 (§0.1, the ONE sanctioned carve-out): HARD-delete a whole turn —
    unrecoverable. Resolves the SAME [lo,hi) whole-turn group as
    set_turn_status_range (user->next-user, snapped outward around skill
    spans), gates EVERY member through _delete_eligible, then DELETEs the
    chat_turns rows. The events spine rows are KEPT (seq stays monotonic; a
    hole in chat_turns is fine, a hole in events.seq is not — §0).

    Aborts atomically if ANY member is ineligible (never deletes half a turn).
    VACUUM runs AFTER commit on a FRESH handle — default isolation_level opens
    a deferred txn, and VACUUM cannot run inside one. Returns
    (deleted_count, reason): reason is None on success, else the block cause.

    SSD honesty (§0.1): DELETE+VACUUM shrinks the DB; it does NOT guarantee
    physical erasure (wear-levelling). Not secure-erase."""
    c = connect()
    try:
        # --- resolve the whole-turn group (mirror set_turn_status_range) ---
        row = c.execute("SELECT seq FROM events WHERE id=?", (event_id,)).fetchone()
        if not row:
            return 0, "no such event"
        start_seq = row[0]
        clicked = c.execute(
            "SELECT role FROM chat_turns WHERE event_id=?", (event_id,)).fetchone()
        if clicked and clicked[0] == "user":
            lo = start_seq
        else:
            owner = c.execute(
                "SELECT MAX(e.seq) FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='user' AND e.seq<=?",
                (session_id, start_seq)).fetchone()
            lo = owner[0] if (owner and owner[0] is not None) else start_seq
        nxt = c.execute(
            "SELECT MIN(e.seq) FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.role='user' AND e.seq>?",
            (session_id, lo)).fetchone()
        hi = nxt[0] if (nxt and nxt[0] is not None) else None
        try:
            for sp in skill_spans(session_id):
                f_ = sp.get("from_seq"); t_ = sp.get("to_seq")
                if f_ is None:
                    continue
                t_eff = t_ if t_ is not None else f_
                hi_eff = hi if hi is not None else (t_eff + 1)
                if f_ < hi_eff and t_eff >= lo:
                    lo = min(lo, f_)
                    if hi is not None:
                        hi = max(hi, t_eff + 1)
        except Exception:
            pass
        if hi is None:
            members = [r[0] for r in c.execute(
                "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND e.seq>=?", (session_id, lo)).fetchall()]
        else:
            members = [r[0] for r in c.execute(
                "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND e.seq>=? AND e.seq<?",
                (session_id, lo, hi)).fetchall()]
        if not members:
            return 0, "empty turn group"
        # --- gate EVERY member; abort whole if any is ineligible ---
        for mid in members:
            ok, why = _delete_eligible(c, mid, session_id)
            debug.log('cleanup', 'delete eligible mid=%s ok=%s why=%s' % (mid, ok, why))
            if not ok:
                return 0, f"ineligible ({mid}): {why}"
        # --- hard delete chat_turns rows; KEEP events rows (spine) ---
        n = 0
        for mid in members:
            cur = c.execute("DELETE FROM chat_turns WHERE event_id=?", (mid,))
            n += cur.rowcount
        c.commit()
    finally:
        c.close()
    # --- VACUUM on a fresh handle, AFTER the delete txn committed/closed ---
    try:
        v = connect()
        try:
            v.execute("VACUUM")
            v.commit()
        finally:
            v.close()
    except Exception:
        import traceback
        debug.log('cleanup', 'VACUUM failed (delete still durable): ' + traceback.format_exc())
    return n, None


def delete_turns_with_log(event_id, session_id, reason):
    """patch332 (L3 + provenance): delete_turns, then on success append an
    APPEND-ONLY documents(kind='delete_log') row recording {seqs, reason,
    deleted_count}. The chat_turns rows leave; the FACT of the deliberate
    deletion + its WHY persists (§2.2/§6.2 — provenance, never a verdict).
    Returns (deleted_count, reason_or_None) — same contract as delete_turns."""
    import json as _j
    n, why = delete_turns(event_id, session_id)
    if n and why is None:
        try:
            c = connect()
            try:
                eid, _seq = append_event(c, "session", "context_delete", session_id)
                c.execute(
                    "INSERT INTO documents(event_id, kind, path, body) VALUES (?,?,?,?)",
                    (eid, "delete_log", None,
                     _j.dumps({"event_id": event_id, "deleted_count": n,
                               "reason": reason})))
                c.commit()
            finally:
                c.close()
            debug.log('cleanup', 'delete_log written eid=%s reason=%r' % (event_id, reason))
        except Exception:
            import traceback
            debug.log('cleanup', 'delete_log FAILED (delete still durable): '
                      + traceback.format_exc())
    return n, why


def collect_dropped(session_id):
    debug.log('cleanup', 'collect_dropped session=%s' % session_id)
    """L2 (§2.6): list the dropped turns so the UI can gather scattered stubs
    into one collapsed container (the mirror of L2 summary roll-up). The
    container itself is a render concern blocked on per-container stable IDs
    (§8-Phase-B2); the core side just enumerates dropped event_ids in seq
    order. Recoverable (each is still status='dropped', restorable). Returns
    a list of (event_id, seq, role, preview)."""
    c = connect()
    try:
        out = []
        for (eid, role, content, seq) in c.execute(
                "SELECT t.event_id, t.role, t.content, e.seq "
                "FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.status='dropped' "
                "ORDER BY e.seq ASC", (session_id,)).fetchall():
            prev = ((content or "").strip().replace(chr(10), " "))[:60]
            out.append((eid, seq, role, prev))
        return out
    finally:
        c.close()


def list_summaries(session_id):
    """Compactions panel read (rldeck upstream): segmented summaries + folded
    token sums for a session. Pure read, never raises."""
    from agentkern.store_db import connect
    from agentkern.tokenizer import count_text
    c = connect()
    try:
        rows = c.execute(
            "SELECT s.event_id, s.level, s.covers_from_seq, s.covers_to_seq, s.body, "
            "(SELECT COALESCE(SUM(t.token_count),0) FROM chat_turns t JOIN events e2 ON e2.id=t.event_id "
            " WHERE e2.session_id=e.session_id AND e2.seq BETWEEN s.covers_from_seq AND s.covers_to_seq) AS folded_tok "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "ORDER BY s.covers_from_seq ASC", (session_id,)).fetchall()
    except Exception:
        return []
    finally:
        c.close()
    items = []
    for eid, level, cf, ct, body, folded_tok in rows:
        b = body or ""
        prev = b.strip().replace(chr(10), " ")[:160]
        items.append({
            "event_id": eid, "level": level,
            "covers_from_seq": cf, "covers_to_seq": ct,
            "preview": prev, "length": len(b),
            "summary_tokens": count_text(b), "folded_tokens": int(folded_tok or 0),
        })
    return items


def _turn_membership(event_id, status, in_ctx, pinned, seq, ceiling, attribution=None):
    """patch1022: does load_active_context COUNT this turn? ONE computation the
    manifest PROJECTS (reconcile-law). attribution=None -> the row predicate
    (byte-identical to pre-1022). P5+ passes the assembler's {event_id: tokens}
    map -> membership = presence in the map (P6 flips this line, callers unchanged)."""
    if attribution is not None:
        return event_id in attribution
    return (status == 'active') and not (
        (in_ctx == 0 and not pinned)) and (
        ceiling is None or seq <= ceiling)  # patch363


def context_manifest(session_id, options=None):  # 1073
    """patch237 (A1): THE shared manifest — one cheap read returning, per context
    item, the metadata the Token Inspector (UI) and the cleanup skill (agent) both
    consume. Pure read; NEVER raises (every row guarded, tokens degrade to an
    estimate). One token algorithm: estimate_tokens over the SAME AgentMessage the
    assembler builds via _message_from_row (chat_turns.token_count is NULL on disk).

    Each chat item: {kind:'turn', seq, event_id, role, agent_mode, status,
      in_context, pinned, in_assembler, tokens, preview, skill_span,
      is_duplicate_of, staleness_score, tool_call_id}.
    Each summary item: {kind:'summary', seq, event_id, level, covers_from_seq,
      covers_to_seq, in_context, in_assembler, tokens, preview, turns_folded,
      original_tokens, compression_ratio, folded_duplicates}.

    in_assembler = whether load_active_context would COUNT this item toward context
    (so the Inspector total reconciles to the chat counter). is_duplicate_of = exact
    (length, sha1) match to the LOWEST-seq identical body (ALGORITHM, deterministic).
    staleness_score = soft heuristic in [0,1] for RANKING candidates only — never a
    delete trigger (§2.6 algorithm-vs-heuristic split)."""
    import json as _j
    import hashlib as _hl
    items = []
    # patch363: resolve the SAME restore ceiling load_active_context enforces,
    # so in_assembler mirrors what the assembler actually emits (the §7 reconcile).
    # Lazy + session_store-first import dodges the store_compaction cycle (§9).
    try:
        from agentkern.session_store import active_restore_ceiling as _arc
        _ceiling = _arc(session_id)
    except Exception:
        _ceiling = None
    c = connect()
    try:
        try:
            from agentkern.compaction import estimate_tokens as _est
            # patch1025 (P6): the assembler's own map is the membership+token truth
            try:
                from agentkern.store_compaction import assemble_with_attribution as _awa
                _attr = _awa(session_id, options=options)[1]["items"]
            except Exception:
                _attr = None  # degrade to the 1022 predicate
        except Exception:
            _est = None

        def _toks(msg):
            if _est is None or msg is None:
                return 0
            try:
                return int(_est(msg))
            except Exception:
                return 0

        def _prev(s):
            try:
                s = (s or "").strip().replace("\n", " ")
                return s[:60]
            except Exception:
                return ""

        # ---- skill spans: map each seq into its owning span name (LIFO pairing)
        spans = []
        try:
            srows = c.execute(
                "SELECT e.seq, ev.type, ss.name "
                "FROM events e "
                "JOIN events ev ON ev.id = e.id "
                "LEFT JOIN skill_spans ss ON ss.event_id = e.id "
                "WHERE e.session_id = ? AND e.type IN ('skill_start','skill_end') "
                "ORDER BY e.seq ASC", (session_id,)).fetchall()
            _open = []
            for sq, typ, nm in srows:
                if typ == 'skill_start':
                    _open.append((sq, nm))
                elif typ == 'skill_end' and _open:
                    st_seq, st_nm = _open.pop()
                    spans.append((st_seq, sq, st_nm))
        except Exception:
            spans = []

        _active_span_ids = {sq for sq, _nm in _open}
        def _span_for(seq):
            for lo, hi, nm in spans:
                if lo <= seq <= hi:
                    return (nm, lo)
            return (None, None)

        # ---- chat turns (all non-dropped; manifest reports the flags itself)
        try:
            rows = c.execute(
                "SELECT t.event_id, t.role, t.content, t.thinking, "
                "       t.tool_calls_json, t.details, t.status, "
                "       COALESCE(t.in_context,1), COALESCE(t.pinned,0), e.seq "
                "FROM chat_turns t JOIN events e ON e.id = t.event_id "
                "WHERE e.session_id = ? AND t.role != 'compaction' "
                "ORDER BY e.seq ASC", (session_id,)).fetchall()
        except Exception:
            rows = []

        _seen = {}  # (len, sha1) -> lowest seq
        _tcid_path = {}  # patch238e2: tool_call_id -> file path, filled as we
        # pass assistant turns (which precede their tool_results in seq order).
        for r in rows:
            try:
                (tid, role, content, thinking, tcj, details,
                 status, in_ctx, pinned, seq) = r
                # tokens: build the same AgentMessage the assembler would
                # full-body cost (restore-cost; shown by the Inspector)
                try:
                    from agentkern.session_store import _message_from_row
                    full_msg = _message_from_row(tid, role, content, thinking, tcj, details)
                except Exception:
                    full_msg = None
                full_tk = _toks(full_msg)
                # tokens ACTUALLY in context: evicted turns (in_ctx==2, unpinned)
                # cost only the stub, exactly as load_active_context emits them.
                if in_ctx == 2 and not pinned:
                    _stub = None
                    try:
                        _sr = c.execute("SELECT evict_stub FROM chat_turns WHERE event_id=?", (tid,)).fetchone()
                        _stub = (_sr[0] if _sr else None) or "[evicted from context]"
                    except Exception:
                        _stub = "[evicted from context]"
                    try:
                        from agentkern.session_store import _message_from_row
                        msg = _message_from_row(tid, role, _stub, None, tcj, details)
                    except Exception:
                        msg = None
                    tk = _toks(msg)
                else:
                    tk = full_tk
                # exact-duplicate detection over the raw content body
                dup_of = None
                try:
                    body = content or ""
                    key = (len(body), _hl.sha1(body.encode("utf-8", "replace")).hexdigest())
                    if body:
                        if key in _seen:
                            dup_of = _seen[key]
                        else:
                            _seen[key] = seq
                except Exception:
                    dup_of = None
                # patch238e2: harvest this assistant turn's read/search calls
                # into the tcid->path map (guarded; never drops the turn).
                if role == "assistant" and tcj:
                    try:
                        for _tc in _j.loads(tcj):
                            if _tc.get("name") in ("read_file", "search_file_content"):
                                _a = _tc.get("args", {}) or {}
                                _p = _a.get("path") or _a.get("directory")
                                _id = _tc.get("id")
                                if _p and _id:
                                    _tcid_path[_id] = _p
                    except Exception:
                        pass
                # tool_call_id (matches a tool container #id; null otherwise)
                tcid = None
                if tcj:
                    try:
                        tcid = _j.loads(tcj).get("tool_call_id")
                    except Exception:
                        tcid = None
                # patch238e2: file path for a file-read tool_result (label +
                # classification only; tokens always from the manifest). Guarded.
                _path = _tcid_path.get(tcid) if tcid else None
                # in_assembler: does load_active_context COUNT this? (active path)
                # patch1022: via _turn_membership (attribution=None -> the predicate,
                # byte-identical; P5+ passes the assembler map -> reconcile-law seam).
                in_asm = _turn_membership(tid, status, in_ctx, pinned, seq, _ceiling, attribution=_attr)
                items.append({
                    "kind": "turn", "seq": seq, "event_id": tid,
                    "role": role, "agent_mode": None,  # monochrome until Phase-F
                    "status": status, "in_context": in_ctx, "pinned": pinned,
                    "in_assembler": bool(in_asm),
                    "tokens": (_attr[tid]["tokens"] if (_attr is not None and in_asm and tid in _attr) else tk),
                    "full_tokens": full_tk,
                    "preview": _prev(content),
                    "skill_span": _span_for(seq)[0],
                    "skill_span_id": _span_for(seq)[1],
                    "skill_span_active": _span_for(seq)[1] in _active_span_ids,
                    "is_duplicate_of": dup_of, "tool_call_id": tcid,
                    "path": _path,
                    "staleness_score": 0.0,  # filled in the second pass below
                })
            except Exception:
                continue

        # ---- summaries (their own home; in_context=1 = active in assembler)
        try:
            srows = c.execute(
                "SELECT s.event_id, s.body, s.level, s.covers_from_seq, "
                "       s.covers_to_seq, COALESCE(s.in_context,1), e.seq "
                "FROM summaries s JOIN events e ON e.id = s.event_id "
                "WHERE e.session_id = ? AND e.stream = 'chat' "
                "ORDER BY e.seq ASC", (session_id,)).fetchall()
        except Exception:
            srows = []

        for r in srows:
            try:
                (sid_, body, level, cf, ct, in_ctx, seq) = r
                try:
                    from agentkern.session_store import _summary_message_from_row
                    smsg = _summary_message_from_row(sid_, body, level,
                                                     covers_from_seq=cf,
                                                     covers_to_seq=ct)
                except Exception:
                    smsg = None
                tk = _toks(smsg)
                # folded-range stats: sum tokens of the turns this summary covers
                folded = orig = fdup = 0
                if cf is not None and ct is not None:
                    for it in items:
                        if it["kind"] == "turn" and cf <= it["seq"] <= ct:
                            folded += 1
                            orig += it["tokens"]
                            if it["is_duplicate_of"] is not None:
                                fdup += 1
                ratio = (round(tk / orig, 3) if orig else None)
                items.append({
                    "kind": "summary", "seq": seq, "event_id": sid_,
                    "level": level, "covers_from_seq": cf, "covers_to_seq": ct,
                    "in_context": in_ctx, "in_assembler": (sid_ in _attr) if _attr is not None else (bool(in_ctx != 0) and (_ceiling is None or seq <= _ceiling)),  # patch1025
                    "tokens": (_attr[sid_]["tokens"] if (_attr is not None and sid_ in _attr) else tk), "preview": _prev(body),
                    "turns_folded": folded, "original_tokens": orig,
                    "compression_ratio": ratio, "folded_duplicates": fdup,
                })
            except Exception:
                continue

        # ---- staleness: soft RANK heuristic (NOT a delete trigger). Older +
        # superseded-by-a-duplicate + folded-out scores higher. Bounded [0,1].
        try:
            seqs = [it["seq"] for it in items if it.get("seq") is not None]
            max_seq = max(seqs) if seqs else 1
            for it in items:
                if it["kind"] != "turn":
                    continue
                sc = 0.0
                if max_seq:
                    sc += 0.4 * (1.0 - (it["seq"] / max_seq))  # age
                if it.get("is_duplicate_of") is not None:
                    sc += 0.4                                   # exact dup of an earlier
                if it.get("in_context") == 0:
                    sc += 0.2                                   # already folded out
                it["staleness_score"] = round(min(sc, 1.0), 3)
        except Exception:
            pass

    except Exception:
        # pure read, never raises — return whatever was assembled
        pass
    finally:
        c.close()
    return items




# --- patch447: G2-3 scrub (s0.2 supersede + delete) ---
def scrub_secret(secret, session_id):
    """Remove a LITERAL secret from every stored chat turn: per matching row,
    gate through _delete_eligible, DELETE the chat_turns row (the ONE
    carve-out) and INSERT a redacted replacement on the SAME event_id - the
    events spine row (and its seq) never moves. Append-only spirit intact:
    no substring mutation of a stored row, ever (s0.2). delete_log records
    the FACT + the sha1-8, never the secret. VACUUM after commit (SSD
    honesty caveat applies - not secure-erase).
    Returns {"scrubbed": [event_id...], "skipped": [(event_id, why)...]}."""
    import hashlib
    import json as _j
    if not secret or len(secret) < 8:
        return {"scrubbed": [], "skipped": [("-", "secret too short (<8 chars)")]}
    tag = "[REDACTED:%s]" % hashlib.sha1(secret.encode("utf-8", "replace")).hexdigest()[:8]
    c = connect()
    scrubbed, skipped = [], []
    try:
        rows = c.execute(
            "SELECT e.id, t.role, t.content, t.thinking, t.tool_calls_json, "
            "t.details, t.status, t.pinned, t.token_count, t.in_context, "
            "t.evict_stub, t.path FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=?", (session_id,)).fetchall()
        for (eid, role, content, thinking, tcj, details, status, pinned,
             tok, in_ctx, stub, path) in rows:
            fields = (content, thinking, tcj, details, stub)
            if not any(f and secret in f for f in fields):
                continue
            ok, why = _delete_eligible(c, eid, session_id)
            if not ok:
                skipped.append((eid, why))
                continue
            def _r(f):
                return f.replace(secret, tag) if f else f
            n_content, n_thinking, n_tcj, n_stub = _r(content), _r(thinking), _r(tcj), _r(stub)
            n_details = _r(details)
            try:  # flag the supersession when details is a JSON dict
                d = _j.loads(n_details) if n_details else {}
                if isinstance(d, dict):
                    d["redacted"] = True
                    d["redacted_hash"] = tag
                    n_details = _j.dumps(d)
            except Exception:
                pass
            c.execute("DELETE FROM chat_turns WHERE event_id=?", (eid,))
            c.execute(
                "INSERT INTO chat_turns(event_id, role, content, thinking, "
                "tool_calls_json, details, status, pinned, token_count, "
                "in_context, evict_stub, path) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (eid, role, n_content, n_thinking, n_tcj, n_details, status,
                 pinned, tok, in_ctx, n_stub, path))
            scrubbed.append(eid)
        if scrubbed:
            leid, _seq = append_event(c, "session", "context_scrub", session_id)
            c.execute(
                "INSERT INTO documents(event_id, kind, path, body) VALUES (?,?,?,?)",
                (leid, "delete_log", None,
                 _j.dumps({"op": "scrub", "hash": tag,
                           "event_ids": scrubbed, "skipped": len(skipped)})))
        c.commit()
    finally:
        c.close()
    if scrubbed:
        try:  # WHY: mirror delete_turns - fresh handle, post-commit, clears freed pages
            v = connect(); v.execute("VACUUM"); v.close()
        except Exception:
            pass
        debug.log('cleanup', 'scrub %s: %d redacted, %d skipped'
                  % (tag, len(scrubbed), len(skipped)))
    return {"scrubbed": scrubbed, "skipped": skipped}
