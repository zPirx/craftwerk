"""A proposed edit the user deferred: kept in the engine's pending_diffs, applied later only onto the text it was made from."""

import os
from pathlib import Path

DEFER_REASON = "deferred: the user kept this change to review later - do not retry it"


def project_root():
    return Path(os.environ.get("AGENTKERN_PROJECT_ROOT") or ".").resolve()


def target(path, root=None):
    """The file a diff's path names, inside the project root; None for a path outside it."""
    root = Path(root or project_root()).resolve()
    p = Path(path)
    fp = (p if p.is_absolute() else root / p).resolve()
    return fp if root in fp.parents else None


def defer(path, orig, prop, tool):
    """Store a diff the user deferred -> its event id."""
    from agentkern.session_store import defer_diff

    return defer_diff(str(path), orig, prop, tool)


def load():
    """Every deferred diff of this project as a diff-panel item, oldest first."""
    from agentkern.session_store import deferred_diffs

    return [
        {
            "path": r["file_path"],
            "orig": r["original"] or "",
            "prop": r["proposed"] or "",
            "tool": r["tool"] or "",
            "cb": None,
            "deferred_id": r["event_id"],
        }
        for r in deferred_diffs()
    ]


def apply(item, root=None):
    """Write the proposed text if the file still holds the text the diff was made from -> (ok, message)."""
    fp = target(item["path"], root)
    if fp is None:
        return False, f"{item['path']} is outside the project - discard it"
    current = fp.read_text(encoding="utf-8", errors="replace") if fp.exists() else ""
    if current != item["orig"]:
        return False, f"{fp.name} changed since the diff was made - discard it, or ask the agent again"
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(item["prop"], encoding="utf-8")
    from agentkern.session_store import resolve_deferred_diff

    resolve_deferred_diff(item["deferred_id"], "applied")
    return True, f"applied the deferred diff to {fp.name}"


def discard(item):
    from agentkern.session_store import resolve_deferred_diff

    resolve_deferred_diff(item["deferred_id"], "discarded")
