"""Edit-history compatibility shim over the unified Session Store.

Rewritten in patch 27. The real persistence now lives in
core/session_store.py around the `events` spine. This module keeps the
SAME PUBLIC FUNCTIONS with the SAME SIGNATURES that existing callers
(file_tools.write_file / apply_patch, the agent controller, the activity
panel) already use, so nothing downstream changes:

    new_session() -> session_id
    record_edit(session_id, file_path, original, patch, tool) -> event_id
    revert_edit(edit_id) -> (ok, info)
    get_sessions(limit=20) -> rows
    get_edits(session_id=None, limit=100) -> rows
    update_session_summary(session_id, summary)

Each recorded edit becomes an `events` row (stream='fs', type='edit') plus
an `fs_commits` detail row. The git SHA stays NULL until patch 28 wires
commit-on-edit; the stored `original` still powers revert in the interim.
"""

from pathlib import Path

from dev_center.core import session_store as _store


def _conn():
    return _store.connect()


def new_session():
    sid = str(__import__("uuid").uuid4())[:8]
    c = _conn()
    try:
        c.execute("INSERT INTO sessions VALUES(?,?,?)",
                  (sid, _store._now(), ""))
        c.commit()
    finally:
        c.close()
    # Lay the git groundwork for this session (no-op if git is absent).
    try:
        root = _store._project_root()
        _store.ensure_repo(root)
        _store.ensure_shadow_branch(root, sid)
    except Exception:
        pass
    return sid


def record_edit(session_id, file_path, original, patch, tool):
    c = _conn()
    try:
        eid, _seq = _store.append_event(c, "fs", "edit", session_id)
        c.execute(
            "INSERT INTO fs_commits(event_id, sha, branch, file_path, "
            "original, patch, tool, reverted, chat_seq) "
            "VALUES (?,?,?,?,?,?,?,0,NULL)",
            (eid, None, None, str(file_path), original, patch or "", tool),
        )
        c.commit()
        return eid
    finally:
        c.close()


def revert_edit(edit_id):
    c = _conn()
    try:
        row = c.execute(
            "SELECT file_path, original FROM fs_commits WHERE event_id=?",
            (edit_id,)).fetchone()
        if not row:
            return False, "edit not found"
        raw, orig = row[0], row[1]
        # Stored file_path may be relative (it usually is). Resolve it
        # against the project root rather than the process cwd, which is
        # not guaranteed to be the project dir (e.g. tests, scripts).
        fp = Path(raw)
        if not fp.is_absolute():
            fp = _store._project_root() / fp
        fp.write_text(orig if orig is not None else "", encoding="utf-8")
        c.execute("UPDATE fs_commits SET reverted=1 WHERE event_id=?", (edit_id,))
        c.commit()
        return True, str(fp)
    finally:
        c.close()


def get_sessions(limit=20):
    c = _conn()
    try:
        return c.execute(
            "SELECT s.id, s.started_at, s.summary, "
            "  (SELECT COUNT(*) FROM events e "
            "     WHERE e.session_id = s.id AND e.type='edit') "
            "FROM sessions s ORDER BY s.started_at DESC LIMIT ?",
            (limit,)).fetchall()
    finally:
        c.close()


def get_edits(session_id=None, limit=100):
    c = _conn()
    try:
        if session_id:
            return c.execute(
                "SELECT e.id, e.ts, f.file_path, f.tool, f.reverted "
                "FROM events e JOIN fs_commits f ON f.event_id = e.id "
                "WHERE e.type='edit' AND e.session_id=? "
                "ORDER BY e.seq DESC LIMIT ?",
                (session_id, limit)).fetchall()
        return c.execute(
            "SELECT e.id, e.ts, f.file_path, f.tool, f.reverted "
            "FROM events e JOIN fs_commits f ON f.event_id = e.id "
            "WHERE e.type='edit' ORDER BY e.seq DESC LIMIT ?",
            (limit,)).fetchall()
    finally:
        c.close()


def update_session_summary(session_id, summary):
    c = _conn()
    try:
        c.execute("UPDATE sessions SET summary=? WHERE id=?",
                  (summary, session_id))
        c.commit()
    finally:
        c.close()
