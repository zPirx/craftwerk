"""Unified Session Store — the single persistence spine for Dev-Center.

Introduced in patch 27. This module owns ONE SQLite database
(`<project>/.dev_center/session_store.db`) built around an event spine:

    events(id, ts, seq, stream, type, session_id)

Every recorded thing is an `events` row; detail tables reference it via
`event_id`. A single monotonic `seq` counter gives one clock across all
three streams (fs / chat / session), so the unified activity timeline is
just `SELECT ... FROM events ORDER BY seq`.

DESIGN PRINCIPLE (load-bearing): the log is append-only. Features that
look destructive (delete a message, compact context, supersede a wrong
knowledge note) are implemented as appended state-change events + flags
that assembly/queries respect — never as row mutation or deletion.

Patch 27 creates the full schema but only wires the `fs` stream (through
the backup.py shim). Chat, summaries, snapshots, etc. get their tables
now and their consumers in later patches.
"""

import os
import sqlite3
import uuid
from datetime import datetime
try:
    from datetime import UTC  # py3.11+
except ImportError:
    from datetime import timezone as _tz  # noqa: F401 — 3.9 floor shim
    UTC = _tz.utc
from pathlib import Path

DB_FILENAME = "session_store.db"


def _project_root() -> Path:
    # Accept the current name first; fall back to the legacy rldeck-era name
    # (kept for compatibility with launchers that still set it). Migrate the
    # setter to DEV_CENTER_PROJECT_ROOT, then drop RLDECK_PROJECT_ROOT.
    root = (os.environ.get("DEV_CENTER_PROJECT_ROOT")
            or ".")
    return Path(root).resolve()


def db_path() -> Path:
    """Path to the active project's session store. Each project gets its
    own store under .dev_center/ — never under any legacy user/ tree."""
    return _project_root() / ".dev_center" / DB_FILENAME


def _now() -> str:
    return datetime.now(UTC).isoformat()


# ---------------------------------------------------------------------------
# FTS5 capability probe. Some Python sqlite builds lack FTS5; the store must
# still work (search just becomes a slower LIKE fallback in a later patch).
# ---------------------------------------------------------------------------
_FTS5_CACHE = None
def _has_fts5(conn: sqlite3.Connection) -> bool:
    # patch295: probe ONCE, cache. Was CREATE+DROP on every connect() (app-wide tax).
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


# ---------------------------------------------------------------------------
# Schema.
# ---------------------------------------------------------------------------
_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- The single counter that issues monotonic seq values across all streams.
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
    type        TEXT NOT NULL,   -- 'edit','chat_turn','compaction','snapshot',...
    session_id  TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_seq      ON events(seq);
CREATE INDEX IF NOT EXISTS idx_events_stream   ON events(stream);
CREATE INDEX IF NOT EXISTS idx_events_type     ON events(type);
CREATE INDEX IF NOT EXISTS idx_events_session  ON events(session_id);

-- Sessions (replaces the legacy `sessions` table, same conceptual role).
CREATE TABLE IF NOT EXISTS sessions(
    id          TEXT PRIMARY KEY,
    started_at  TEXT,
    summary     TEXT
);

-- fs stream: a thin index over git. Git is the source of truth for code
-- history; this table only joins a commit to its spine event + chat turn.
-- `sha` is nullable because patch 27 records edits before commit-on-edit
-- (patch 28) exists; patch 28 backfills/sets it.
CREATE TABLE IF NOT EXISTS fs_commits(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    sha         TEXT,
    branch      TEXT,
    file_path   TEXT,
    original    TEXT,    -- retained for the transition period / revert
    patch       TEXT,
    tool        TEXT,
    reverted    INTEGER DEFAULT 0,
    chat_seq    INTEGER  -- seq of the chat turn that caused this edit
);
CREATE INDEX IF NOT EXISTS idx_fs_commits_path ON fs_commits(file_path);

-- chat stream: append-only conversation. status/pinned are the assembly
-- flags (delete button, context restore). Raw turns are NEVER deleted.
CREATE TABLE IF NOT EXISTS chat_turns(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    role            TEXT,            -- user|assistant|tool_result
    content         TEXT,
    thinking        TEXT,
    tool_calls_json TEXT,
    details         TEXT,            -- UI-only; stripped from LLM context
    status          TEXT DEFAULT 'active',  -- active|hidden|dropped
    pinned          INTEGER DEFAULT 0,      -- force raw into context
    path            TEXT                    -- patch282: file path for a file-read tool_result (NULL otherwise)
);

-- The summary pyramid. level 0 = raw region, 1 = session compaction,
-- 2 = session summary, 3 = project digest, ... Each summary covers a
-- seq range on a stream and may supersede lower summaries.
CREATE TABLE IF NOT EXISTS summaries(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    stream          TEXT,
    level           INTEGER DEFAULT 1,
    covers_from_seq INTEGER,
    covers_to_seq   INTEGER,
    body            TEXT,
    supersedes_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_summaries_cover
    ON summaries(stream, covers_from_seq, covers_to_seq);

-- Knowledge base notes: agent-extracted durable facts, with provenance.
-- relates_to_paths is the invalidation link (note tied to files that may
-- later change). status supports append-only supersession.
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

-- Snapshots: a labeled instant = pointers on each stream + a manifest.
CREATE TABLE IF NOT EXISTS snapshots(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),
    name            TEXT,
    created_by      TEXT,            -- auto_close|manual|pre_roadmap|end_session
    chat_until_seq  INTEGER,
    fs_sha          TEXT,            -- git checkout target on restore
    manifest_json   TEXT             -- presets, open files, pending state
);

-- Deferred diffs that survive restart. status drives the queue.
CREATE TABLE IF NOT EXISTS pending_diffs(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    file_path   TEXT,
    original    TEXT,
    proposed    TEXT,
    tool        TEXT,
    status      TEXT DEFAULT 'deferred'  -- deferred|applied|discarded
);

-- Persistent pending tasks: workflow phases + deferred confirmations.
CREATE TABLE IF NOT EXISTS pending_tasks(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    kind        TEXT,            -- workflow_phase|confirmation|...
    payload_json TEXT,           -- re-dispatch data (NOT a live callback)
    status      TEXT DEFAULT 'pending'   -- pending|done|failed|dismissed
);

-- Generated documents (roadmaps/summaries): file-backed, indexed here.
CREATE TABLE IF NOT EXISTS documents(
    event_id    TEXT PRIMARY KEY REFERENCES events(id),
    kind        TEXT,            -- roadmap|summary|...
    path        TEXT,            -- .dev_center/knowledge/<file>.md
    body        TEXT
);

-- patch194a: skill span detail. Hangs off the skill_start spine event so a
-- span carries its name + write_authority (the bare event row didn't). The
-- matching skill_end stays a bare spine event; skill_spans() pairs them by
-- seq order. Append-only: one row per activation, never mutated.
CREATE TABLE IF NOT EXISTS skill_spans(
    event_id        TEXT PRIMARY KEY REFERENCES events(id),  -- the skill_start event
    name            TEXT,
    write_authority TEXT,
    relative_path   TEXT
);
"""

_FTS_SCHEMA = """
-- Full-text search over the human-readable bodies in the store. This is a
-- standalone content table we write into from the app layer (contentless
-- external-content FTS is deliberately avoided to keep writes simple and
-- robust across the append-only model). One row per searchable item.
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
    """Open (creating if needed) the session store and ensure the schema
    exists. Idempotent: safe to call on every process start."""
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
    """Idempotent, additive schema migrations. Append-only-safe: we only
    ADD columns (NULL-defaulted), never alter or drop. Guarded by a
    PRAGMA table_info check so re-running is a no-op.

    patch30b-pre: chat_turns.token_count INTEGER — the exact (or
    calibrated) token count for a turn, filled lazily at turn-finish.
    NULL means not-yet-counted."""
    cols = {r[1] for r in conn.execute(
        "PRAGMA table_info(chat_turns)").fetchall()}
    if "token_count" not in cols:
        conn.execute("ALTER TABLE chat_turns ADD COLUMN token_count INTEGER")
    # patch35: orthogonal compaction-fold axis (distinct from status).
    if "in_context" not in cols:
        conn.execute("ALTER TABLE chat_turns ADD COLUMN in_context INTEGER DEFAULT 1")
    # patch100: eviction stub. When in_context=2 (evicted) the assembler emits
    # this short stub in place of the (untouched) raw content. NULL until a
    # turn is evicted. Append-only: original content is never overwritten.
    if "evict_stub" not in cols:
        conn.execute("ALTER TABLE chat_turns ADD COLUMN evict_stub TEXT")
    # patch54a: summaries get the same in_context axis so level-1 (and later
    # level-2 checkpoints) can be folded/recovered like raw turns.
    scols = {r[1] for r in conn.execute(
        "PRAGMA table_info(summaries)").fetchall()}
    if "in_context" not in scols:
        conn.execute("ALTER TABLE summaries ADD COLUMN in_context INTEGER DEFAULT 1")
    # patch101: which skill produced a finding (the recorded gap — skills were
    # injected into the prompt but never linked to the turn/finding). Additive.
    kcols = {r[1] for r in conn.execute(
        "PRAGMA table_info(kb_notes)").fetchall()}
    if "skill" not in kcols:
        conn.execute("ALTER TABLE kb_notes ADD COLUMN skill TEXT")
    # patch282: persist file-read path on the tool_result row (schema 30->31) so
    # loaded_files_in_context is an indexed SELECT, not an O(history) JSON walk.
    # Backfill existing rows via the shared derive helper (same algorithm as the
    # write site) so old and new rows are byte-identical. Idempotent.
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
                conn.execute("UPDATE chat_turns SET path=? WHERE event_id=?",
                             (pth, eid))


def next_seq(conn: sqlite3.Connection) -> int:
    """Allocate the next monotonic seq. Must be called inside the same
    transaction as the event insert so the clock can't skip or collide."""
    conn.execute("UPDATE seq_counter SET value = value + 1 WHERE id = 0")
    return conn.execute("SELECT value FROM seq_counter WHERE id = 0").fetchone()[0]


def append_event(conn: sqlite3.Connection, stream: str, type_: str,
                 session_id: str | None = None) -> tuple[str, int]:
    """Append one spine event and return (event_id, seq). The caller writes
    the matching detail-table row in the same transaction."""
    eid = str(uuid.uuid4())
    seq = next_seq(conn)
    conn.execute(
        "INSERT INTO events(id, ts, seq, stream, type, session_id) "
        "VALUES (?,?,?,?,?,?)",
        (eid, _now(), seq, stream, type_, session_id),
    )
    return eid, seq


def ensure_session(session_id: str):
    """patch134: idempotent bootstrap for a (possibly hardcoded) session id.

    Inserts the `sessions` row if absent — backfilling a parent for turns that
    were persisted under this id before the row existed — and lays the git
    groundwork (init repo, ignore .dev_center/, create the shadow branch).
    Safe to call on every app open. Returns session_id.

    This is the deterministic sibling of new_session(): new_session() mints a
    random id; ensure_session() adopts a caller-supplied stable one (qt_session).
    """
    if not session_id:
        return session_id
    c = connect()
    try:
        c.execute("INSERT OR IGNORE INTO sessions(id, started_at, summary) "
                  "VALUES (?,?,?)", (session_id, _now(), ""))
        c.commit()
    finally:
        c.close()
    # Git groundwork — no-op if git is absent or already initialized.
    try:
        root = _project_root()
        ensure_repo(root)
        ensure_shadow_branch(root, session_id)
    except Exception:
        pass
    return session_id


def timeline(conn: sqlite3.Connection, limit: int = 200,
             stream: str | None = None):
    """The unified activity timeline: spine rows newest-first, optionally
    filtered to one stream. The Project Hub's default lens."""
    if stream:
        return conn.execute(
            "SELECT id, ts, seq, stream, type, session_id FROM events "
            "WHERE stream = ? ORDER BY seq DESC LIMIT ?",
            (stream, limit),
        ).fetchall()
    return conn.execute(
        "SELECT id, ts, seq, stream, type, session_id FROM events "
        "ORDER BY seq DESC LIMIT ?",
        (limit,),
    ).fetchall()


# ===========================================================================
# GIT FOUNDATION
# Detect git, init the project repo if needed, and ensure the agent's
# shadow branch exists. Commit-on-edit is patch 28 — this only lays ground.
# ===========================================================================
import shutil as _shutil
import subprocess


def git_available() -> bool:
    return _shutil.which("git") is not None


def _git(args, cwd: Path, check=False):
    return subprocess.run(
        ["git", *args], cwd=str(cwd),
        capture_output=True, text=True, check=check,
    )


def is_git_repo(root: Path) -> bool:
    if not git_available():
        return False
    r = _git(["rev-parse", "--is-inside-work-tree"], root)
    return r.returncode == 0 and r.stdout.strip() == "true"


def ensure_repo(root: Path) -> bool:
    """Init a git repo at `root` if one does not already exist. Also make
    sure .dev_center/ is git-ignored so the store/db never gets committed.
    Returns True if a repo is present afterwards."""
    if not git_available():
        return False
    if not is_git_repo(root):
        _git(["init"], root)
    # patch134b: set identity UNCONDITIONALLY (idempotent, local scope). The
    # old code gated this behind `not is_git_repo`, so a pre-existing repo with
    # an UNBORN HEAD (no commits, no identity) silently skipped it -> every
    # commit_edit failed with "Author identity unknown" (rc 128). Setting it
    # every call is safe and fixes commit-on-edit.
    _git(["config", "user.email", "agent@dev-center.local"], root)
    _git(["config", "user.name", "Dev-Center Agent"], root)
    gi = root / ".gitignore"
    line = ".dev_center/"
    existing = gi.read_text(encoding="utf-8") if gi.exists() else ""
    if line not in existing.splitlines():
        with gi.open("a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(line + "\n")
    return is_git_repo(root)


def shadow_branch_name(session_id: str) -> str:
    return f"dev-center/session-{session_id}"


def ensure_shadow_branch(root: Path, session_id: str) -> str | None:
    """Create (without checking out) the agent's shadow branch for this
    session if the repo has at least one commit. On a brand-new repo with
    no commits yet, branch creation is deferred until the first commit
    (patch 28); we return the intended name regardless."""
    name = shadow_branch_name(session_id)
    if not is_git_repo(root):
        return None
    head = _git(["rev-parse", "--verify", "HEAD"], root)
    if head.returncode != 0:
        # No commits yet — nothing to branch from. Patch 28 will create the
        # branch at first commit. Return the name for callers/logging.
        return name
    exists = _git(["rev-parse", "--verify", name], root)
    if exists.returncode != 0:
        _git(["branch", name], root)
    return name


# --- patch28:commit_edit ---
def _git_commit_file(root: "Path", rel_path: str, branch: str, message: str):
    """Stage one file and commit it onto `branch` of the repo at `root`.
    Returns the new commit SHA, or None on any failure. Best-effort:
    never raises."""
    try:
        if not is_git_repo(root):
            if not ensure_repo(root):
                return None
        # Ensure we are on the shadow branch. If it doesn't exist yet
        # (deferred at patch 27 because there was no HEAD), create it now.
        head = _git(["rev-parse", "--verify", "HEAD"], root)
        if head.returncode == 0:
            exists = _git(["rev-parse", "--verify", branch], root)
            if exists.returncode != 0:
                _git(["branch", branch], root)
            cur = _git(["rev-parse", "--abbrev-ref", "HEAD"], root)
            if cur.stdout.strip() != branch:
                co = _git(["checkout", branch], root)
                if co.returncode != 0:
                    return None
        else:
            # No commits yet: create the branch by checking it out as
            # the first branch (git lets you do this on an unborn HEAD).
            _git(["checkout", "-b", branch], root)

        add = _git(["add", "--", rel_path], root)
        if add.returncode != 0:
            return None
        # Nothing staged (e.g. content identical) -> no commit, not an error.
        diff = _git(["diff", "--cached", "--quiet"], root)
        if diff.returncode == 0:
            return None
        commit = _git(["commit", "-m", message], root)
        if commit.returncode != 0:
            return None
        sha = _git(["rev-parse", "HEAD"], root)
        return sha.stdout.strip() if sha.returncode == 0 else None
    except Exception:
        return None


def commit_edit(event_id: str, file_path, session_id: str):
    """Commit a just-written file onto the session shadow branch and record
    the SHA on its fs_commits row. Best-effort; returns the SHA or None.

    `file_path` may be absolute or project-relative; the commit stages the
    path relative to the repo root."""
    try:
        root = _project_root()
        fp = Path(file_path)
        if fp.is_absolute():
            try:
                rel = str(fp.relative_to(root))
            except ValueError:
                rel = str(fp)
        else:
            rel = str(fp)

        branch = shadow_branch_name(session_id) if session_id else "dev-center/session-unknown"
        msg = (f"[dev-center] edit {rel}\n\n"
               f"event={event_id} session={session_id}")
        sha = _git_commit_file(root, rel, branch, msg)
        if sha:
            c = connect()
            try:
                c.execute(
                    "UPDATE fs_commits SET sha=?, branch=? WHERE event_id=?",
                    (sha, branch, event_id))
                c.commit()
            finally:
                c.close()
        return sha
    except Exception:
        return None


# --- patch29:chat_store ---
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
    """Map an agent_types dataclass to (role, content, thinking,
    tool_calls_json, details) for a chat_turns row. Role-specific fields
    are folded into these columns; CompactionMessage stores its summary in
    `content` and its extra fields in tool_calls_json (reused as a payload
    slot) so the row stays uniform."""
    role = getattr(msg, "role", "")
    if role == "user":
        return (role, getattr(msg, "content", ""), None, None, None)
    if role == "assistant":
        return (role, getattr(msg, "content", "") or "",
                getattr(msg, "thinking", None),
                _serialize_tool_calls(getattr(msg, "tool_calls", [])),
                None)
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
    # Unknown role: store what we can.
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
    read_file/search_file_content assistant call that produced it. ONE place;
    used by write-time persist, _migrate backfill, and the compute read. Returns
    str|None. Never raises."""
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
    idempotent: re-saving the same conversation inserts nothing new.
    Returns the number of turns newly inserted.

    patch57: TWO hardenings against the 'UNIQUE constraint failed: events.id'
    batch-abort that silently dropped conversations:
      (1) Compaction summaries are owned by the `summaries` table since 54a
          (save_compaction_summary writes their events row). They must NEVER be
          routed through save_turns. We skip any compaction/summary message AND
          include summaries.event_id in the existence snapshot, so a summary id
          can't be mistaken for an unsaved turn.
      (2) Each turn is inserted in its OWN try/except. A single collision logs
          and is skipped — it can never abort the rest of the batch (lesson #8b).
    """
    c = connect()
    try:
        existing = {r[0] for r in c.execute(
            "SELECT event_id FROM chat_turns").fetchall()}
        # patch57: summaries also own event ids — never re-insert them.
        try:
            existing |= {r[0] for r in c.execute(
                "SELECT event_id FROM summaries").fetchall()}
        except Exception:
            pass
        inserted = 0
        for msg in messages:
            mid = getattr(msg, "id", None)
            role = getattr(msg, "role", "")
            # patch57: compaction summaries are persisted by the summaries
            # table, not here. Skip them unconditionally.
            if role == "compaction":
                continue
            if not mid or mid in existing:
                continue
            try:
                row_role, content, thinking, tcj, details = _row_from_message(msg)
                # Reuse the message's own uuid as the event id so persistence is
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
                # One bad row must not abort the batch. Log and continue.
                try:
                    import logging
                    logging.warning("[save_turns] skipped id=%s: %s",
                                    str(mid)[:8], _e)
                except Exception:
                    pass
                continue
        c.commit()
        return inserted
    finally:
        c.close()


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


def set_turn_status_range(event_id, status, session_id):
    """Hide/drop a WHOLE turn as a unit: from the clicked row's owning user
    prompt through to (not including) the next user row. Append-only overlay.
    Strict <hi protects the neighbour; hi=None -> trailing tail only. §B1."""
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
        # patch218b: never split a skill span. Extend [lo,hi) outward to
        # swallow any overlapping span (skill_start..skill_end), so the whole
        # span hides as a unit -> no orphaned end_skill result on reload.
        try:
            for sp in skill_spans(session_id):
                f_ = sp.get("from_seq")
                t_ = sp.get("to_seq")
                if f_ is None:
                    continue
                t_eff = t_ if t_ is not None else f_
                hi_eff = hi if hi is not None else (t_eff + 1)
                # overlap test between [lo, hi_eff) and [f_, t_eff]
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
        # patch220: collect the affected event_ids so the caller can grey/
        # ungrey every bubble of the turn live (not just the clicked one).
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
    """Rebuild the conversation (agent_types dataclasses) in seq order.
    By default only `active` turns are returned — this is what the live
    context is rebuilt from on restart. Pass include_hidden=True to get
    everything (for a full history view)."""
    c = connect()
    try:
        q = ("SELECT t.event_id, t.role, t.content, t.thinking, "
             "       t.tool_calls_json, t.details, t.status "
             "FROM chat_turns t JOIN events e ON e.id = t.event_id "
             "WHERE e.session_id = ? ")
        if not include_hidden:
            # patch35: the live-context path is the FOLDED view. Delegate to
            # the single assembler so this can never drift from what the
            # agent loop produces in memory. (include_hidden=True falls
            # through to the full raw history below.)
            return load_active_context(session_id)
        q += "ORDER BY e.seq ASC"
        rows = c.execute(q, (session_id,)).fetchall()
        return [_message_from_row(r[0], r[1], r[2], r[3], r[4], r[5])
                for r in rows]
    finally:
        c.close()


def set_turn_status(turn_id, status):
    """active|hidden|dropped. Append-only overlay — the row stays, only the
    flag changes; the raw turn is never destroyed."""
    if status not in ("active", "hidden", "dropped"):
        raise ValueError(f"bad status: {status}")
    c = connect()
    try:
        c.execute("UPDATE chat_turns SET status=? WHERE event_id=?",
                  (status, turn_id))
        c.commit()
    finally:
        c.close()


def active_turn_ids(session_id):
    c = connect()
    try:
        return [r[0] for r in c.execute(
            "SELECT t.event_id FROM chat_turns t "
            "JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.status='active' "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()]
    finally:
        c.close()



# ===========================================================================
# patch35: non-destructive compaction support
# ---------------------------------------------------------------------------
# A new ORTHOGONAL axis on chat_turns: `in_context`. This is distinct from
# `status` (the user-facing hide/drop menu). A turn can be status='active'
# (user never touched it) AND in_context=0 (compaction folded it into a
# summary). The raw row always survives; in_context just controls whether the
# live context reconstruction emits the raw turn or the summary that covers it.
#
#   status     ∈ active | hidden | dropped   (user intent)
#   in_context ∈ 1 | 0                        (compaction fold state)
#
# load_active_context() is the SINGLE assembler used by BOTH the live agent
# loop (after compaction) and restart-reload, so the two can never drift.
# ===========================================================================

def mark_out_of_context(turn_ids, session_id):
    """Fold raw turns into a summary: set in_context=0. Append-only — the
    rows stay, only the flag changes. No-op for ids not present."""
    if not turn_ids:
        return 0
    c = connect()
    try:
        n = 0
        for tid in turn_ids:
            cur = c.execute(
                "UPDATE chat_turns SET in_context=0 WHERE event_id=?", (tid,))
            n += cur.rowcount
        c.commit()
        return n
    finally:
        c.close()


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
    from dev_center.core.agent_types import CompactionMessage
    return CompactionMessage(summary=body or "", id=event_id,
                             covers_from_seq=covers_from_seq,
                             covers_to_seq=covers_to_seq, level=level or 1)


def load_active_context(session_id, include_hidden=False):
    """THE assembler. Rebuild the live conversation honoring BOTH axes:
      - skip turns with status != 'active' (user hide/drop)
      - skip turns with in_context=0 (folded into a summary) UNLESS pinned
      - emit compaction summaries (which carry in_context=1) in seq order
    The result is the bounded [summary][recent raw] shape the agent loop
    expects. Used by the controller on restart; mirrors what compact_history
    produces in memory, so live and reloaded contexts agree."""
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
            "WHERE e.session_id = ? AND t.status IN ('active','hidden') "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        # patch219: render path passes include_hidden=True to KEEP hidden turns
        # (greyed in-place); every other caller (context/tokens/LLM) omits the
        # flag and we drop hidden rows here so behaviour is byte-identical.
        _hidden_ids = set()
        if not include_hidden:
            rows = [r for r in rows if r[6] == 'active']
        else:
            _hidden_ids = {r[0] for r in rows if r[6] == 'hidden'}
        ordered = []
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
                ordered.append((float(seq), _message_from_row(
                    tid, role, _stub, None, tcj, details)))
                continue
            ordered.append((float(seq), _message_from_row(
                tid, role, content, thinking, tcj, details)))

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
            ordered.append((sort_key, _summary_message_from_row(
                sid_, body, level, covers_from_seq=cf, covers_to_seq=_ctv)))

        ordered.sort(key=lambda x: x[0])
        _msgs = [m for _, m in ordered]
        if include_hidden:
            return _msgs, _hidden_ids
        return _msgs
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
def drop_turns(event_id, session_id):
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
        pass  # delete already durable; VACUUM is disk-reclaim only
    return n, None


def collect_dropped(session_id):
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


def context_manifest(session_id):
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
    c = connect()
    try:
        try:
            from dev_center.core.compaction import estimate_tokens as _est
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
                in_asm = (status == 'active') and not (
                    (in_ctx == 0 and not pinned))
                items.append({
                    "kind": "turn", "seq": seq, "event_id": tid,
                    "role": role, "agent_mode": None,  # monochrome until Phase-F
                    "status": status, "in_context": in_ctx, "pinned": pinned,
                    "in_assembler": bool(in_asm), "tokens": tk,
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
                    "in_context": in_ctx, "in_assembler": bool(in_ctx != 0),
                    "tokens": tk, "preview": _prev(body),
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
            from dev_center.core.compaction import _heuristic_tokens  # cheap, no model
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


def rollup_summaries(event_ids, model_config, session_id, on_delta=None):
    """patch146: THE synchronous Level-2 roll-up core. Summarizes the bodies of
    the given standing level-1 summaries into ONE level-2 covering their unioned
    seq range, supersedes them (in_context=0, recoverable). Append-only.

    Shared by BOTH the UI button (_L2RollupThread) and the rollup_summaries agent
    tool — one ALGORITHM, two callers. `on_delta(piece)` streams summary text if
    given (the UI thread uses it to drive the live bar). Returns a result dict
    {folded_count, covers_from_seq, covers_to_seq, summary, summary_tokens,
     level, [error]}. Never raises."""
    from dev_center.core.compaction import summarize_with_llm, estimate_tokens
    from dev_center.core.agent_types import CompactionMessage
    result = {"folded_count": 0, "level": 2}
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
        body = summarize_with_llm(model_config, text, on_delta=on_delta)
        eligible_ids = [r[0] for r in rows]
        cmsg = CompactionMessage(summary=body, covers_from_seq=cf,
                                 covers_to_seq=ct, level=2)
        save_compaction_summary(cmsg, cf, ct, session_id,
                                level=2, supersedes=eligible_ids)
        supersede_summaries(eligible_ids, session_id)
        stoks = None
        try:
            stoks = estimate_tokens(cmsg)
        except Exception:
            pass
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
    from dev_center.core.agent_types import (
        AssistantMessage, ToolResultMessage, UserMessage, ToolCall)
    import uuid as _uuid
    tcid = str(_uuid.uuid4())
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
        save_turns(turns, session_id)
    except Exception as _e:
        try:
            import logging
            logging.warning("[stage] save_turns failed: %s", _e)
        except Exception:
            pass
    # stage = fold the pair OUT of context (the note, if any, stays live).
    if not load:
        try:
            mark_out_of_context([asst.id, res.id], session_id)
        except Exception as _e:
            try:
                import logging
                logging.warning("[stage] fold failed: %s", _e)
            except Exception:
                pass
    return {"assistant_id": asst.id, "result_id": res.id,
            "note_id": (note.id if note else None)}


def evict_turns(turn_ids, session_id, stub=None, kb_event_id=None,
                skill=None, tags=None):
    """patch100: evict raw turn bodies from context (in_context=2) and stash a
    short stub the assembler emits in their place. Append-only: the original
    `content` is NEVER overwritten — the stub goes in the separate evict_stub
    column, so restore_evicted() brings the bytes back verbatim.

    `stub` is the text shown in context (default a generic marker). The
    kb_event_id / skill / tags params are accepted for step-3 finding-capture
    (they let a stub point at the durable kb_note that holds the analysis); the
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
        return n
    finally:
        c.close()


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
        return n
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
# patch101: FINDING CAPTURE (A-evict.2 / early B5). kb_notes is the home.
# A FINDING is a durable fact about a file's CONTENT. NEVER a verdict about
# task-fitness (that is a transient CAR rating, never persisted). This boundary
# is what makes inject-on-read safe.
# ===========================================================================
import json as _json101


def save_finding(path, title, body, session_id, source_from_seq=None,
                 source_to_seq=None, skill=None, tags=None,
                 extra_paths=None):
    """Write a finding to kb_notes, superseding any prior ACTIVE finding for the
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
            "SELECT n.event_id, n.relates_to_paths FROM kb_notes n "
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
        eid, seq = append_event(c, "session", "kb_note", session_id)
        c.execute(
            "INSERT INTO kb_notes(event_id, title, body, source_from_seq, "
            "source_to_seq, relates_to_paths, tags, status, supersedes, skill) "
            "VALUES (?,?,?,?,?,?,?, 'active', ?, ?)",
            (eid, title, body, source_from_seq, source_to_seq,
             _json101.dumps(rel),
             _json101.dumps(list(tags or [])),
             old_id, skill))
        if old_id is not None:
            c.execute("UPDATE kb_notes SET status='superseded' WHERE event_id=?",
                      (old_id,))
        c.commit()
        return eid
    finally:
        c.close()



def _active_findings_for_paths(c, paths, session_id):
    """patch283: batch the per-path active_finding_for_path fan-out (was N
    connect()+full-kb_notes-scan, 622ms/30 paths) into ONE kb_notes read on the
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
            "FROM kb_notes n WHERE n.status='active' "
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
            "FROM kb_notes n "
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
        parts.append(" (kb#%s)" % str(finding_event_id)[:8])
    parts.append("]")
    return "".join(parts)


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


def _current_seq_value(session_id):
    # patch281: O(1) read of the monotonic seq counter (memo validity key).
    try:
        c = connect()
        try:
            return c.execute(
                'SELECT value FROM seq_counter WHERE id = 0').fetchone()[0]
        finally:
            c.close()
    except Exception:
        return None


def loaded_files_in_context(session_id):
    # patch281: per-turn memo over _loaded_files_in_context_compute. New turn
    # advances seq -> memo misses -> recompute. Deep copies (callers overlay CAR).
    import copy as _copy
    seqv = _current_seq_value(session_id)
    cached = _loaded_files_memo.get(session_id)
    if cached is not None and seqv is not None and cached[0] == seqv:
        return _copy.deepcopy(cached[1])
    rows = _loaded_files_in_context_compute(session_id)
    if seqv is not None:
        _loaded_files_memo[session_id] = (seqv, rows)
    return _copy.deepcopy(rows)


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
            "SELECT t.tool_calls_json, t.content, "
            "       COALESCE(t.in_context,1), t.path "
            "FROM chat_turns t JOIN events e ON e.id = t.event_id "
            "WHERE e.session_id=? AND t.role='tool_result' "
            "AND t.status='active' AND t.path IS NOT NULL", (session_id,)).fetchall()
        for (payload, content, in_ctx, pth) in rrows:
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
        _findings = _active_findings_for_paths(c, set(agg.keys()), session_id)
        out = []
        for pth, rec in agg.items():
            if rec["_has_active"]:
                rec["status"] = "active"
            elif rec["_has_folded"]:
                rec["status"] = "folded"
            else:
                rec["status"] = "evicted"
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


def file_result_ids_in_context(session_id):
    """patch238d: event_ids of LIVE (in_context=1) file-read tool_results — the
    bytes loaded_files_in_context counts as live. Same id_to_path + error-skip
    logic (one algorithm). The Token Inspector excludes these from Chat/Skills so
    file bytes are counted once, in the Files section. Pure read; [] on error."""
    import json as _j
    c = connect()
    try:
        id_to_path = {}
        for (tcj,) in c.execute(
                "SELECT t.tool_calls_json FROM chat_turns t "
                "JOIN events e ON e.id = t.event_id "
                "WHERE e.session_id=? AND t.role='assistant' "
                "AND t.tool_calls_json IS NOT NULL", (session_id,)).fetchall():
            try:
                for tc in _j.loads(tcj or "[]"):
                    if tc.get("name") not in ("read_file", "search_file_content"):
                        continue
                    a = tc.get("args", {}) or {}
                    pth = a.get("path") or a.get("directory")
                    tid = tc.get("id")
                    if pth and tid:
                        id_to_path[tid] = pth
            except Exception:
                continue
        if not id_to_path:
            return []
        out = []
        for (eid, payload, in_ctx) in c.execute(
                "SELECT t.event_id, t.tool_calls_json, COALESCE(t.in_context,1) "
                "FROM chat_turns t JOIN events e ON e.id = t.event_id "
                "WHERE e.session_id=? AND t.role='tool_result' "
                "AND t.status='active'", (session_id,)).fetchall():
            if in_ctx != 1:
                continue
            try:
                _pl = _j.loads(payload or "{}")
            except Exception:
                continue
            if _pl.get("is_error"):
                continue
            if id_to_path.get(_pl.get("tool_call_id")):
                out.append(eid)
        return out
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


def coverage_diagnostics(session_id):
    """patch86: READ-ONLY. Return a dict describing the active-summary
    coverage map + tail, for post-fold logging. Never raises; on any error
    returns a dict with an 'error' key so the caller can log it.

    Returns:
      {
        'summaries': [(from, to, level, summary_seq), ...]  # in_context=1, seq order
        'overlaps':  [((a_from,a_to),(b_from,b_to)), ...]   # pairwise range overlaps
        'gaps':      [(prev_to, next_from), ...]             # holes between consecutive
        'tail':      int   # raw turns status=active AND in_context=1
        'folded':    int   # raw turns status=active AND in_context=0
        'n_summaries': int
      }
    """
    c = connect()
    try:
        srows = c.execute(
            "SELECT s.covers_from_seq, s.covers_to_seq, "
            "       COALESCE(s.level,1), e.seq "
            "FROM summaries s JOIN events e ON e.id = s.event_id "
            "WHERE e.session_id = ? AND e.stream = 'chat' "
            "AND COALESCE(s.in_context,1) = 1 "
            "ORDER BY e.seq ASC", (session_id,)).fetchall()
        summaries = [(r[0], r[1], r[2], r[3]) for r in srows]

        # Overlap check: any two ranges that intersect (both bounds known).
        overlaps = []
        ranges = [(f, t) for (f, t, _l, _s) in summaries
                  if f is not None and t is not None]
        for i in range(len(ranges)):
            for j in range(i + 1, len(ranges)):
                a_f, a_t = ranges[i]
                b_f, b_t = ranges[j]
                if a_f <= b_t and b_f <= a_t:
                    overlaps.append(((a_f, a_t), (b_f, b_t)))

        # Gap check: sort by from; report holes between consecutive ranges.
        gaps = []
        sr = sorted(ranges, key=lambda x: x[0])
        for k in range(1, len(sr)):
            prev_to = sr[k - 1][1]
            next_from = sr[k][0]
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
        # patch100: evicted turns are in_context=2 — intentionally uncovered by
        # any summary. Counted separately so the coverage map never reports
        # them as a GAP.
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



# ===========================================================================
# patch194a: SKILL SPANS (194 Workshop panel substrate). Read-only spine query.
# A span = a skill_start (carrying name+write_authority via skill_spans detail)
# paired with the next skill_end on the session stream. Files touched = fs_commits
# whose chat_seq falls in the span range; tools run = tool_call names on assistant
# turns in the range. ONE attribution join, reused by the panel + future eval runner.
# ===========================================================================
import json as _json194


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
                    for tc in _json194.loads(tcj or "[]"):
                        _n = tc.get("name")
                        if _n and _n not in ("use_skill", "end_skill"):
                            tools.append(_n)
                except Exception:
                    continue
            out.append({
                "event_id": start_eid, "name": nm or "(unnamed)",
                "write_authority": wa or "read", "relative_path": rp,
                "from_seq": from_seq, "to_seq": to_seq,
                "active": to_seq is None,
                "files": files, "tools": tools,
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
