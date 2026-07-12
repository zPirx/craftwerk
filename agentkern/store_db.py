"""Store DB base (patch329) — the spine's bottom layer.

connect / _migrate / next_seq / append_event + schema + _project_root / db_path /
_now / _has_fts5. Extracted from session_store so the store_* family + git_tools
import json as _json  # 403b: assistant/tool_result codec branches
import json as _json  # 403b: assistant/tool_result codec branches
import these FROM HERE, not back from session_store (kills the bottom-import
re-export cycle that ast.parse cannot catch, V9 §6). Imports NOTHING from
session_store — strict one-way base.
"""

import os
import sqlite3
import json as _json  # 403b: real import (403 landed inside the docstring)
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
    # all setters use CRAFTWERK_PROJECT_ROOT.
    root = os.environ.get("CRAFTWERK_PROJECT_ROOT") or "."
    return Path(root).resolve()


def db_path() -> Path:
    # H4: host override - rldeck points this at data/db/autopilot_store.db.
    _ovr = os.environ.get("AGENTKERN_DB_PATH")
    if _ovr:
        return Path(_ovr).resolve()
    from agentkern.config import dc_dir as _dc665
    return _dc665(_project_root()) / DB_FILENAME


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

-- findings (was KB notes). relates_to_paths is the invalidation link; status supports
-- append-only supersession.
CREATE TABLE IF NOT EXISTS findings(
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
CREATE INDEX IF NOT EXISTS idx_kb_status ON findings(status);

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

CREATE TABLE IF NOT EXISTS discipline(
    event_id TEXT PRIMARY KEY,
    rule TEXT NOT NULL,
    mechanism TEXT NOT NULL,        -- gate|habit|insight|skill-scaffold
    phase TEXT,
    scope TEXT,                     -- plain TEXT, NO CHECK (s3.1: tool:<name> later)
    surface TEXT,                   -- patch|shell|both (s4.5 two-surface)
    trigger_op TEXT,
    trigger_pattern TEXT,
    "check" TEXT,
    maturity TEXT DEFAULT 'raw',
    enforcement TEXT DEFAULT 'advisory',  -- born advisory (s3.1)
    trigger_semantic TEXT,
    source_refs TEXT,
    status TEXT DEFAULT 'active',
    supersedes TEXT
);

"""

_FTS_SCHEMA = """
-- Standalone content table (contentless external-content FTS avoided to keep
-- writes simple under the append-only model). One row per searchable item.
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
    event_id UNINDEXED,
    kind     UNINDEXED,   -- 'chat'|'commit'|'summary'|'finding'|'document'
    title,
    body
);
"""


def _set_user_version(conn: sqlite3.Connection, v: int) -> None:
    conn.execute(f"PRAGMA user_version = {int(v)}")


def get_user_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


_ensured_paths = set()  # patch553: schema-ensure ONCE per db_path per process


def connect() -> sqlite3.Connection:
    """Open (creating if needed) the store; ensure schema once per process.
    patch553: executescript+_migrate+version cost ~200ms and ran on EVERY
    connect (6x per panel refresh = the 1s freeze). Keyed by path so G3
    tempdir stores and test tmp-copies each get their own ensure pass."""
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)  # patch565: BEFORE connect - 553 ordered it after, breaking every fresh path (tests, new projects)
    conn = sqlite3.connect(p)
    sp = str(p)
    if sp not in _ensured_paths:
        conn.executescript(_SCHEMA)
        if _has_fts5(conn):
            conn.executescript(_FTS_SCHEMA)
        _migrate(conn)
        if get_user_version(conn) < 34:  # 1072 (33: K7 rename)
            _set_user_version(conn, 34)
        conn.commit()
        _ensured_paths.add(sp)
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
    if "thinking_state" not in cols:  # 1072: per-turn CoT drop/keep (NULL/0/1)
        conn.execute("ALTER TABLE chat_turns ADD COLUMN thinking_state INTEGER")
    scols = {r[1] for r in conn.execute("PRAGMA table_info(summaries)").fetchall()}
    if "in_context" not in scols:  # patch54a: same fold axis on summaries
        conn.execute("ALTER TABLE summaries ADD COLUMN in_context INTEGER DEFAULT 1")
    # K7c (983): rename kb_notes -> findings. TRAP: the DDL executescript above
    # runs CREATE TABLE IF NOT EXISTS findings on EVERY connect, so on an
    # un-migrated store `findings` already exists (empty) and a naive
    # "findings not in tables" guard would skip the rename, orphaning kb_notes.
    # Fix: if kb_notes exists, drop the empty findings shadow, then rename.
    _tnames = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "kb_notes" in _tnames:
        _fcount = 0
        if "findings" in _tnames:
            _fcount = conn.execute("SELECT COUNT(*) FROM findings").fetchone()[0]
        if _fcount == 0:
            if "findings" in _tnames:
                conn.execute("DROP TABLE findings")   # empty DDL shadow
            conn.execute("ALTER TABLE kb_notes RENAME TO findings")
        # else: findings already has real rows -> migration already done a
        # different way; leave both, surface via the guard below (should not happen).
    fcols = {r[1] for r in conn.execute("PRAGMA table_info(findings)").fetchall()}
    if "skill" not in fcols:       # patch101: which skill produced a finding
        conn.execute("ALTER TABLE findings ADD COLUMN skill TEXT")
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
    # K7b (982): retire kind='kb' -> 'finding' in the FTS index (UNINDEXED col,
    # UPDATE-safe). Idempotent: second run matches 0 rows. Keeps saved findings
    # visible after the vocabulary rename.
    conn.execute("UPDATE search_index SET kind='finding' WHERE kind='kb'")



    # 1127: discipline table - version 35 gated on ROWCOUNT never existence (#983):
    # the DDL executescript pre-creates an empty discipline on every
    # connect; existence proves nothing. Version bump is unconditional
    # (new table, additive); the SEED patch checks rowcount==0 itself.
    if get_user_version(conn) < 35:
        _set_user_version(conn, 35)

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


# --- patch451: pending_tasks primitives (G2-6) ---
def add_pending_task(conn, kind, payload, session_id=None):
    """Append spine event + pending_tasks row (same transaction; caller commits)."""
    eid, seq = append_event(conn, "session", "pending_task", session_id)
    conn.execute(
        "INSERT INTO pending_tasks(event_id, kind, payload_json) VALUES (?,?,?)",
        (eid, kind, _json.dumps(payload)))
    return eid, seq


def set_pending_task_status(conn, event_id, status):
    conn.execute("UPDATE pending_tasks SET status=? WHERE event_id=?",
                 (status, event_id))


# --- patch456: pending_tasks read primitive (F10) ---
def list_pending_tasks(conn, kind=None, status="pending"):
    """Rows as dicts, seq order. kind/status None = no filter."""
    q = ("SELECT p.event_id, p.kind, p.payload_json, p.status, e.seq "
         "FROM pending_tasks p JOIN events e ON e.id = p.event_id")
    cond, args = [], []
    if kind is not None:
        cond.append("p.kind=?"); args.append(kind)
    if status is not None:
        cond.append("p.status=?"); args.append(status)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY e.seq"
    return [{"event_id": r[0], "kind": r[1], "payload_json": r[2],
             "status": r[3], "seq": r[4]} for r in conn.execute(q, args)]


# --- 403: row<->message codecs lifted from session_store (base home) ---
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

def _message_from_row(turn_id, role, content, thinking, tcj, details):
    """Inverse of _row_from_message — rebuild the agent_types dataclass."""
    from agentkern.agent_types import (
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

