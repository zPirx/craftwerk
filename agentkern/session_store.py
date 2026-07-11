"""Session Store — the persistence spine for Dev-Center (patch27).

Owns ONE SQLite DB (`<project>/.craftwerk/session_store.db`) built on an
event spine: events(id, ts, seq, stream, type, session_id). Every recorded
thing is an events row; detail tables reference it via event_id. A single
monotonic seq gives one clock across all three streams (fs/chat/session).

LOAD-BEARING: the log is append-only. Destructive-looking features (delete a
message, compact, supersede a note) are appended state-change events + flags
that assembly/queries respect — never row mutation or deletion (the one
carve-out is user L3 delete_turns, in store_cleanup).

Families extracted to siblings behind re-export shims: git_tools (patch308),
store_compaction (323), store_skills (325), store_files (326), store_cleanup
(322). This module is the spine core: connect/migrate/seq/append_event +
chat-turn CRUD + the coverage diagnostic.
"""

import os
import sqlite3
import uuid
from datetime import datetime
try:
    from datetime import UTC
except ImportError:
    from datetime import timezone as _tz  # noqa: F401 — 3.9 floor shim
    UTC = _tz.utc
from pathlib import Path

# --- patch329: spine base extracted to core/store_db.py (kills the store_*
# bottom-import re-export cycle). Re-export so _store.<name> + name-imports
# (connect/append_event/_project_root/...) resolve unchanged. ---
from .store_db import (  # noqa: F401
    DB_FILENAME, _project_root, db_path, _now, _has_fts5,
    _SCHEMA, _FTS_SCHEMA, _set_user_version, get_user_version,
    connect, _migrate, next_seq, append_event,
)

def ensure_session(session_id: str):
    """patch134: idempotent bootstrap for a stable session id — insert the
    sessions row if absent (backfilling a parent for turns persisted before it
    existed) and lay git groundwork. Safe on every app open."""
    if not session_id:
        return session_id
    c = connect()
    try:
        c.execute("INSERT OR IGNORE INTO sessions(id, started_at, summary) "
                  "VALUES (?,?,?)", (session_id, _now(), ""))
        c.commit()
    finally:
        c.close()
    try:
        from agentkern.store_files import reindex_findings
        reindex_findings()  # 905: backfill pre-900 findings into FTS
    except Exception:
        pass
    try:
        root = _project_root()
        ensure_repo(root)
        ensure_shadow_branch(root, session_id)
    except Exception:
        pass
    return session_id


def timeline(conn: sqlite3.Connection, limit: int = 200, stream: str | None = None):
    """Unified activity timeline: spine rows newest-first, optionally one stream."""
    if stream:
        return _alias_rows_1093(conn.execute(
            "SELECT id, ts, seq, stream, type, session_id FROM events "
            "WHERE stream = ? ORDER BY seq DESC LIMIT ?", (stream, limit)).fetchall())
    return _alias_rows_1093(conn.execute(
        "SELECT id, ts, seq, stream, type, session_id FROM events "
        "ORDER BY seq DESC LIMIT ?", (limit,)).fetchall())


# --- patch308: git layer extracted to core/git_tools.py (D3). Re-export shims
# keep _migrate + backup.py callers byte-for-byte; git_tools imports
# _project_root/connect back from here (one-way, no cycle).
from agentkern.git_tools import (
    git_available, _git, is_git_repo, ensure_repo, shadow_branch_name,
    ensure_shadow_branch, commit_edit,
)


# --- patch29: chat store ---
import json as _json


from agentkern.store_db import _message_from_row, _serialize_tool_calls  # lifted 403


def _row_from_message(msg):
    """Map an agent_types dataclass to a chat_turns row tuple. CompactionMessage
    stores its summary in content and extras in tool_calls_json (payload slot)
    so the row stays uniform."""
    role = getattr(msg, "role", "")
    if role == "user":
        return (role, getattr(msg, "content", ""), None, None, None)
    if role == "assistant":
        return (role, getattr(msg, "content", "") or "",
                getattr(msg, "thinking", None),
                _serialize_tool_calls(getattr(msg, "tool_calls", [])), None)
    if role == "tool_result":
        payload = _json.dumps({
            "tool_call_id": getattr(msg, "tool_call_id", ""),
            "is_error": bool(getattr(msg, "is_error", False)),
        })
        return (role, getattr(msg, "content", "") or "", None, payload,
                getattr(msg, "details", None))
    if role == "compaction":
        payload = _json.dumps({
            "first_kept_entry_id": getattr(msg, "first_kept_entry_id", ""),
            "read_files": getattr(msg, "read_files", []),
            "modified_files": getattr(msg, "modified_files", []),
        })
        return (role, getattr(msg, "summary", "") or "", None, payload, None)
    return (role, getattr(msg, "content", "") or "", None, None, None)




def _derive_path_for_result(conn, tool_call_id, session_id):
    """patch282: resolve a tool_result's tool_call_id -> the file path of the
    read_file/search_file_content call that produced it. ONE place, used by
    write-time persist + _migrate backfill + the compute read. Never raises."""
    import json as _j
    if not tool_call_id:
        return None
    try:
        rows = conn.execute(
            "SELECT t.tool_calls_json FROM chat_turns t "
            "JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.role='assistant' "
            "AND t.tool_calls_json IS NOT NULL", (session_id,)).fetchall()
        for (tcj,) in rows:
            for tc in _j.loads(tcj or "[]"):
                if tc.get("id") != tool_call_id:
                    continue
                if tc.get("name") not in ("read_file", "search_file_content"):
                    return None
                a = tc.get("args", {}) or {}
                return a.get("path") or a.get("directory")
    except Exception:
        return None
    return None


def recent_id_seq_pairs(session_id, limit=30):  # 1068c
    """Last-N (event_id, seq) pairs for chat turns, newest last. Feeds the
    UI seq back-fill; single indexed query."""
    c = connect()
    try:
        rows = c.execute(
            "SELECT t.event_id, e.seq FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? ORDER BY e.seq DESC LIMIT ?",
            (session_id, limit)).fetchall()
        return [(r[0], r[1]) for r in rows]
    finally:
        c.close()


def set_thinking_states_bulk(states):  # 1073c: ONE connection for N updates
    """states: {event_id: None|0|1}. Single connect + executemany + commit."""
    if not states:
        return 0
    c = connect()
    try:
        c.executemany("UPDATE chat_turns SET thinking_state=? WHERE event_id=?",
                      [(v, k) for k, v in states.items()])
        c.commit()
        return len(states)
    finally:
        c.close()


def set_thinking_state(event_id, state):  # 1072
    """Persist per-turn thinking drop/keep: state None=default, 0=dropped, 1=kept.
    UPDATE-in-place on a UI-preference column (not spine content - CoT bytes
    untouched; mirrors the pinned-column precedent)."""
    c = connect()
    try:
        c.execute("UPDATE chat_turns SET thinking_state=? WHERE event_id=?",
                  (state, event_id))
        c.commit()
    finally:
        c.close()


def thinking_states(session_id=None):  # 1072, 1072b: None = all sessions
    """{event_id: 0|1} for turns with a non-NULL thinking_state."""
    c = connect()
    try:
        if session_id is None:
            rows = c.execute(
                "SELECT event_id, thinking_state FROM chat_turns "
                "WHERE thinking_state IS NOT NULL").fetchall()
        else:
            rows = c.execute(
                "SELECT t.event_id, t.thinking_state FROM chat_turns t "
                "JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.thinking_state IS NOT NULL",
                (session_id,)).fetchall()
        return {r[0]: r[1] for r in rows}
    finally:
        c.close()


def seq_for_event(event_id):  # 1068b
    """Spine seq for one event id, or None. Single indexed lookup."""
    c = connect()
    try:
        row = c.execute("SELECT seq FROM events WHERE id=?", (event_id,)).fetchone()
        return row[0] if row else None
    finally:
        c.close()


def load_folded_range(session_id, from_seq, to_seq):
    """patch811: shim -> store_compaction (one algorithm); the controller
    expand slot imports it from here."""
    from agentkern.store_compaction import load_folded_range as _lfr
    return _lfr(session_id, from_seq, to_seq)


def save_turns(messages, session_id):
    """Append any turns whose msg.id is not already stored. Append-only and
    idempotent. Returns the count newly inserted.

    patch57: two hardenings against the UNIQUE-constraint batch-abort that
    silently dropped conversations: (1) compaction summaries are owned by the
    summaries table (save_compaction_summary) — never routed here, and their
    event_ids are included in the existence snapshot so one can't be mistaken
    for an unsaved turn; (2) each turn inserts in its OWN try/except, so a
    single collision is logged and skipped, never aborting the batch."""
    c = connect()
    try:
        existing = {r[0] for r in c.execute(
            "SELECT event_id FROM chat_turns").fetchall()}
        try:
            existing |= {r[0] for r in c.execute(
                "SELECT event_id FROM summaries").fetchall()}
        except Exception:
            pass
        inserted = 0
        for msg in messages:
            mid = getattr(msg, "id", None)
            role = getattr(msg, "role", "")
            if role == "compaction":  # owned by the summaries table, not here
                continue
            if not mid or mid in existing:
                continue
            try:
                row_role, content, thinking, tcj, details = _row_from_message(msg)
                # Reuse the message uuid as the event id so persistence is
                # idempotent across runs and joins are stable.
                seq = next_seq(c)
                c.execute(
                    "INSERT INTO events(id, ts, seq, stream, type, session_id) "
                    "VALUES (?,?,?,?,?,?)",
                    (mid, _now(), seq, "chat",
                     "compaction" if row_role == "compaction" else "chat_turn",
                     session_id))
                _path = None
                if row_role == "tool_result":
                    try:
                        _tcid = (_json.loads(tcj or "{}") or {}).get("tool_call_id")
                    except Exception:
                        _tcid = None
                    _path = _derive_path_for_result(c, _tcid, session_id)
                c.execute(
                    "INSERT INTO chat_turns(event_id, role, content, thinking, "
                    "tool_calls_json, details, status, pinned, path) "
                    "VALUES (?,?,?,?,?,?, 'active', 0, ?)",
                    (mid, row_role, content, thinking, tcj, details, _path))
                existing.add(mid)
                inserted += 1
            except Exception as _e:
                try:
                    import logging
                    logging.warning("[save_turns] skipped id=%s: %s", str(mid)[:8], _e)
                except Exception:
                    pass
                continue
        c.commit()
        return inserted
    finally:
        c.close()


def rename_session(old_id, new_id):
    """Re-key a session to a new name (rldeck Option-1 named sessions,
    upstream). Session keying lives on events.session_id; chat_turns joins
    through events. Append-only spirit: re-key, never copy."""
    from agentkern.store_db import connect
    conn = connect()
    try:
        n = conn.execute("UPDATE events SET session_id=? WHERE session_id=?",
                         (new_id, old_id)).rowcount
        conn.execute("UPDATE OR IGNORE sessions SET id=? WHERE id=?",
                     (new_id, old_id))
        conn.commit()
        return n
    finally:
        conn.close()


def list_sessions():
    """Distinct session ids with turn counts + last activity (rldeck
    upstream). Joins chat_turns -> events for the session key."""
    from agentkern.store_db import connect
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT e.session_id, COUNT(*) AS turns, MAX(e.ts) AS last "
            "FROM chat_turns c JOIN events e ON e.id = c.event_id "
            "WHERE e.session_id IS NOT NULL "
            "GROUP BY e.session_id ORDER BY last DESC").fetchall()
        return [{"session_id": r[0], "turns": r[1], "last": r[2]} for r in rows]
    finally:
        conn.close()


def set_turn_status_range(event_id, status, session_id):
    """Hide/drop a WHOLE turn as a unit: from the clicked row's owning user
    prompt through to (not including) the next user row. Append-only overlay;
    strict <hi protects the neighbour; hi=None -> trailing tail only."""
    if status not in ("active", "dropped"):
        raise ValueError(f"bad status: {status}")
    c = connect()
    try:
        row = c.execute("SELECT seq FROM events WHERE id=?", (event_id,)).fetchone()
        if not row:
            return 0, []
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
        # patch218b: never split a skill span — extend [lo,hi) outward to
        # swallow any overlapping span so it hides as a unit (no orphaned
        # end_skill result on reload).
        try:
            for sp in skill_spans(session_id):
                f_ = sp.get("from_seq")
                t_ = sp.get("to_seq")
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
            cur = c.execute(
                "UPDATE chat_turns SET status=? WHERE event_id IN ("
                "  SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "  WHERE e.session_id=? AND e.seq>=?)",
                (status, session_id, lo))
        else:
            cur = c.execute(
                "UPDATE chat_turns SET status=? WHERE event_id IN ("
                "  SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "  WHERE e.session_id=? AND e.seq>=? AND e.seq<?)",
                (status, session_id, lo, hi))
        # patch220: return the affected event_ids so the caller can grey every
        # bubble of the turn live, not just the clicked one.
        if hi is None:
            _aff = [r[0] for r in c.execute(
                "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND e.seq>=?", (session_id, lo)).fetchall()]
        else:
            _aff = [r[0] for r in c.execute(
                "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND e.seq>=? AND e.seq<?",
                (session_id, lo, hi)).fetchall()]
        c.commit()
        try:  # patch364: in-place flip, no seq bump -> bust file memo
            from agentkern.store_files import invalidate_loaded_files_memo
            invalidate_loaded_files_memo(session_id)
        except Exception:
            pass
        return cur.rowcount, _aff
    finally:
        c.close()


def load_turns(session_id, include_hidden=False):
    """Rebuild the conversation in seq order. Default returns the FOLDED
    active view via load_active_context (the single assembler, so live-loop and
    restart-reload can't drift). include_hidden=True returns full raw history."""
    c = connect()
    try:
        if not include_hidden:
            return load_active_context(session_id)
        rows = c.execute(
            "SELECT t.event_id, t.role, t.content, t.thinking, "
            "       t.tool_calls_json, t.details, t.status "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id = ? ORDER BY e.seq ASC", (session_id,)).fetchall()
        return [_message_from_row(r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows]
    finally:
        c.close()


def set_turn_status(turn_id, status):
    """active|hidden|dropped. Append-only overlay — row stays, only the flag."""
    if status not in ("active", "dropped"):
        raise ValueError(f"bad status: {status}")
    c = connect()
    try:
        c.execute("UPDATE chat_turns SET status=? WHERE event_id=?", (status, turn_id))
        c.commit()
        try:  # patch364: in-place flip, no session_id here -> clear all
            from agentkern.store_files import invalidate_loaded_files_memo
            invalidate_loaded_files_memo()
        except Exception:
            pass
    finally:
        c.close()


def active_turn_ids(session_id):
    c = connect()
    try:
        return [r[0] for r in c.execute(
            "SELECT t.event_id FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()]
    finally:
        c.close()


def mark_out_of_context(turn_ids, session_id):
    """Fold raw turns into a summary: set in_context=0. Append-only — rows stay."""
    if not turn_ids:
        return 0
    c = connect()
    try:
        n = 0
        for tid in turn_ids:
            cur = c.execute("UPDATE chat_turns SET in_context=0 WHERE event_id=?", (tid,))
            n += cur.rowcount
        c.commit()
        try:  # patch364: in-place flip, no seq bump -> bust file memo
            from agentkern.store_files import invalidate_loaded_files_memo
            invalidate_loaded_files_memo(session_id)
        except Exception:
            pass
        return n
    finally:
        c.close()


# --- patch323: compaction family extracted to core/store_compaction.py.
# Re-export shims cover the _store.* handle, the _storeNN module aliases, and
# tool_registry's summary_manifest/rollup callers.
from agentkern.store_compaction import (
    save_compaction_turn, save_compaction_summary, _summary_message_from_row,
    load_active_context, context_diagnostics, active_summary_event_ids,
    summary_manifest, rollup_summaries, summaries_by_ranges, supersede_summaries,
    create_snapshot, list_snapshots, get_snapshot,
    restore_snapshot, active_restore_ceiling,    folded_turn_dom_ids,
)

# --- patch326: file/findings family extracted to core/store_files.py.
# The dead file_result_ids_in_context (orphaned 238d) was DROPPED, not moved.
from agentkern.store_files import (
    stage_or_load_file, evict_turns, restore_evicted, evicted_turn_ids,
    save_finding, active_finding_for_path, render_eviction_stub,
    tool_result_ids_for_path, loaded_files_in_context,
)

# --- patch325: skill-span family extracted to core/store_skills.py.
from agentkern.store_skills import (
    drop_skill_spans, stale_skill_body_spans, tool_result_ids_in_span,
    skill_spans, record_skill_start,
)

# --- patch322: destructive cleanup family extracted to core/store_cleanup.py
# (the §0.1 carve-out). delete_turns is L3 UI-only, not an agent tool.
from agentkern.store_cleanup import (
    drop_turns, _delete_eligible, delete_turns, collect_dropped, context_manifest,
)


def _current_seq_value(session_id):
    # patch281: O(1) read of the seq counter (memo-validity key).
    try:
        c = connect()
        try:
            return c.execute("SELECT value FROM seq_counter WHERE id = 0").fetchone()[0]
        finally:
            c.close()
    except Exception:
        return None


def coverage_diagnostics(session_id):
    """patch86: READ-ONLY post-fold coverage map. Never raises; on error returns
    {'error': ...}. Returns summaries (in_context=1, seq order), pairwise
    range overlaps, gaps between consecutive ranges, and tail/folded/evicted
    raw counts. Evicted (in_context=2) are counted apart so they're never
    reported as a gap."""
    c = connect()
    try:
        srows = c.execute(
            "SELECT s.covers_from_seq, s.covers_to_seq, COALESCE(s.level,1), e.seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "AND COALESCE(s.in_context,1) = 1 ORDER BY e.seq ASC", (session_id,)).fetchall()
        summaries = [(r[0], r[1], r[2], r[3]) for r in srows]

        overlaps = []
        ranges = [(f, t) for (f, t, _l, _s) in summaries if f is not None and t is not None]
        for i in range(len(ranges)):
            for j in range(i + 1, len(ranges)):
                a_f, a_t = ranges[i]
                b_f, b_t = ranges[j]
                if a_f <= b_t and b_f <= a_t:
                    overlaps.append(((a_f, a_t), (b_f, b_t)))

        gaps = []
        sr = sorted(ranges, key=lambda x: x[0])
        for k in range(1, len(sr)):
            prev_to, next_from = sr[k - 1][1], sr[k][0]
            if next_from > prev_to + 1:
                gaps.append((prev_to, next_from))

        tail = c.execute(
            "SELECT COUNT(*) FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "AND COALESCE(t.in_context,1)=1", (session_id,)).fetchone()[0]
        folded = c.execute(
            "SELECT COUNT(*) FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "AND COALESCE(t.in_context,1)=0", (session_id,)).fetchone()[0]
        evicted = c.execute(
            "SELECT COUNT(*) FROM chat_turns t JOIN events e ON e.id=t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "AND COALESCE(t.in_context,1)=2", (session_id,)).fetchone()[0]

        return {"summaries": summaries, "overlaps": overlaps, "gaps": gaps,
                "tail": tail, "folded": folded, "evicted": evicted,
                "n_summaries": len(summaries)}
    except Exception as _e:
        return {"error": str(_e)}
    finally:
        c.close()


# 1093 type-alias (timeline s3.1 HARD rule): legacy persisted type strings map to
# current vocabulary at READ time - never a history rewrite. 'restore:<uuid>'
# payload wart collapses to 'restore'.
_TYPE_ALIAS_1093 = {
    "kb_note": "finding",
    "kb_distillate": "distillate",
    "kb_digest": "overview",
}

def alias_event_type(t):
    if not t:
        return t
    if t.startswith("restore:"):
        return "restore"
    return _TYPE_ALIAS_1093.get(t, t)

def _alias_rows_1093(rows):
    # rows: (id, ts, seq, stream, type, session_id) tuples; map col 4.
    return [r[:4] + (alias_event_type(r[4]),) + r[5:] for r in rows]
