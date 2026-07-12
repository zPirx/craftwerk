"""Git layer for Craftwerk (extracted from session_store, patch308/D3).

Owns the shadow-branch commit-on-edit machinery. Byte-identical to the
session_store original; isolates a git failure from a DB-txn failure.
_project_root + connect are imported from session_store (one-way dep).
"""
import shutil as _shutil
import subprocess
from pathlib import Path
from agentkern.store_db import _project_root, connect


import shutil as _shutil
import subprocess


SHADOW_DISABLED = False  # patch693: HarnessRun sets True - no shadow-commit under harness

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
    sure .craftwerk/ is git-ignored so the store/db never gets committed.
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
    # patch579: seed agent identity ONLY when the repo has none, so we
    # never clobber a user's own git identity (was unconditional -> external
    # repos committed as "Craftwerk Agent"). Still satisfies patch134b:
    # an unborn-HEAD repo with no identity gets seeded for commit_edit.
    _id = _git(["config", "user.email"], root)
    if not (_id.returncode == 0 and _id.stdout.strip()):
        _git(["config", "user.email", "agent@craftwerk.local"], root)
        _git(["config", "user.name", "Craftwerk Agent"], root)
    gi = root / ".gitignore"
    line = ".craftwerk/"
    existing = gi.read_text(encoding="utf-8") if gi.exists() else ""
    if line not in existing.splitlines():
        with gi.open("a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(line + "\n")
    return is_git_repo(root)


def shadow_branch_name(session_id: str) -> str:
    return f"craftwerk/session-{session_id}"


def ensure_shadow_branch(root: Path, session_id: str) -> str | None:
    if SHADOW_DISABLED:  # patch693
        return None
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


# --- patch589: plumbing commit - HEAD never moves ---
def _git_commit_file_plumbing(root: "Path", rel_path: str, branch: str, message: str):
    """Commit one file onto `branch` WITHOUT checkout (589): temp index seeded
    from the branch tip (or empty repo), blob hashed in, tree written,
    commit-tree parented on the tip, update-ref. The working tree, HEAD and the
    user's index are never touched. Returns SHA or None; failures log loud."""
    import os, tempfile, logging
    try:
        if not is_git_repo(root):
            if not ensure_repo(root):
                return None
        tip = _git(["rev-parse", "--verify", branch], root)
        parent = tip.stdout.strip() if tip.returncode == 0 else None
        if parent is None:
            head = _git(["rev-parse", "--verify", "HEAD"], root)
            parent = head.stdout.strip() if head.returncode == 0 else None
        fd, idx = tempfile.mkstemp(prefix="dc_shadow_idx_")
        os.close(fd)
        os.unlink(idx)  # 1112: git refuses a pre-existing 0-byte index
        env = dict(os.environ, GIT_INDEX_FILE=idx)
        def _g(args):
            import subprocess
            return subprocess.run(["git", "-C", str(root)] + args,
                                  capture_output=True, text=True, env=env)
        try:
            if parent:
                r = _g(["read-tree", parent])
                if r.returncode != 0:
                    logging.warning("[shadow-commit] read-tree failed: %s", r.stderr.strip()); return None
            r = _g(["add", "--", rel_path])
            if r.returncode != 0:
                logging.warning("[shadow-commit] add failed: %s", r.stderr.strip()); return None
            if parent:
                d = _g(["diff-index", "--cached", "--quiet", parent])
                if d.returncode == 0:
                    return None  # identical content - no commit, not an error
            t = _g(["write-tree"])
            if t.returncode != 0:
                logging.warning("[shadow-commit] write-tree failed: %s", t.stderr.strip()); return None
            args = ["commit-tree", t.stdout.strip(), "-m", message]
            if parent:
                args[2:2] = ["-p", parent]
            c = _g(args)
            if c.returncode != 0:
                logging.warning("[shadow-commit] commit-tree failed: %s", c.stderr.strip()); return None
            sha = c.stdout.strip()
            u = _git(["update-ref", f"refs/heads/{branch}", sha], root)
            if u.returncode != 0:
                logging.warning("[shadow-commit] update-ref failed: %s", u.stderr.strip()); return None
            return sha
        finally:
            try: os.unlink(idx)
            except OSError: pass
    except Exception as e:
        logging.warning("[shadow-commit] plumbing commit failed: %s", e)
        return None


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
    if SHADOW_DISABLED:  # patch693
        return None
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

        branch = shadow_branch_name(session_id) if session_id else "craftwerk/session-unknown"
        msg = (f"[craftwerk] edit {rel}\n\n"
               f"event={event_id} session={session_id}")
        sha = _git_commit_file_plumbing(root, rel, branch, msg)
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


# --- patch341: B1 snapshot restore (stash-first, never --hard) ---
def restore_to_sha(sha: str):
    """Check out `sha` after stashing any dirty working tree. Append-only at the
    spine level (the caller appends a restore event); here we only move git.
    Stash-first so live untracked/uncommitted edits are recoverable, never
    clobbered. Best-effort; returns a status dict, never raises."""
    out = {"ok": False, "stashed": False, "sha": sha, "error": None}
    try:
        root = _project_root()
        if not is_git_repo(root):
            out["error"] = "not a git repo"; return out
        dirty = _git(["status", "--porcelain"], root)
        if dirty.returncode == 0 and dirty.stdout.strip():
            st = _git(["stash", "push", "-u", "-m",
                       f"craftwerk pre-restore {sha}"], root)
            out["stashed"] = st.returncode == 0
        # 1125: content-restore, never detach - HEAD stays on the branch;
        # continued work commits normally (a detached restore orphaned a
        # commit + let a stash eat live fixes, 2026-07-12).
        br = _git(["rev-parse", "--abbrev-ref", "HEAD"], root)
        if br.returncode == 0 and br.stdout.strip() == "HEAD":
            out["error"] = "already detached - reattach to a branch first"; return out
        # remove files that exist now but not at <sha> (checkout -- . only overwrites)
        gone = _git(["diff", "--name-only", "--diff-filter=A", sha, "HEAD"], root)
        co = _git(["checkout", sha, "--", "."], root)
        if co.returncode != 0:
            out["error"] = co.stderr.strip() or "checkout failed"; return out
        if gone.returncode == 0:
            for f in gone.stdout.strip().splitlines():
                if f.strip():
                    _git(["rm", "-f", "--ignore-unmatch", "-q", f.strip()], root)
        _git(["reset", "-q"], root)  # unstage - leave the restore as working-tree state
        out["ok"] = True
        return out
    except Exception as e:
        out["error"] = str(e); return out


# --- patch346: HEAD sha for snapshot create ---
def current_sha():
    """The current HEAD commit sha, or None. Best-effort; never raises."""
    try:
        root = _project_root()
        if not is_git_repo(root):
            return None
        r = _git(["rev-parse", "HEAD"], root)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:
        return None
