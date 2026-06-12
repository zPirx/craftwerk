"""Skill-span family — skill_start/skill_end span bookkeeping + per-span
file/tool attribution. Extracted from session_store.py (patch325). Spans
ride the events spine (skill_start/skill_end types, paired LIFO); this
module is the detail-table CRUD. One-way dep on the spine, no cycle."""
import json as _json503  # patch503b: line-38 _j270 is function-LOCAL
from dev_center.core.store_db import connect, next_seq, _now


def drop_skill_spans(event_ids, session_id):
    """patch272 (A4): drop several skill spans (by skill_start event_id) in ONE
    connection. Loops set_turn_status_range's snap logic inline so the GUI thread
    pays one connect() not N. Returns (total_rows, all_affected_event_ids)."""
    if not event_ids:
        return 0, []
    total = 0
    aff_all = []
    for eid in event_ids:
        try:
            n, aff = set_turn_status_range(eid, "dropped", session_id)
            total += n
            aff_all.extend(aff or [])
        except Exception:
            continue
    return total, aff_all


def stale_skill_body_spans(session_id):
    """patch270 (A4): identical re-activations of the same skill stack full
    SKILL.md bodies in context (use_skill has no supersession, unlike file
    reads). Return the skill_start event_ids of every span that is a DUPLICATE
    of a LATER span of the SAME skill (same name + same body bytes), keeping the
    newest. The controller whole-turn-drops these via set_turn_status_range, so
    the skill_start..skill_end span snaps out as a unit (outward-snap protects
    the end). Lossless + recoverable (status='dropped'). Pure read -> [] on error.

    Body bytes per span = the assistant tool_result content in [from_seq,to_seq]
    whose tool_calls_json names use_skill (the turn carrying '--- skill body ---').
    Match by name+hash so a CHANGED SKILL.md is NOT deduped (it is new content)."""
    import json as _j270
    import hashlib
    try:
        spans = skill_spans(session_id)
    except Exception:
        return []
    if not spans:
        return []
    c = connect()
    try:
        # newest-first per name; for each, hash the use_skill result body in range
        by_name = {}
        for sp in spans:
            nm = sp.get("name")
            f_ = sp.get("from_seq")
            if not nm or f_ is None:
                continue
            t_ = sp.get("to_seq")
            hi = t_ if t_ is not None else (1 << 62)
            # the use_skill result turn inside this span carries the body.
            row = c.execute(
                "SELECT t.content FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='tool_result' "
                "AND e.seq>=? AND e.seq<=? "
                "AND COALESCE(t.status,'active')='active' "
                "AND t.content LIKE '%--- skill body ---%' "
                "ORDER BY e.seq ASC LIMIT 1",
                (session_id, f_, hi)).fetchone()
            if not row or not row[0]:
                continue
            h = hashlib.sha1(row[0].encode("utf-8", "replace")).hexdigest()
            by_name.setdefault(nm, []).append((sp.get("from_seq"), sp["event_id"], h))
        stale = []
        for nm, lst in by_name.items():
            lst.sort(key=lambda x: x[0])          # seq order, oldest first
            # keep the NEWEST span of each distinct hash; drop older identical ones
            seen_newest = {}                       # hash -> newest event_id
            for (_seq, eid, h) in lst:
                seen_newest[h] = eid               # last write wins = newest
            for (_seq, eid, h) in lst:
                if eid != seen_newest[h]:
                    stale.append(eid)
        return stale
    except Exception:
        return []
    finally:
        c.close()


def tool_result_ids_in_span(session_id, from_seq, to_seq):
    """patch239: event_ids of in-context tool_result turns whose seq falls in
    [from_seq, to_seq] — used to evict an ended skill's body. Pure read; []."""
    if from_seq is None or to_seq is None:
        return []
    c = connect()
    try:
        return [r[0] for r in c.execute(
            "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.role='tool_result' "
            "AND COALESCE(t.in_context,1)=1 AND e.seq BETWEEN ? AND ?",
            (session_id, from_seq, to_seq)).fetchall()]
    except Exception:
        return []
    finally:
        c.close()


def skill_spans(session_id):
    """Return one dict per skill activation, seq order:
      {event_id, name, write_authority, relative_path, from_seq, to_seq|None,
       active(bool), files:[paths], tools:[names]}
    Open span (skill_start with no later skill_end) -> to_seq=None, active=True;
    its range is [from_seq, +inf) so in-flight activity still attributes.
    Pure read over the append-only spine. Never raises -> [] on error."""
    c = connect()
    try:
        # 1. ordered skill_start / skill_end events on the session stream.
        evs = c.execute(
            "SELECT id, seq, type FROM events "
            "WHERE session_id=? AND type IN ('skill_start','skill_end') "
            "ORDER BY seq ASC", (session_id,)).fetchall()
        # 2. detail rows for the starts.
        det = {}
        for (eid, nm, wa, rp) in c.execute(
                "SELECT event_id, name, write_authority, relative_path "
                "FROM skill_spans").fetchall():
            det[eid] = (nm, wa, rp)
        # 3. pair via a LIFO start-stack. patch203: the old code force-closed an
        #    OLDER open start open-ended when a new start arrived, orphaning it
        #    (it could never receive an end) — the 820/825 stuck-open bug. Now:
        #    push every start, pop+close on every end. Surplus ends (force-fold
        #    spam) find an empty stack and no-op. Only genuinely-unclosed starts
        #    stay active.
        spans = []
        stack = []  # open starts, oldest..newest
        for (eid, seq, typ) in evs:
            if typ == "skill_start":
                stack.append((eid, seq))
            else:  # skill_end closes the most-recent open start
                if stack:
                    s_eid, s_seq = stack.pop()
                    spans.append([s_eid, s_seq, seq])
        # any starts still on the stack are truly active (no end paired)
        for (s_eid, s_seq) in stack:
            spans.append([s_eid, s_seq, None])
        # restore seq order for display (pops produced reverse-ish order)
        spans.sort(key=lambda x: x[1])

        # 4. attribute files + tools per span by seq range.
        out = []
        for (start_eid, from_seq, to_seq) in spans:
            nm, wa, rp = det.get(start_eid, (None, "read", None))
            hi = to_seq if to_seq is not None else (1 << 62)
            files = [r[0] for r in c.execute(
                "SELECT DISTINCT fc.file_path FROM fs_commits fc "
                "WHERE fc.chat_seq IS NOT NULL "
                "AND fc.chat_seq > ? AND fc.chat_seq <= ? "
                "AND fc.file_path IS NOT NULL "
                "ORDER BY fc.file_path", (from_seq, hi)).fetchall()]
            # patch503: fs_commits = WRITES only; a read-authority span
            # showed files=0 forever. Union in read paths (chat_turns.path).
            _reads = [r[0] for r in c.execute(
                "SELECT DISTINCT t.path FROM chat_turns t "
                "JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.path IS NOT NULL AND t.path != '' "
                "AND e.seq > ? AND e.seq <= ?",
                (session_id, from_seq, hi)).fetchall()]
            files = sorted(set(files) | set(_reads))
            # patch526: current eviction state per span file (newest
            # tool_result row per path; in_context=2 -> evicted). State
            # annotation only - attribution (files) never shrinks.
            evicted = []
            if files:
                _qs526 = ",".join("?" * len(files))
                _live527, _ev527 = set(), set()
                for _p, _ic in c.execute(
                    "SELECT DISTINCT t.path, COALESCE(t.in_context,1) "
                    "FROM chat_turns t JOIN events e ON e.id=t.event_id "
                    "WHERE e.session_id=? AND t.role='tool_result' "
                    "AND t.path IN (%s)" % _qs526,
                    [session_id] + list(files)):
                    (_live527 if _ic == 1 else _ev527 if _ic == 2 else set()).add(_p)
                evicted = sorted(_ev527 - _live527)
            tools = []
            arows = c.execute(
                "SELECT t.tool_calls_json FROM chat_turns t "
                "JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='assistant' "
                "AND t.tool_calls_json IS NOT NULL "
                "AND e.seq > ? AND e.seq <= ? "
                "ORDER BY e.seq ASC", (session_id, from_seq, hi)).fetchall()
            for (tcj,) in arows:
                try:
                    for tc in _json503.loads(tcj or "[]"):  # patch503b: module-level alias
                        _n = tc.get("name")
                        if _n and _n not in ("use_skill", "end_skill"):
                            tools.append(_n)
                except Exception as _pe:
                    import logging as _lg  # patch503: never swallow silently (489)
                    _lg.warning("[SPANS] tool_calls_json parse failed: %s", _pe)
                    continue
            out.append({
                "event_id": start_eid, "name": nm or "(unnamed)",
                "write_authority": wa or "read", "relative_path": rp,
                "from_seq": from_seq, "to_seq": to_seq,
                "active": to_seq is None,
                "files": files, "files_evicted": evicted, "tools": tools,
            })
        return out
    except Exception:
        return []
    finally:
        c.close()


def record_skill_start(conn, event_id, name, write_authority, relative_path):
    """patch194a: write the skill_start detail row in the SAME txn as the spine
    event. Best-effort caller (UseSkillTool) wraps this; idempotent on event_id."""
    conn.execute(
        "INSERT OR IGNORE INTO skill_spans(event_id, name, write_authority, "
        "relative_path) VALUES (?,?,?,?)",
        (event_id, name, write_authority, relative_path))
