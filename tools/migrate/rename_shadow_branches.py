"""Rename the shadow branches older craftwerk builds made to the name agentkern looks up now.

agentkern git_tools.shadow_branch_name returns agentkern/session-<id>; sessions recorded under craftwerk/session-<id>
or dev-center/session-<id> keep their commits but are no longer found by name, so a resumed session starts a fresh
branch. A rename moves the ref only: every commit and every fs_commits sha stays as it is.

    python3 tools/rename_shadow_branches.py /abs/repo [/abs/repo ...]          print the plan
    python3 tools/rename_shadow_branches.py --apply /abs/repo [/abs/repo ...]  rename
"""

import subprocess
import sys
from pathlib import Path

OLD_PREFIXES = ("craftwerk/session-", "dev-center/session-")
NEW_PREFIX = "agentkern/session-"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def plan_renames(repo):
    """Each old-named shadow branch of repo as (old, new, sha, status); status is rename, or target exists when
    the new name is taken (refused, never overwritten), or duplicate when two old names map to one new name."""
    refs = _git(repo, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads").split("\n")
    heads = dict(line.split(" ", 1) for line in refs if line.strip())
    plan, taken = [], set()
    for old in sorted(heads):
        prefix = next((p for p in OLD_PREFIXES if old.startswith(p)), None)
        if prefix is None:
            continue
        new = NEW_PREFIX + old[len(prefix) :]
        status = "target exists" if new in heads else ("duplicate" if new in taken else "rename")
        taken.add(new)
        plan.append((old, new, heads[old], status))
    return plan


def main(argv):
    apply = "--apply" in argv
    repos = [a for a in argv if a != "--apply"]
    if not repos:
        print("usage: rename_shadow_branches.py [--apply] /abs/repo [...]")
        return 2
    bad = [r for r in repos if not Path(r).is_absolute()]
    if bad:
        print("REFUSED: repository paths must be absolute: " + ", ".join(bad))
        return 2
    totals = {"rename": 0, "target exists": 0, "duplicate": 0}
    for repo in repos:
        top = _git(repo, "rev-parse", "--show-toplevel").strip()
        plan = plan_renames(top)
        print(f"{top}: {len(plan)} old-named shadow branch(es)")
        for old, new, sha, status in plan:
            done = ""
            if apply and status == "rename":
                _git(top, "branch", "-m", old, new)
                done = "  renamed" if _git(top, "rev-parse", "refs/heads/" + new).strip() == sha else "  MISMATCH"
            print(f"  {status:13} {old} -> {new} {sha[:8]}{done}")
            totals[status] += 1
    mode = "applied" if apply else "dry run, nothing renamed"
    print(
        f"{mode}: {totals['rename']} rename, {totals['target exists']} target exists, {totals['duplicate']} duplicate"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
