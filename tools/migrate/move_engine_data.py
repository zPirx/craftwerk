"""Move the rows the agentkern engine alone owns from <project>/.craftwerk/ to <project>/.agentkern/.

Plans by default and prints one line per row; moves only under --apply. A target that exists is refused,
each session store is copied with sqlite's backup before anything moves, and a project whose craftwerk
lock names a live process is refused. Paths are absolute, one per project.
"""

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

HOST = ".craftwerk"
ENGINE = ".agentkern"
# Rows the engine alone reads or writes; every other row stays with craftwerk.
ENGINE_ROWS = (
    "edit_history.db",
    "agent.json",
    "agent_instructions.md",
    "skills",
    "pending_skills",
    "hooks",
    "ignore",
    "reference",
    "prompts",
)
STORE = "session_store.db"


def _store_rows(src):
    """The session store, its sqlite side files and its backups, in name order."""
    return sorted(
        p.name
        for p in src.iterdir()
        if p.name == STORE or p.name.startswith(STORE + "-") or p.name.startswith(STORE + ".")
    )


def _lock_pid(src):
    """The pid a craftwerk lock names, or None where there is no lock or it is garbled."""
    try:
        return int((src / "app.lock").read_text().strip())
    except (OSError, ValueError):
        return None


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def plan_moves(project):
    """One project -> (moves, refusals): moves are (source, target) pairs, refusals are reasons."""
    project = Path(project)
    if not project.is_absolute():
        return [], [str(project) + ": not an absolute path"]
    src, dst = project / HOST, project / ENGINE
    if not src.is_dir():
        return [], [str(src) + ": no such folder"]
    names = _store_rows(src) + [n for n in ENGINE_ROWS if (src / n).exists()]
    moves = [(src / n, dst / n) for n in names]
    logs = src / "logs"
    if logs.is_dir():
        moves += [(p, dst / "logs" / p.name) for p in sorted(logs.glob("compaction_*.md"))]
    refusals = [str(t) + ": target exists" for _, t in moves if t.exists() or t.is_symlink()]
    pid = _lock_pid(src)
    if pid is not None and _alive(pid):
        refusals.append(str(src / "app.lock") + ": craftwerk is running for this project (pid " + str(pid) + ")")
    return moves, refusals


def backup_store(src, stamp):
    """Copy the live store with sqlite's backup, so the copy holds what the WAL holds; -> the copy or None."""
    db = src / STORE
    if not db.exists():
        return None
    out = src / (STORE + ".bak_premove_" + stamp)
    if out.exists():
        raise FileExistsError(str(out))
    with sqlite3.connect("file:" + str(db) + "?mode=ro", uri=True) as a, sqlite3.connect(str(out)) as b:
        a.backup(b)
    return out


def apply_moves(project, moves, stamp):
    """Back up the store, then move each row; the backup and any side file the backup opened move with the store."""
    src, dst = Path(project) / HOST, Path(project) / ENGINE
    backup_store(src, stamp)
    planned = {s for s, _ in moves}
    extra = [src / n for n in _store_rows(src) if src / n not in planned]
    clash = [str(dst / s.name) for s in extra if (dst / s.name).exists()]
    if clash:
        raise FileExistsError(clash[0])
    moves = moves + [(s, dst / s.name) for s in extra]
    dst.mkdir(parents=True, exist_ok=True)
    ignore = dst / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n")  # the engine folder never enters the project's repository
    for source, target in moves:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
    return moves


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("projects", nargs="+", help="absolute project roots, each holding .craftwerk/")
    ap.add_argument("--apply", action="store_true", help="move the rows; without it the plan prints and nothing moves")
    args = ap.parse_args(argv)
    plans = [(p, *plan_moves(p)) for p in args.projects]
    refused = 0
    for project, moves, refusals in plans:
        print("== " + str(project) + ": " + str(len(moves)) + " row(s) to move, " + str(len(refusals)) + " refusal(s)")
        for source, target in moves:
            print("   " + str(source) + " -> " + str(target))
        for r in refusals:
            print("   REFUSED " + r)
        refused += len(refusals)
    total = sum(len(m) for _, m, _ in plans)
    if refused:
        print("REFUSED: " + str(refused) + " refusal(s) over " + str(len(plans)) + " project(s); nothing moved")
        return 1
    if not args.apply:
        print("PLAN: " + str(total) + " row(s) over " + str(len(plans)) + " project(s); nothing moved - add --apply")
        return 0
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    moved = sum(len(apply_moves(p, m, stamp)) for p, m, _ in plans)
    print("MOVED: " + str(moved) + " row(s) over " + str(len(plans)) + " project(s), store backups included")
    return 0


if __name__ == "__main__":
    sys.exit(main())
