"""G1 sandbox policy - PURE decision layer, no Qt, no store, no IO.

ONE function pair the gate calls before ANY tool executes (s7: extends the one
gate, never a second). Precedence, highest first:
  1. POLICY-BEARING deny  - files that DEFINE agent privileges (skill homes,
     .craftwerk/ignore, agent.json, app config). NEVER agent-writable, no
     confirm-escalation, regardless of jail or write_authority. Mutable only
     by dedicated one-way tools (protect_paths, G2) or the human.
  2. Jail allow           - writes inside the configured jail roots.
  3. Default DENY         - everything else outside the jail.
Reads ARE filtered by the G2 deny-list (check_read over .craftwerk/ignore).
"""
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re

# WHY: relative POSIX-style patterns, checked against the resolved path
# relative to project_root. Substring/part checks, not glob - no surprises.
POLICY_BEARING_PARTS = (
    (".craftwerk", "skills"),          # project-local skill homes
)
POLICY_BEARING_FILES = (
    ".craftwerk/ignore",
    ".craftwerk/agent.json",
    ".craftwerk/config.json",
)
POLICY_BEARING_NAMES = ("SKILL.md",)     # any skill body, anywhere

DEFAULT_JAIL_ROOTS = ("test_agent", ".craftwerk")

# Mutating-command heuristics for execute_bash. Blunt by design (v1).
BASH_DENY = (
    (re.compile(r"\brm\b[^|;&]*\s-\w*r\w*f|\brm\b[^|;&]*\s-\w*f\w*r"), "rm -rf class"),
    (re.compile(r"\bgit\b[^|;&]*--hard"), "git --hard"),
    (re.compile(r"\bgit\b[^|;&]*\bpush\b[^|;&]*(--force|-f\b)"), "git push --force"),
    (re.compile(r"\bmkfs|\bdd\b[^|;&]*\bof=/dev/"), "device-destructive"),
    (re.compile(r"\bchmod\b[^|;&]*-R[^|;&]*\s/\s*$|\bchown\b[^|;&]*-R[^|;&]*\s/"), "recursive chmod/chown on /"),
)
# A mutating verb touching a policy-bearing path via bash = same deny class.
BASH_MUTATORS = re.compile(r"\b(rm|mv|cp|tee|sed\s+-i|truncate|>+)\b")
BASH_POLICY_TOKENS = ("SKILL.md", ".craftwerk/skills", ".craftwerk/ignore",
                      ".craftwerk/agent.json")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    rule: str        # "policy-bearing" | "jail" | "default-deny" | "bash-deny" | "ok"
    reason: str

    def __bool__(self):
        return self.allowed


def _rel(path, project_root):
    p = Path(path).resolve()
    root = Path(project_root).resolve()
    try:
        return p.relative_to(root)
    except ValueError:
        return None   # outside the project entirely


def is_policy_bearing(path, project_root) -> bool:
    p = Path(path)
    _rel451 = _rel(path, project_root)   # patch451: G2-6 staging carve-out
    if _rel451 is not None and _rel451.parts[:2] == (".craftwerk", "pending_skills"):
        return False   # loader-inert staging; check_write jail check still applies
    if p.name in POLICY_BEARING_NAMES:
        return True
    rel = _rel(path, project_root)
    rp = PurePosixPath(*(rel.parts)) if rel is not None else None
    if rp is not None:
        s = str(rp)
        if s in POLICY_BEARING_FILES:
            return True
        parts = rp.parts
        for combo in POLICY_BEARING_PARTS:
            n = len(combo)
            if any(parts[i:i + n] == combo for i in range(len(parts) - n + 1)):
                return True
    return False


def check_write(path, project_root, jail_roots=DEFAULT_JAIL_ROOTS) -> Decision:
    """Gate call for write_file/apply_patch/delete-style tools."""
    if is_policy_bearing(path, project_root):
        return Decision(False, "policy-bearing",
                        f"'{path}' defines agent privileges; agent writes are "
                        "never allowed (human or one-way tool only)")
    rel = _rel(path, project_root)
    if rel is None:
        return Decision(False, "default-deny",
                        f"'{path}' is outside the project root")
    if jail_roots:
        if any(rel.parts[:1] == (j,) or str(rel).startswith(j + "/") or str(rel) == j
               for j in jail_roots):
            return Decision(True, "jail", "inside jail root")
        return Decision(False, "default-deny",
                        f"'{rel}' is outside jail roots {tuple(jail_roots)}")
    return Decision(True, "ok", "no jail configured (project-wide writes)")


def check_bash(command: str, project_root=None) -> Decision:
    for rx, label in BASH_DENY:
        if rx.search(command):
            return Decision(False, "bash-deny", f"blocked pattern: {label}")
    if BASH_MUTATORS.search(command) and any(t in command for t in BASH_POLICY_TOKENS):
        return Decision(False, "policy-bearing",
                        "mutating command touches a policy-bearing path")
    return Decision(True, "ok", "no denied pattern")


# --- patch423: G2 deny-list (read hygiene) ---
DEFAULT_IGNORE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "*credential*",
    "*.p12", "*.pfx", "secrets",
)


def load_ignore_patterns(project_root):
    """gitignore-LITE: one pattern per line, '#' comments, NO negation by
    design (a '!' line the agent could append would be a removal tool through
    the back door - loosening is human-only, by deleting lines)."""
    from agentkern.config import dc_dir as _dc665
    f = _dc665(project_root) / "ignore"
    pats = []
    try:
        if f.exists():
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and not line.startswith("!"):
                    pats.append(line.rstrip("/"))
    except OSError:
        pass
    return tuple(pats)


def check_read(path, project_root, patterns=None) -> Decision:
    """Gate call for read/search tools. Pattern matches basename, the
    project-relative posix path, or ANY single path part (so 'secrets'
    denies the whole dir; '.env' denies it at any depth)."""
    import fnmatch
    if patterns is None:
        patterns = load_ignore_patterns(project_root)
    if not patterns:
        return Decision(True, "ok", "no deny-list")
    p = Path(path)
    rel = _rel(path, project_root)
    parts = rel.parts if rel is not None else p.parts
    rels = str(PurePosixPath(*parts)) if parts else str(p)
    for pat in patterns:
        if (fnmatch.fnmatch(p.name, pat) or fnmatch.fnmatch(rels, pat)
                or any(fnmatch.fnmatch(part, pat) for part in parts)):
            return Decision(False, "ignore-deny",
                            f"'{rels}' matches deny-list pattern '{pat}' "
                            "(.craftwerk/ignore; loosening is human-only)")
    return Decision(True, "ok", "not denied")
