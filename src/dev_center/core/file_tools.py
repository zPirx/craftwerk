import logging
from pathlib import Path
from dev_center.core.backup import record_edit

import os as _os

# Fallback project root, captured at import time. Only used when a caller
# does not pass `project_root` explicitly. Every tool-registry call path
# DOES pass project_root, so this fallback should fire only for direct
# Python callers (tests, scripts). A warning is logged on every fallback
# use so stale call sites surface.
_FALLBACK_PROJECT_ROOT = Path(_os.environ.get("DEV_CENTER_PROJECT_ROOT",
    _os.environ.get("DEV_CENTER_PROJECT_ROOT", "."))).resolve()

# Back-compat alias. Old code that imports PROJECT_ROOT keeps working,
# but it's frozen at import time and should not be relied on for new code.
PROJECT_ROOT = _FALLBACK_PROJECT_ROOT


def _resolve_root(project_root):
    """Return a resolved Path for the project root. If `project_root` is
    None, fall back to the import-time constant and log a warning so the
    stale call site is visible in the System Log."""
    if project_root is None:
        logging.warning(
            "[FILE_TOOLS] No project_root passed — falling back to "
            "import-time PROJECT_ROOT=%s. This call site should pass "
            "project_root explicitly.", _FALLBACK_PROJECT_ROOT)
        return _FALLBACK_PROJECT_ROOT
    return Path(project_root).resolve()


# [onboard-jail-readonly-v1]
# Cache the app's built-in skills directory at import time. Computed
# from the skills module's own location, which is the same directory
# the skill catalog points the agent at.
try:
    import dev_center.core.skills as _skills_mod
    APP_SKILLS_DIR = (Path(_skills_mod.__file__).resolve().parent / "skills").resolve()
except Exception:
    APP_SKILLS_DIR = None


def _is_under(child: Path, parent: Path) -> bool:
    """Separator-aware "is child inside parent?" check. Avoids the
    classic /a/skills vs /a/skills_evil prefix-match bug."""
    try:
        return child.is_relative_to(parent)  # Python 3.9+
    except AttributeError:
        import os as _os
        return (str(child) == str(parent)
                or str(child).startswith(str(parent) + _os.sep))


def _jail(p, project_root=None, allow_app_skills=False):
    """Resolve `p` relative to the given project root and refuse any
    path that escapes it.

    If `allow_app_skills=True`, paths inside APP_SKILLS_DIR are also
    permitted. This is used ONLY by read_file so the agent can read
    its own built-in skill bodies from the catalog. Writes never set
    this flag, so the skills dir stays write-jailed.
    """
    root = _resolve_root(project_root)
    resolved = (Path(p) if Path(p).is_absolute() else (root / p)).resolve()

    if allow_app_skills and APP_SKILLS_DIR is not None:
        if _is_under(resolved, APP_SKILLS_DIR):
            return resolved

    if not _is_under(resolved, root) and resolved != root:
        raise ValueError(f"Path outside project: {p}")
    return resolved


def read_file(path, max_chars=None, line_start=None, line_end=None,
              hooks=None, project_root=None):
    if hooks:
        from dev_center.core.hooks import HookEvent
        hooks.fire(HookEvent.FILE_READ, path=path)
    fp = _jail(path, project_root=project_root, allow_app_skills=True)
    if not fp.exists():
        return None, f"file not found: {path}"
    text = fp.read_text(encoding="utf-8", errors="replace")
    if line_start is not None or line_end is not None:
        lines = text.splitlines(keepends=True)
        s = (line_start or 1) - 1
        e = line_end or len(lines)
        text = "".join(lines[s:e])
    if max_chars and len(text) > max_chars:
        shown = text[:max_chars]
        note = f"\n\n[TRUNCATED: {max_chars} of {len(text)} chars shown]"
        return shown + note, None
    return text, None


def write_file(path, content, session_id, hooks=None, project_root=None, dry_run=False):
    import re
    if content.strip().startswith("```"):
        content = re.sub(r"^```[a-zA-Z]*\n?", "", content.strip())
        content = re.sub(r"\n?```\s*$", "", content)

    if hooks and not dry_run:
        from dev_center.core.hooks import HookEvent
        hooks.fire(HookEvent.FILE_EDIT, path=path, action="write")
    fp = _jail(path, project_root=project_root)
    original = fp.read_text(encoding="utf-8", errors="replace") if fp.exists() else ""

    if fp.suffix == ".py":
        import py_compile
        import tempfile
        import os
        tmp = tempfile.NamedTemporaryFile(suffix=".py", delete=False, mode="w", encoding="utf-8")  # noqa: SIM115 — py_compile reopens by name; try/finally handles cleanup
        try:
            tmp.write(content)
            tmp.close()
            py_compile.compile(tmp.name, doraise=True)
        except py_compile.PyCompileError as e:
            return False, f"syntax error — file not saved: {e}"
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)

    if dry_run:
        return True, (original, content)

    fp.parent.mkdir(parents=True, exist_ok=True)
    if fp.suffix == ".py":
        import py_compile
        import tempfile
        import os
        tmp = tempfile.NamedTemporaryFile(suffix=".py", delete=False, mode="w", encoding="utf-8")  # noqa: SIM115 — py_compile reopens by name; try/finally handles cleanup
        try:
            tmp.write(content)
            tmp.close()
            py_compile.compile(tmp.name, doraise=True)
        except py_compile.PyCompileError as e:
            return False, f"syntax error — file not saved: {e}"
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
    _eid = record_edit(session_id, path, original, None, "write_file")
    fp.write_text(content, encoding="utf-8")
    try:  # patch28: best-effort shadow-branch commit
        from dev_center.core.session_store import commit_edit as _commit_edit
        _commit_edit(_eid, fp, session_id)
    except Exception:
        pass
    return True, f"written: {path}"


def apply_patch(path, diff_text, session_id, hooks=None, project_root=None, dry_run=False):

    if hooks:
        from dev_center.core.hooks import HookEvent
        hooks.fire(HookEvent.FILE_EDIT, path=path, action="patch")
    fp = _jail(path, project_root=project_root)
    if not fp.exists():
        return False, f"file not found: {path}"
    original = fp.read_text(encoding="utf-8", errors="replace")
    # The `patch` command itself needs a cwd. Use the same resolved root.
    root = _resolve_root(project_root)
    try:
        import subprocess
        import tempfile
        import os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".diff", delete=False, encoding="utf-8") as tf:
            tf.write(diff_text); diff_path = tf.name

        if dry_run:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".orig", delete=False, encoding="utf-8") as to:
                to.write(original); orig_path = to.name
            result = subprocess.run(["patch", "--no-backup-if-mismatch", "-p1", orig_path], input=diff_text, capture_output=True, text=True, cwd=str(root))
            os.unlink(diff_path)
            if result.returncode != 0:
                os.unlink(orig_path)
                return False, f"patch failed:\n{result.stderr or result.stdout}"
            patched = Path(orig_path).read_text(encoding="utf-8", errors="replace")
            os.unlink(orig_path)
            return True, (original, patched)

        result = subprocess.run(
            ["patch", "--no-backup-if-mismatch", "-p1", str(fp)],
            input=diff_text, capture_output=True, text=True, cwd=str(root))
        os.unlink(diff_path)
        if result.returncode != 0:
            return False, f"patch failed:\n{result.stderr or result.stdout}"
        _eid = record_edit(session_id, path, original, diff_text, "apply_patch")
        patched = fp.read_text(encoding="utf-8", errors="replace")
        try:  # patch28: best-effort shadow-branch commit
            from dev_center.core.session_store import commit_edit as _commit_edit
            _commit_edit(_eid, fp, session_id)
        except Exception:
            pass
        if fp.suffix == ".py":
            import py_compile
            import tempfile as tf2
            tmp = tf2.NamedTemporaryFile(suffix=".py", delete=False, mode="w", encoding="utf-8")  # noqa: SIM115 — py_compile reopens by name; try/finally handles cleanup
            try:
                tmp.write(patched)
                tmp.close()
                py_compile.compile(tmp.name, doraise=True)
            except py_compile.PyCompileError as e:
                fp.write_text(original, encoding="utf-8")
                return False, f"patch applied but syntax error — reverted: {e}"
            finally:
                if os.path.exists(tmp.name):
                    os.unlink(tmp.name)
        return True, patched[:3000] + ("\n[...truncated for verification]" if len(patched) > 3000 else "")
    except FileNotFoundError:
        return False, "patch command not found — install: sudo apt install patch"
