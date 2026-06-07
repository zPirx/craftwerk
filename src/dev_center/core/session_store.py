"""Session Store — the persistence spine for Dev-Center (patch27).

Owns ONE SQLite DB (`<project>/.dev_center/session_store.db`) built on an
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

DB_FILENAME = "session_store.db"


def _project_root() -> Path:
    # Legacy RLDECK_PROJECT_ROOT fallback retained for old launchers; drop once
    # all setters use DEV_CENTER_PROJECT_ROOT.
    root = os.environ.get("DEV_CENTER_PROJECT_ROOT") or "."
    return Path(root).resolve()


def db_path() -> Path:
    return _project_root() / ".dev_center" / DB_FILENAME


def _now() -> str:
    return datetime.now(UTC).isoformat()


_FTS5_CACHE = None
def _has_fts5(conn: sqlite3.Connection) -> bool:
    # patch295: probe ONCE, cache. Was CREATE+DROP on every connect() (app tax).
    global _FTS5_CACHE
    if _FTS5_CACHE is not None:
        return _FTS5_CACHE
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_probe USING fts5(x)")
        conn.execute("DROP TABLE IF EXISTS _fts5_probe")
        _FTS5_CACHE = True
    except sqlite3.OperationalError:
        _FTS5_CACHE = False
    return _FTS5_CACHE


_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS seq_counter(
    id      INTEGER PRIMARY KEY CHECK (id = 0),
    value   INTEGER NOT NULL
);
INSERT OR IGNORE INTO seq_counter(id, value) VALUES (0, 0);

-- THE SPINE. Every recorded thing is a row here.
CREATE TABLE IF NOT EXISTS events(
    id          TEXT PRIMARY KEY,
    ts          TEXT NOT NULL,
    seq         INTEGER NOT NULL UNIQUE,
    stream      TEXT NOT NULL,   -- 'fs' | 'chat' | 'session'
    type        TEXT NOT NULL,
    session_id  TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_seq      ON events(seq);
CREATE INDEX IF NOT EXISTS idx_events_stream   ON events(stream);
CREATE INDEX IF NOT EXISTS idx_events_type     ON events(type);
CREATE INDEX IF NOT EXISTS idx_events_session  ON events(session_id);

CREATE TABLE IF NOT EXISTS sessions(
    id          TEXT PRIMARY KEY,
    started_at  TEXT,
    summary     TEXT
);

-- fs stream: a thin index over git (git is the source of truth for code
-- history). sha is nullable: patch27 records edits before commit-on-edit.
CREATE TABLE IF NOT EXISTS fs_commits(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    sha         TEXT,
    branch      TEXT,
    file_path   TEXT,
    original    TEXT,
    patch       TEXT,
    tool        TEXT,
    reverted    INTEGER DEFAULT 0,
    chat_seq    INTEGER  -- seq of the chat turn that caused this edit
);
CREATE INDEX IF NOT EXISTS idx_fs_commits_path ON fs_commits(file_path);

-- chat stream: append-only. status/pinned/in_context are the assembly flags;
-- raw turns are NEVER deleted (except user L3, store_cleanup).
CREATE TABLE IF NOT EXISTS chat_turns(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    role            TEXT,            -- user|assistant|tool_result|compaction
    content         TEXT,
    thinking        TEXT,
    tool_calls_json TEXT,
    details         TEXT,            -- UI-only; stripped from LLM context
    status          TEXT DEFAULT 'active',  -- active|hidden|dropped (user axis)
    pinned          INTEGER DEFAULT 0,
    path            TEXT             -- patch282: file path for a file-read tool_result
);

CREATE TABLE IF NOT EXISTS summaries(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    stream          TEXT,
    level           INTEGER DEFAULT 1,   -- 0 raw | 1 segment | 2 rollup | 3 digest
    covers_from_seq INTEGER,
    covers_to_seq   INTEGER,
    body            TEXT,
    supersedes_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_summaries_cover
    ON summaries(stream, covers_from_seq, covers_to_seq);

-- KB notes. relates_to_paths is the invalidation link; status supports
-- append-only supersession.
CREATE TABLE IF NOT EXISTS kb_notes(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    title           TEXT,
    body            TEXT,
    source_from_seq INTEGER,
    source_to_seq   INTEGER,
    relates_to_paths TEXT,                   -- JSON list of paths
    tags            TEXT,
    status          TEXT DEFAULT 'active',   -- active|superseded|dropped
    supersedes      TEXT                     -- event_id of replaced note
);
CREATE INDEX IF NOT EXISTS idx_kb_status ON kb_notes(status);

-- Snapshots: a labeled instant = pointers per stream + a manifest.
CREATE TABLE IF NOT EXISTS snapshots(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    name            TEXT,
    created_by      TEXT,            -- auto_close|manual|pre_roadmap|end_session
    chat_until_seq  INTEGER,
    fs_sha          TEXT,
    manifest_json   TEXT
);

CREATE TABLE IF NOT EXISTS pending_diffs(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    file_path   TEXT,
    original    TEXT,
    proposed    TEXT,
    tool        TEXT,
    status      TEXT DEFAULT 'deferred'  -- deferred|applied|discarded
);

-- pending_tasks = runtime CONTINUATIONS (~one session); distinct from the
-- future `tasks` table (intent/goals, spans weeks). payload is re-dispatch
-- data, NOT a live callback.
CREATE TABLE IF NOT EXISTS pending_tasks(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    kind        TEXT,
    payload_json TEXT,
    status      TEXT DEFAULT 'pending'   -- pending|done|failed|dismissed
);

CREATE TABLE IF NOT EXISTS documents(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    kind        TEXT,            -- roadmap|summary|digest|...
    path        TEXT,
    body        TEXT
);

-- patch194a: skill_start detail (the bare spine event can't carry these).
-- The matching skill_end stays a bare event; skill_spans() pairs them.
CREATE TABLE IF NOT EXISTS skill_spans(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    name            TEXT,
    write_authority TEXT,
    relative_path   TEXT
);
"""

_FTS_SCHEMA = """
-- Standalone content table (contentless external-content FTS avoided to keep
-- writes simple under the append-only model). One row per searchable item.
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
    event_id UNINDEXED,
    kind     UNINDEXED,   -- 'chat'|'commit'|'summary'|'kb'|'document'
    title,
    body
);
"""


def _set_user_version(conn: sqlite3.Connection, v: int) -> None:
    conn.execute(f"PRAGMA user_version = {int(v)}")


def get_user_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def connect() -> sqlite3.Connection:
    """Open (creating if needed) the store and ensure schema. Idempotent."""
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.executescript(_SCHEMA)
    if _has_fts5(conn):
        conn.executescript(_FTS_SCHEMA)
    _migrate(conn)
    if get_user_version(conn) < 31:
        _set_user_version(conn, 31)
    conn.commit()
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Idempotent, additive migrations — only ADD NULL-defaulted columns,
    guarded by a table_info check so re-running is a no-op. Per-column patch
    refs are the audit trail; keep them."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(chat_turns)").fetchall()}
    if "token_count" not in cols:  # patch30b-pre: lazy exact/calibrated count
        conn.execute("ALTER TABLE chat_turns ADD COLUMN token_count INTEGER")
    if "in_context" not in cols:   # patch35: orthogonal compaction-fold axis
        conn.execute("ALTER TABLE chat_turns ADD COLUMN in_context INTEGER DEFAULT 1")
    if "evict_stub" not in cols:   # patch100: stub shown when in_context=2
        conn.execute("ALTER TABLE chat_turns ADD COLUMN evict_stub TEXT")
    scols = {r[1] for r in conn.execute("PRAGMA table_info(summaries)").fetchall()}
    if "in_context" not in scols:  # patch54a: same fold axis on summaries
        conn.execute("ALTER TABLE summaries ADD COLUMN in_context INTEGER DEFAULT 1")
    kcols = {r[1] for r in conn.execute("PRAGMA table_info(kb_notes)").fetchall()}
    if "skill" not in kcols:       # patch101: which skill produced a finding
        conn.execute("ALTER TABLE kb_notes ADD COLUMN skill TEXT")
    # patch282 (schema 30->31): persist file-read path on the tool_result row so
    # loaded_files_in_context is an indexed SELECT, not an O(history) JSON walk.
    # Backfill via the shared derive helper (same algorithm as the write site).
    if "path" not in cols:
        conn.execute("ALTER TABLE chat_turns ADD COLUMN path TEXT")
        import json as _j282
        trows = conn.execute(
            "SELECT t.event_id, t.tool_calls_json, e.session_id "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE t.role='tool_result'").fetchall()
        for (eid, payload, sid) in trows:
            try:
                tcid = (_j282.loads(payload or "{}") or {}).get("tool_call_id")
            except Exception:
                tcid = None
            pth = _derive_path_for_result(conn, tcid, sid)
            if pth:
                conn.execute("UPDATE chat_turns SET path=? WHERE event_id=?", (pth, eid))


def next_seq(conn: sqlite3.Connection) -> int:
    """Allocate the next monotonic seq. MUST be called in the same txn as the
    event insert so the clock can't skip or collide."""
    conn.execute("UPDATE seq_counter SET value = value + 1 WHERE id = 0")
    return conn.execute("SELECT value FROM seq_counter WHERE id = 0").fetchone()[0]


def append_event(conn: sqlite3.Connection, stream: str, type_: str,
                 session_id: str | None = None) -> tuple[str, int]:
    """Append one spine event, return (event_id, seq). Caller writes the
    matching detail-table row in the same transaction."""
    eid = str(uuid.uuid4())
    seq = next_seq(conn)
    conn.execute(
        "INSERT INTO events(id, ts, seq, stream, type, session_id) VALUES (?,?,?,?,?,?)",
        (eid, _now(), seq, stream, type_, session_id),
    )
    return eid, seq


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
        root = _project_root()
        ensure_repo(root)
        ensure_shadow_branch(root, session_id)
    except Exception:
        pass
    return session_id


def timeline(conn: sqlite3.Connection, limit: int = 200, stream: str | None = None):
    """Unified activity timeline: spine rows newest-first, optionally one stream."""
    if stream:
        return conn.execute(
            "SELECT id, ts, seq, stream, type, session_id FROM events "
            "WHERE stream = ? ORDER BY seq DESC LIMIT ?", (stream, limit)).fetchall()
    return conn.execute(
        "SELECT id, ts, seq, stream, type, session_id FROM events "
        "ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()


# --- patch308: git layer extracted to core/git_tools.py (D3). Re-export shims
# keep _migrate + backup.py callers byte-for-byte; git_tools imports
# _project_root/connect back from here (one-way, no cycle).
from dev_center.core.git_tools import (
    git_available, _git, is_git_repo, ensure_repo, shadow_branch_name,
    ensure_shadow_branch, _git_commit_file, commit_edit,
)


# --- patch29: chat store ---
import json as _json


def _serialize_tool_calls(tool_calls):
    out = []
    for tc in tool_calls or []:
        out.append({
            "id": getattr(tc, "id", ""),
            "name": getattr(tc, "name", ""),
            "args": getattr(tc, "args", {}) or {},
            "index": getattr(tc, "index", 0),
        })
    return _json.dumps(out)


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


def _message_from_row(turn_id, role, content, thinking, tcj, details):
    """Inverse of _row_from_message — rebuild the agent_types dataclass."""
    from dev_center.core.agent_types import (
        UserMessage, AssistantMessage, ToolResultMessage,
        CompactionMessage, ToolCall,
    )
    if role == "user":
        return UserMessage(content=content or "", id=turn_id)
    if role == "assistant":
        calls = []
        for d in _json.loads(tcj or "[]"):
            calls.append(ToolCall(
                id=d.get("id", ""), name=d.get("name", ""),
                args=d.get("args", {}) or {}, index=d.get("index", 0)))
        return AssistantMessage(content=content or "", thinking=thinking,
                                tool_calls=calls, id=turn_id)
    if role == "tool_result":
        p = _json.loads(tcj or "{}")
        return ToolResultMessage(
            tool_call_id=p.get("tool_call_id", ""),
            content=content or "", is_error=bool(p.get("is_error", False)),
            details=details, id=turn_id)
    if role == "compaction":
        p = _json.loads(tcj or "{}")
        return CompactionMessage(
            summary=content or "",
            first_kept_entry_id=p.get("first_kept_entry_id", ""),
            read_files=p.get("read_files", []),
            modified_files=p.get("modified_files", []),
            id=turn_id)
    return UserMessage(content=content or "", id=turn_id)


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


def set_turn_status_range(event_id, status, session_id):
    """Hide/drop a WHOLE turn as a unit: from the clicked row's owning user
    prompt through to (not including) the next user row. Append-only overlay;
    strict <hi protects the neighbour; hi=None -> trailing tail only."""
    if status not in ("active", "hidden", "dropped"):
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
    if status not in ("active", "hidden", "dropped"):
        raise ValueError(f"bad status: {status}")
    c = connect()
    try:
        c.execute("UPDATE chat_turns SET status=? WHERE event_id=?", (status, turn_id))
        c.commit()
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
        return n
    finally:
        c.close()


# --- patch323: compaction family extracted to core/store_compaction.py.
# Re-export shims cover the _store.* handle, the _storeNN module aliases, and
# tool_registry's summary_manifest/rollup callers.
from dev_center.core.store_compaction import (
    save_compaction_turn, save_compaction_summary, _summary_message_from_row,
    load_active_context, context_diagnostics, active_summary_event_ids,
    summary_manifest, rollup_summaries, summaries_by_ranges, supersede_summaries,
)

# --- patch326: file/findings family extracted to core/store_files.py.
# The dead file_result_ids_in_context (orphaned 238d) was DROPPED, not moved.
from dev_center.core.store_files import (
    stage_or_load_file, evict_turns, restore_evicted, evicted_turn_ids,
    save_finding, active_finding_for_path, render_eviction_stub,
    tool_result_ids_for_path, loaded_files_in_context,
)

# --- patch325: skill-span family extracted to core/store_skills.py.
from dev_center.core.store_skills import (
    drop_skill_spans, stale_skill_body_spans, tool_result_ids_in_span,
    skill_spans, record_skill_start,
)

# --- patch322: destructive cleanup family extracted to core/store_cleanup.py
# (the §0.1 carve-out). delete_turns is L3 UI-only, not an agent tool.
from dev_center.core.store_cleanup import (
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
