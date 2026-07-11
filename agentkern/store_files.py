"""File / eviction / findings family — stage-or-load file reads, the
eviction overlay (in_context=2 + stub), the knowledge-finding store with
its fs-SHA staleness gate, and the indexed loaded-files lookup (patch282).
Extracted from session_store.py (patch326). One-way dep on the spine."""
from agentkern.store_db import connect, next_seq, _now, append_event, _has_fts5


def _prior_tcid_for_path(path, session_id):
    """patch536: newest tool_call_id whose tool_result row carries this path,
    ANY in_context state. Reused on a superseding re-read so replay pairs,
    the 528/530 heals stay quiet, and markToolEvicted hits the visible
    container (DOM id == tool_call_id)."""
    import json as _j
    c = connect()
    try:
        r = c.execute(
            "SELECT t.tool_calls_json FROM chat_turns t "
            "JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.path=? AND t.role='tool_result' "
            "ORDER BY e.seq DESC LIMIT 1", (session_id, str(path))).fetchone()
        if not r:
            return None
        tid = (_j.loads(r[0] or "{}") or {}).get("tool_call_id")
        return tid or None
    except Exception:
        return None
    finally:
        c.close()


def stage_or_load_file(path, content, session_id, load=True, notify=True):
    """patch127: synthesize a read_file turn PAIR for `path` so the file
    enters the Context-files panel exactly as an agent read would.

    Appends, in one transaction shape (via save_turns), a matched
    assistant(read_file tool_call) + tool_result(content) sharing one
    tool_call_id. load=True leaves them in_context=1 (agent sees bytes);
    load=False flips them to in_context=0 (folded/staged; silent) and, when
    notify, appends one in-context availability note so the agent knows the
    file exists without paying for its bytes.

    Returns dict {assistant_id, result_id, note_id|None}. Never raises into
    the caller for the persistence path — logs and returns what it managed.
    """
    from agentkern.agent_types import (
        AssistantMessage, ToolResultMessage, UserMessage, ToolCall)
    import uuid as _uuid
    tcid = _prior_tcid_for_path(path, session_id) or str(_uuid.uuid4())  # patch536: reuse id on supersede
    asst = AssistantMessage(
        content="",
        tool_calls=[ToolCall(id=tcid, name="read_file",
                             args={"path": str(path)})])
    res = ToolResultMessage(tool_call_id=tcid, content=content or "")
    turns = [asst, res]
    note = None
    if (not load) and notify:
        _name = Path(str(path)).name
        note = UserMessage(content=(
            "[Staged] " + _name + " is available in the project but is "
            "not yet loaded into context. Read it if it becomes relevant."))
        turns.append(note)
    try:
        from agentkern.session_store import save_turns as _save_turns489  # patch489: lazy - session_store imports store_files (329 rule)
        _save_turns489(turns, session_id)
    except Exception as _e:
        try:  # patch490: surface where the human LOOKS (s4)
            import logging
            logging.warning("[stage] save_turns failed: %s", _e)
            from craftwerk.ui_qt.shared import global_logs as _gl490
            _gl490.append("System Log",
                "[STAGE] save_turns FAILED for %s: %s" % (path, _e))
        except Exception:
            pass
    # stage = fold the pair OUT of context (the note, if any, stays live).
    if not load:
        try:
            mark_out_of_context([asst.id, res.id], session_id)
        except Exception as _e:
            try:  # patch490: surface where the human LOOKS (s4)
                import logging
                logging.warning("[stage] fold failed: %s", _e)
                from craftwerk.ui_qt.shared import global_logs as _gl490
                _gl490.append("System Log",
                    "[STAGE] fold FAILED for %s: %s" % (path, _e))
            except Exception:
                pass
    return {"assistant_id": asst.id, "result_id": res.id,
            "note_id": (note.id if note else None)}


def newest_incontext_content(path, session_id):
    """patch490: newest in-context tool_result content for path (the
    disk_delta hash base). None = no live copy."""
    c = connect()
    try:
        r = c.execute(
            "SELECT t.content FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.path=? AND t.role='tool_result' "
            "AND t.in_context=1 ORDER BY e.seq DESC LIMIT 1",
            (session_id, str(path))).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def newest_incontext_contents(paths, session_id):
    """patch511: BULK twin of newest_incontext_content - ONE connection, one
    query for all paths. Returns {path: (event_id, content)} for paths that
    have a live copy. Kills the per-row connect in active_files_rows."""
    if not paths:
        return {}
    c = connect()
    try:
        qs = ",".join("?" * len(paths))
        out = {}
        for p, eid, body in c.execute(
            "SELECT t.path, t.event_id, t.content FROM chat_turns t "
            "JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.path IN (%s) AND t.role='tool_result' "
            "AND t.in_context=1 ORDER BY e.seq ASC" % qs,
            [session_id] + [str(p) for p in paths]):
            out[p] = (eid, body)   # ASC scan: last write per path wins
        return out
    finally:
        c.close()


def disk_delta(path, session_id, max_chars, project_root):
    """patch520: ONE delta algorithm (lifted from agent_controller patch490).
    'unchanged' | 'stale' | 'missing'. Compares newest in-context tool_result
    bytes vs disk read through the SAME read_file/max_chars path."""
    from agentkern.file_tools import read_file
    stored = newest_incontext_content(str(path), session_id)
    if stored is None:
        return "missing"
    content, err = read_file(str(path), max_chars=max_chars,
                             project_root=project_root)
    if err:
        return "stale"
    return "unchanged" if (content or "") == stored else "stale"


_delta_memo = {}  # patch548: {path: ((event_id, mtime_ns, size), verdict)}


def disk_deltas(paths, session_id, max_chars, project_root):
    """patch546: BULK twin of disk_delta - one connection for all live copies
    (newest_incontext_contents), then per-path disk compare.
    Returns {str(path): 'unchanged'|'stale'|'missing'}."""
    from agentkern.file_tools import read_file
    import os
    # patch552: ids-only pass first - content fetched ONLY for memo-misses
    sps = [str(p) for p in paths]
    ids = {}
    if sps:
        c = connect()
        try:
            qs = ",".join("?" * len(sps))
            for p, eid in c.execute(
                "SELECT t.path, t.event_id FROM chat_turns t "
                "JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.path IN (%s) AND t.role='tool_result' "
                "AND t.in_context=1 ORDER BY e.seq ASC" % qs,
                [session_id] + sps):
                ids[p] = eid   # ASC scan: last write per path wins
        finally:
            c.close()
    out = {}
    miss = []
    for p in paths:
        sp = str(p)
        eid = ids.get(sp)
        if eid is None:
            out[sp] = "missing"
            continue
        try:
            st = os.stat(os.path.join(str(project_root), sp)
                         if not os.path.isabs(sp) else sp)
            key = (eid, st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        memo = _delta_memo.get(sp)
        if key is not None and memo is not None and memo[0] == key:
            out[sp] = memo[1]
        else:
            miss.append((sp, key))
    if not miss:
        return out
    live = newest_incontext_contents([m[0] for m in miss], session_id)
    for sp, key in miss:
        hit = live.get(sp)
        if hit is None:
            out[sp] = "missing"
            continue
        content, err = read_file(sp, max_chars=max_chars,
                                 project_root=project_root)
        out[sp] = "stale" if err else (
            "unchanged" if (content or "") == hit[1] else "stale")
        if key is not None:
            _delta_memo[sp] = (key, out[sp])
    return out


def evict_turns(turn_ids, session_id, stub=None, finding_event_id=None,
                skill=None, tags=None):
    """patch100: evict raw turn bodies from context (in_context=2) and stash a
    short stub the assembler emits in their place. Append-only: the original
    `content` is NEVER overwritten — the stub goes in the separate evict_stub
    column, so restore_evicted() brings the bytes back verbatim.

    `stub` is the text shown in context (default a generic marker). The
    finding_event_id / skill / tags params are accepted for step-3 finding-capture
    (they let a stub point at the durable finding that holds the analysis); the
    backend stores only the rendered stub here, so callers that don't have a kb
    note yet pass stub= and leave the rest None. No-op for ids not present.
    Returns rows changed."""
    if not turn_ids:
        return 0
    _stub = stub if stub is not None else "[evicted from context]"
    c = connect()
    try:
        n = 0
        for tid in turn_ids:
            cur = c.execute(
                "UPDATE chat_turns SET in_context=2, evict_stub=? "
                "WHERE event_id=? AND COALESCE(in_context,1)=1",
                (_stub, tid))
            n += cur.rowcount
        c.commit()
        invalidate_loaded_files_memo(session_id)  # patch540: mutator owns coherence
        return n
    finally:
        c.close()


def pinned_ids(session_id):
    """event_ids of pinned, in-context turns for a session (A3-pin: fold skips these)."""
    c = connect()
    try:
        rows = c.execute(
            "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND COALESCE(t.pinned,0)=1 "
            "AND COALESCE(t.in_context,1)=1", (session_id,)).fetchall()
        return {r[0] for r in rows}
    finally:
        c.close()


def set_pinned(turn_ids, session_id, pinned=True):
    """Pin/unpin turns (rldeck 088 upstream). Pinned turns are exempt from
    eviction sweeps via live_tool_result_ids and protected in compaction."""
    from agentkern.store_db import connect
    if not turn_ids:
        return 0
    with connect() as conn:
        q = ",".join("?" * len(turn_ids))
        cur = conn.execute(
            f"UPDATE chat_turns SET pinned=? WHERE event_id IN ({q}) "
            f"AND event_id IN (SELECT id FROM events WHERE session_id=?)",
            [1 if pinned else 0, *turn_ids, session_id])
        conn.commit()
        return cur.rowcount


def restore_evicted(turn_ids, session_id):
    """patch100: bring evicted turns back into context (2 -> 1) and clear the
    stub. The original content was never touched, so the raw bytes return
    verbatim. Append-only-safe overlay flip. Returns rows changed."""
    if not turn_ids:
        return 0
    c = connect()
    try:
        n = 0
        for tid in turn_ids:
            cur = c.execute(
                "UPDATE chat_turns SET in_context=1, evict_stub=NULL "
                "WHERE event_id=? AND COALESCE(in_context,1)=2", (tid,))
            n += cur.rowcount
        c.commit()
        invalidate_loaded_files_memo(session_id)  # patch540
        return n
    finally:
        c.close()


def read_turns(turn_ids, session_id):
    """Pure read (rldeck upstream): [{turn_id, role, content}] regardless of
    in_context. Used by recall_turn for a transient no-state peek."""
    if not turn_ids:
        return []
    c = connect()
    try:
        out = []
        for tid in turn_ids:
            r = c.execute(
                "SELECT role, content FROM chat_turns WHERE event_id=?",
                (tid,)).fetchone()
            if r is not None:
                out.append({"turn_id": tid, "role": r[0], "content": r[1] or ""})
        return out
    finally:
        c.close()


def evicted_stubs(session_id):
    """patch542: [(event_id, stub)] for every in_context=2 turn - the replay
    re-grey source. Pure read; [] on any error."""
    c = connect()
    try:
        return [(eid, stub or "[evicted from context]") for eid, stub in c.execute(
            "SELECT t.event_id, t.evict_stub FROM chat_turns t "
            "JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND COALESCE(t.in_context,1)=2 "
            "ORDER BY e.seq ASC", (session_id,))]
    except Exception:
        return []
    finally:
        c.close()


def evicted_turn_ids(session_id):
    """patch100: event_ids of currently-evicted turns (in_context=2), seq
    order. Feeds the future active-file panel and agent auto-evict policy."""
    c = connect()
    try:
        return [r[0] for r in c.execute(
            "SELECT t.event_id FROM chat_turns t "
            "JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "AND COALESCE(t.in_context,1)=2 "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()]
    finally:
        c.close()


# ===========================================================================
# patch101: FINDING CAPTURE (A-evict.2 / early B5). findings is the home.
# A FINDING is a durable fact about a file's CONTENT. NEVER a verdict about
# task-fitness (that is a transient CAR rating, never persisted). This boundary
# is what makes inject-on-read safe.
# ===========================================================================
import json as _json101


def save_finding(path, title, body, session_id, source_from_seq=None,
                 source_to_seq=None, skill=None, tags=None,
                 extra_paths=None):
    """Write a finding to findings, superseding any prior ACTIVE finding for the
    same path (append-only: old note -> status='superseded', new.supersedes =
    old.event_id; the old row is never mutated/destroyed).

    `path` is the primary subject (drives staleness + supersession). `tags` are
    SUBSYSTEM names (compaction, token-counter, persistence-spine) so findings
    are queryable by system, not just path. `skill` records which skill produced
    it. `extra_paths` are additional relates_to_paths for findings spanning
    files. Returns the new note's event_id."""
    rel = [path] + list(extra_paths or [])
    c = connect()
    try:
        # supersede the prior active finding whose PRIMARY path matches. We key
        # supersession on the first relates_to_paths entry == path.
        prior = c.execute(
            "SELECT n.event_id, n.relates_to_paths FROM findings n "
            "JOIN events e ON e.id = n.event_id "
            "WHERE n.status='active' AND e.session_id IS NOT NULL").fetchall()
        old_id = None
        for _eid, _rel in prior:
            try:
                _paths = _json101.loads(_rel or "[]")
            except Exception:
                _paths = []
            if _paths and _paths[0] == path:
                old_id = _eid
                break
        eid, seq = append_event(c, "session", "finding", session_id)
        c.execute(
            "INSERT INTO findings(event_id, title, body, source_from_seq, "
            "source_to_seq, relates_to_paths, tags, status, supersedes, skill) "
            "VALUES (?,?,?,?,?,?,?, 'active', ?, ?)",
            (eid, title, body, source_from_seq, source_to_seq,
             _json101.dumps(rel),
             _json101.dumps(list(tags or [])),
             old_id, skill))
        if old_id is not None:
            c.execute("UPDATE findings SET status='superseded' WHERE event_id=?",
                      (old_id,))
            # 914: drop the superseded note's FTS row (906 filters at query;
            # prevents unbounded stale-row accretion in search_index).
            c.execute("DELETE FROM search_index WHERE kind='finding' AND event_id=?",
                      (old_id,))
        try:
            if _has_fts5(c):
                c.execute("INSERT INTO search_index(event_id, kind, title, body) VALUES (?, 'finding', ?, ?)", (eid, title, body))
        except Exception:
            pass  # FTS index is a search convenience; never block the note write
        c.commit()
        return eid
    finally:
        c.close()



def reindex_findings():
    """Backfill active findings into search_index (idempotent: skips rows
    already indexed). Returns count inserted. Never raises."""
    c = connect()
    try:
        if not _has_fts5(c):
            return 0
        rows = c.execute(
            "SELECT event_id, title, body FROM findings WHERE status='active'"
        ).fetchall()
        indexed = {r[0] for r in c.execute(
            "SELECT event_id FROM search_index WHERE kind='finding'").fetchall()}
        n = 0
        for eid, title, body in rows:
            if eid in indexed:
                continue
            c.execute(
                "INSERT INTO search_index(event_id, kind, title, body) "
                "VALUES (?, 'finding', ?, ?)", (eid, title, body))
            n += 1
        c.commit()
        return n
    except Exception:
        return 0
    finally:
        c.close()

def _active_findings_for_paths(c, paths, session_id):
    """patch283: batch the per-path active_finding_for_path fan-out (was N
    connect()+full-findings-scan, 622ms/30 paths) into ONE findings read on the
    CALLER's open connection + per-path indexed staleness check. Same staleness
    rule as active_finding_for_path (a finding stale once an fs_commit touches
    the path at chat_seq > source_to_seq). Returns {path: bool has_finding}.
    Never raises -> all-False on error."""
    out = {p: False for p in paths}
    if not paths:
        return out
    try:
        rows = c.execute(
            "SELECT n.event_id, n.source_to_seq, n.relates_to_paths "
            "FROM findings n WHERE n.status='active' "
            "ORDER BY n.rowid DESC").fetchall()
        # first active note per path (rowid DESC = newest first), matching the
        # single-fn's relates_to_paths[0]==path + first-wins.
        note_for = {}
        for (_eid, _sto, _rel) in rows:
            try:
                _paths = _json101.loads(_rel or "[]")
            except Exception:
                _paths = []
            if _paths and _paths[0] in paths and _paths[0] not in note_for:
                note_for[_paths[0]] = _sto
        for p, _sto in note_for.items():
            if _sto is None:
                out[p] = True
                continue
            changed = c.execute(
                "SELECT 1 FROM fs_commits "
                "WHERE file_path=? AND chat_seq IS NOT NULL AND chat_seq > ? "
                "LIMIT 1", (p, _sto)).fetchone()
            out[p] = changed is None
    except Exception:
        pass
    return out


def active_finding_for_path(path, session_id=None):
    """READ-time staleness check — the safe core of inject-on-read. Return the
    active finding for `path` ONLY if it is NOT stale: no fs commit touched the
    path AFTER the note's source_to_seq. (Shared seq clock: a finding from turns
    [a,b] is stale the moment the file is edited at any seq > b.) Returns a dict
    {event_id, title, body, skill, tags, source_to_seq} or None.

    None when: no active finding, OR the file changed since the finding (caller
    must read fresh). Never raises — returns None on any error path."""
    c = connect()
    try:
        row = c.execute(
            "SELECT n.event_id, n.title, n.body, n.skill, n.tags, "
            "       n.source_to_seq, n.relates_to_paths "
            "FROM findings n "
            "WHERE n.status='active' "
            "ORDER BY n.rowid DESC").fetchall()
        note = None
        for (_eid, _t, _b, _sk, _tg, _sto, _rel) in row:
            try:
                _paths = _json101.loads(_rel or "[]")
            except Exception:
                _paths = []
            if _paths and _paths[0] == path:
                note = (_eid, _t, _b, _sk, _tg, _sto)
                break
        if note is None:
            return None
        _eid, _t, _b, _sk, _tg, _sto = note
        # staleness: any fs commit on this path at chat_seq > source_to_seq?
        if _sto is not None:
            changed = c.execute(
                "SELECT 1 FROM fs_commits "
                "WHERE file_path=? AND chat_seq IS NOT NULL AND chat_seq > ? "
                "LIMIT 1", (path, _sto)).fetchone()
            if changed:
                return None  # stale — caller reads fresh
        try:
            _tags = _json101.loads(_tg or "[]")
        except Exception:
            _tags = []
        return {"event_id": _eid, "title": _t, "body": _b, "skill": _sk,
                "tags": _tags, "source_to_seq": _sto}
    except Exception:
        return None
    finally:
        c.close()


def render_eviction_stub(path, reclaimed_tokens=None, finding_event_id=None,
                         finding_peek=None):
    """ONE place that formats the in-context eviction stub. Honest + tiny: tells
    the model what left, how much it freed, and points at the durable finding so
    it doesn't blindly re-read. ~10-20 tokens."""
    parts = ["[evicted " + str(path)]
    if reclaimed_tokens:
        parts.append(" — ~%dk tok reclaimed" % (int(reclaimed_tokens) // 1000)
                     if int(reclaimed_tokens) >= 1000
                     else " — ~%d tok reclaimed" % int(reclaimed_tokens))
    if finding_peek:
        parts.append(" — finding: " + str(finding_peek)[:120])
    if finding_event_id:
        parts.append(" (#%s)" % str(finding_event_id)[:8])
    parts.append("]")
    return "".join(parts)


def parent_call_ids_for_results(result_event_ids, session_id):
    """patch539: assistant event_ids whose tool_calls are ALL answered by the
    given result rows' tool_call_ids - safe to fold WITH the results. Turns
    with extra (unanswered-here) calls are left live. [] on any error."""
    import json as _j
    if not result_event_ids:
        return []
    c = connect()
    try:
        qs = ",".join("?" * len(result_event_ids))
        tcids = set()
        for (tcj,) in c.execute(
                "SELECT tool_calls_json FROM chat_turns "
                "WHERE event_id IN (%s) AND role='tool_result'" % qs,
                list(result_event_ids)):
            try:
                tid = (_j.loads(tcj or "{}") or {}).get("tool_call_id")
                if tid:
                    tcids.add(tid)
            except Exception:
                continue
        if not tcids:
            return []
        out = []
        for eid, tcj in c.execute(
                "SELECT t.event_id, t.tool_calls_json FROM chat_turns t "
                "JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='assistant' "
                "AND t.tool_calls_json IS NOT NULL "
                "AND COALESCE(t.in_context,1)=1", (session_id,)):
            try:
                tcs = _j.loads(tcj or "[]") or []
            except Exception:
                continue
            ids = [tc.get("id") for tc in tcs if tc.get("id")]
            if ids and all(i in tcids for i in ids):
                out.append(eid)
        return out
    except Exception:
        return []
    finally:
        c.close()


def tool_result_ids_for_path(path, session_id):
    """patch102: resolve a file path to the tool_result turn id(s) that loaded
    its bytes. Path -> the read_file/search_file_content tool_call whose args
    name that path -> the tool_result rows carrying those tool_call_ids. Pure
    SQL over the append-only spine; returns ids in seq order. These are the
    rows evict_context flips to in_context=2 (the bytes), leaving the
    assistant's reasoning turn live.

    Matches both args.path (read_file) and args.directory (search). Only active,
    still-in-context (in_context=1) tool_results are returned — already-evicted
    or folded bytes are skipped. Never raises; [] on any error."""
    import json as _j
    c = connect()
    try:
        # 1. assistant turns -> tool_call ids whose args reference this path.
        arows = c.execute(
            "SELECT t.tool_calls_json FROM chat_turns t "
            "JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.role='assistant' "
            "AND t.tool_calls_json IS NOT NULL", (session_id,)).fetchall()
        wanted = set()
        for (tcj,) in arows:
            try:
                for tc in _j.loads(tcj or "[]"):
                    if tc.get("name") not in (
                            "read_file", "search_file_content"):
                        continue
                    a = tc.get("args", {}) or {}
                    if a.get("path") == path or a.get("directory") == path:
                        tid = tc.get("id")
                        if tid:
                            wanted.add(tid)
            except Exception:
                continue
        if not wanted:
            return []
        # 2. tool_result rows carrying those ids, still in context.
        out = []
        rrows = c.execute(
            "SELECT t.event_id, t.tool_calls_json, e.seq FROM chat_turns t "
            "JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.role='tool_result' "
            "AND COALESCE(t.in_context,1)=1 "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        for (eid, payload, seq) in rrows:
            try:
                p = _j.loads(payload or "{}")
            except Exception:
                p = {}
            if p.get("tool_call_id") in wanted:
                out.append(eid)
        return out
    except Exception:
        return []
    finally:
        c.close()


_loaded_files_memo = {}  # patch281: {session_id: (seq_value, rows)}

def invalidate_loaded_files_memo(session_id=None):
    """patch364: in-place axis mutations (status/in_context flips) don't
    advance seq, so the seq-keyed memo would serve stale rows. The in-place
    mutators call this to bust it. None clears all sessions."""
    if session_id is None:
        _loaded_files_memo.clear()
    else:
        _loaded_files_memo.pop(session_id, None)


def loaded_files_in_context(session_id):
    # patch281: per-turn memo over _loaded_files_in_context_compute. New turn
    # advances seq -> memo misses -> recompute. Deep copies (callers overlay CAR).
    import copy as _copy
    from agentkern.session_store import _current_seq_value
    seqv = _current_seq_value(session_id)
    cached = _loaded_files_memo.get(session_id)
    if cached is not None and seqv is not None and cached[0] == seqv:
        return _copy.deepcopy(cached[1])
    rows = _loaded_files_in_context_compute(session_id)
    if seqv is not None:
        _loaded_files_memo[session_id] = (seqv, rows)
    return _copy.deepcopy(rows)


_tok_memo = {}  # patch512: event_id -> tokens (immutable content)


def _loaded_files_in_context_compute(session_id):
    """patch105: one dict per file currently loaded into context via a
    read_file/search_file_content tool result. Drives the active-file panel.
    Pure read over the append-only spine; never raises (returns [] on error).

    Each row: {path, tokens, reads, has_finding, evicted}. `tokens` is the
    summed len//4 heuristic over the file's in-context result bodies; `reads`
    is how many results reference the path; `evicted` is True if ANY of its
    results are currently in_context=2; `has_finding` reflects an active KB
    finding for the path. Status='active' turns only (user hide/drop excluded).
    """
    import json as _j
    c = connect()
    try:
        # patch282: path is persisted on the tool_result row (indexed SELECT),
        # no longer derived from an O(history) assistant-history JSON walk. The
        # path column is filled at write time + backfilled in _migrate via the
        # shared _derive_path_for_result, so output is byte-identical.
        agg = {}
        rrows = c.execute(
            "SELECT t.tool_calls_json, "
            "       COALESCE(t.in_context,1), t.path, t.event_id, t.token_count "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.role='tool_result' "
            "AND t.status='active' AND t.path IS NOT NULL", (session_id,)).fetchall()
        # patch554: content only needed to tokenize _tok_memo MISSES (512:
        # immutable, tokenized once ever) - bulk-fetch just those bodies.
        _miss554 = [r[3] for r in rrows if r[3] is not None and r[3] not in _tok_memo and r[4] is None]  # patch560: persisted count needs no content
        _cmap554 = {}
        _pend560 = []  # (tok, event_id) write-back batch
        if _miss554:
            _qs554 = ",".join("?" * len(_miss554))
            for _e, _b in c.execute(
                    "SELECT event_id, content FROM chat_turns "
                    "WHERE event_id IN (%s)" % _qs554, _miss554):
                _cmap554[_e] = _b
        for (payload, in_ctx, pth, _eid, _tc560) in rrows:
            content = _cmap554.get(_eid)  # patch554: None on memo hit (unused there)
            _is_err = False
            try:
                _is_err = bool((_j.loads(payload or "{}") or {}).get("is_error", False))
            except Exception:
                pass
            if not pth:
                continue
            if _is_err:
                continue  # patch: a failed read (file not found) is not a loaded file
            rec = agg.setdefault(pth, {"path": pth, "tokens": 0, "reads": 0,
                                       "_has_active": False,
                                       "_has_folded": False,
                                       "_has_evicted": False,
                                       "orig_tokens": 0})
            rec["reads"] += 1
            try:  # patch367: real tokenizer (matches the manifest/inspector)
                # patch512: content is append-only-immutable -> tokenize each
                # event_id ONCE ever; memo never invalidates.
                _tok = _tok_memo.get(_eid)
                if _tok is None and _tc560 is not None:  # patch560: persisted
                    _tok = int(_tc560)
                    _tok_memo[_eid] = _tok
                if _tok is None:
                    from agentkern.agent_types import ToolResultMessage as _TRM
                    from agentkern.compaction import estimate_tokens as _est
                    _tok = int(_est(_TRM(content=content or "")))
                    if _eid is not None:
                        _tok_memo[_eid] = _tok
                        _pend560.append((_tok, _eid))  # patch560: persist once
            except Exception:
                _tok = len(content or "") // 4
            # patch201: orig_tokens is the file's single-read size (largest seen),
            # NOT summed over re-reads — re-reads are the same bytes, and dedup
            # folds the stale ones anyway. Summing showed 27x for a 770-tok file.
            if _tok > rec["orig_tokens"]:
                rec["orig_tokens"] = _tok
            if in_ctx == 1:
                rec["_has_active"] = True
                rec["tokens"] += _tok          # only active counts as live
            elif in_ctx == 0:
                rec["_has_folded"] = True
            elif in_ctx == 2:
                rec["_has_evicted"] = True
        # 3. resolve per-path status (most-permissive-wins) + finding flag.
        # patch283: findings batched on the open connection (was N connect()+scan).
        if _pend560:  # patch560: deliberate cache write inside a read fn -
            # token_count is a declared cache column; content stays immutable.
            c.executemany("UPDATE chat_turns SET token_count=? WHERE event_id=?",
                          _pend560)
            c.commit()
        _findings = _active_findings_for_paths(c, set(agg.keys()), session_id)
        out = []
        for pth, rec in agg.items():
            if rec["_has_active"]:
                rec["status"] = "active"
            elif rec["_has_evicted"]:
                rec["status"] = "evicted"  # patch541: stub beats history folds
            else:
                rec["status"] = "folded"
            # back-compat: keep 'evicted' bool some callers may read.
            rec["evicted"] = (rec["status"] == "evicted")
            rec["has_finding"] = _findings.get(pth, False)
            for _k in ("_has_active", "_has_folded", "_has_evicted"):
                rec.pop(_k, None)
            out.append(rec)
        # active first, then by live tokens desc, then path.
        out.sort(key=lambda r: (r["status"] != "active", -r["tokens"],
                                r["path"]))
        return out
    except Exception:
        return []
    finally:
        c.close()


def live_tool_result_ids(session_id, tool_call_ids):
    """event_ids of in-context (in_context=1), non-pinned tool_result rows whose
    stored tool_call_id is in tool_call_ids. Feeds the ephemeral sweep (582,
    ported rldeck 126). Pure read."""
    if not tool_call_ids:
        return []
    import json as _json
    want = set(tool_call_ids)
    c = connect()
    try:
        rows = c.execute(
            "SELECT t.event_id, t.tool_calls_json FROM chat_turns t "
            "JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.role='tool_result' "
            "AND COALESCE(t.in_context,1)=1 AND COALESCE(t.pinned,0)=0",
            (session_id,)).fetchall()
    finally:
        c.close()
    out = []
    for eid, tcj in rows:
        try:
            cid = (_json.loads(tcj or "{}") or {}).get("tool_call_id")
        except Exception:
            cid = None
        if cid in want:
            out.append(eid)
    return out
