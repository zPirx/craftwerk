"""Per-project file context with preset resolution.

Extracted from shared.py in patch 13b.
"""

import threading
from pathlib import Path
from craftwerk.ui_qt.shared import theme

from .patterns import _match_glob_or_regex


class _LazyLogs:
    """Deferred proxy for the global_logs singleton (see processes.py)."""
    _real = None
    def append(self, *a, **k):
        if _LazyLogs._real is None:
            from craftwerk.ui_qt.shared import global_logs as _g
            _LazyLogs._real = _g
        return _LazyLogs._real.append(*a, **k)


global_logs = _LazyLogs()

class SimpleProjectContext:
    """Lightweight project context used by the agent's tool registry.
    The previous version left file_cache empty, which broke search_files,
    search_file_content, and select_files — they all iterate over file_cache.
    We now scan on init using core.scanner.scan_files (same logic as the
    explorer panel uses)."""

    # Cache freshness window. Two seconds comfortably covers a single
    # agent turn's parallel tool batch (typical batch finishes in <1s)
    # while still guaranteeing the user sees fresh results across turns.
    _CACHE_TTL_SECONDS = 2.0

    def __init__(self, root: Path, config, host=None):
        self.project_root = root
        self.config = config
        self.host = host  # main window or anything with .explorer_panel
        self.file_cache: list[Path] = []
        # TTL machinery — see hotfix53. The lock serializes scans so a
        # parallel tool batch fires one os.walk, not N.
        self._cache_lock = threading.Lock()
        self._cache_built_at = 0.0
        self._refresh_file_cache()

    def _refresh_file_cache_if_stale(self):
        """Re-scan only if the cache is older than _CACHE_TTL_SECONDS.
        Thread-safe: concurrent callers in the same parallel batch all
        see the cache as fresh after the first one finishes scanning."""
        import time
        now = time.monotonic()
        # Fast path — no lock needed if cache is still fresh.
        if now - self._cache_built_at < self._CACHE_TTL_SECONDS:
            return
        # Slow path — take the lock and re-check (another thread may
        # have refreshed while we were waiting).
        with self._cache_lock:
            now = time.monotonic()
            if now - self._cache_built_at < self._CACHE_TTL_SECONDS:
                return
            self._refresh_file_cache()

    def _refresh_file_cache(self):
        """Walk the project (honoring excludes.txt) and cache relative paths.
        Always re-scans, bypassing the TTL. Updates the freshness stamp."""
        import os
        import time
        from agentkern.scanner import scan_files
        old_cwd = os.getcwd()
        try:
            os.chdir(self.project_root)
            self.file_cache = list(scan_files(apply_excludes=True))
            self._cache_built_at = time.monotonic()
        except Exception as e:
            global_logs.append("System Log",
                f"[CONTEXT] file scan failed: {e}")
            self.file_cache = []
        finally:
            os.chdir(old_cwd)

    def get_selected_files(self):
        return set()

    def select_files_by_pattern(self, pattern, action):
        """Select files in the explorer matching a glob pattern.
        Patterns are globs by default ('src/**/*.py'). Prefix with 're:'
        for regex matching. action: 'replace' | 'add' | 'remove'. Returns
        the list of matched relative paths."""
        self._refresh_file_cache_if_stale()  # hotfix53
        matched = []
        for rel in self.file_cache:
            s = str(rel)
            if _match_glob_or_regex(s, pattern):
                matched.append(s)
        self._apply_selection(matched, action)
        return matched

    def clear_selection(self):
        """Uncheck everything in the explorer (if it's wired)."""
        self._apply_selection([], "replace")
        return None

    def _load_context_by_name(self, name: str) -> str:
        """Find a preset by name (case-insensitive, optional folder prefix),
        read its files and patterns, and apply them to the explorer's
        selection. Returns a human-readable status string for the agent."""
        import json as _json
        ctx_dir = self.project_root / ".craftwerk" / "context"
        if not ctx_dir.exists():
            return f"Error: context directory does not exist at {ctx_dir}"

        # Find matching JSON by stem or relative path
        candidates = list(ctx_dir.rglob("*.json"))
        target = None
        wanted = name.strip().lower()
        for c in candidates:
            stem = c.stem.lower()
            rel = str(c.relative_to(ctx_dir)).lower().replace(".json", "")
            if stem == wanted or rel == wanted or wanted in (stem, rel):
                target = c
                break
        if target is None:
            # Try partial match
            for c in candidates:
                if wanted in c.stem.lower():
                    target = c
                    break
        if target is None:
            return f"Error: no preset named '{name}' found in .craftwerk/context/"

        try:
            data = _json.loads(target.read_text(encoding="utf-8"))
        except Exception as e:
            return f"Error: could not parse {target.name}: {e}"

        explicit = list(data.get("files", []) or [])
        patterns = list(data.get("patterns", []) or [])

        # Resolve patterns against file_cache. Globs by default; prefix
        # 're:' for explicit regex. See hotfix51. hotfix53: refresh cache
        # first so newly-dropped files are visible to patterns.
        self._refresh_file_cache_if_stale()
        present = [f for f in explicit if (Path(self.project_root) / f).exists()]
        missing = len(explicit) - len(present)
        resolved = set(present)
        for pat in patterns:
            for rel in self.file_cache:
                if _match_glob_or_regex(str(rel), pat):
                    resolved.add(str(rel))

        # Apply to explorer
        self._apply_selection(sorted(resolved), "replace")
        return (f"Loaded preset '{target.stem}': "
                f"{len(explicit)} explicit + {len(patterns)} patterns "
                f"→ {len(resolved)} files selected in explorer."
                + (f" {missing} explicit file(s) no longer exist." if missing else ""))

    def _apply_selection(self, paths, action="replace"):
        """Batch-mutate with signal storm suppressed."""
        try:
            try:
                import traceback as _tb
                from craftwerk.ui_qt.shared import global_logs as _gl
                _stk = "".join(_tb.format_stack(limit=4)[:-1]).strip().replace(chr(10), " <- ")
                _gl.trace("System Log",
                    f"[SEL-TRACE] _apply_selection action={action} "
                    f"n={len(list(paths) if paths else [])} caller={_stk[-300:]}")
            except Exception:
                pass
            host = getattr(self, "host", None)
            if host is None or not hasattr(host, "explorer_panel"):
                global_logs.append("System Log", "[CONTEXT] _apply_selection: no explorer panel reachable")
                return

            from PySide6.QtCore import Qt as _Qt
            from PySide6.QtGui import QColor as _QColor
            import re as _re

            model = host.explorer_panel.file_model
            target = set(str(p) for p in paths)
            touched_parents = set()

            def walk_files(node, fn):
                for i in range(node.rowCount()):
                    ch = node.child(i, 0)
                    if ch.data(_Qt.UserRole + 1) == "file":
                        fn(ch)
                    else:
                        walk_files(ch, fn)

            def set_state(item, new_state):
                if item.checkState() == new_state:
                    return False
                item.setCheckState(new_state)
                base_name = item.data(_Qt.UserRole).split("/")[-1] if item.data(_Qt.UserRole) else item.text()
                base_name = _re.sub(r' \(\d+\)$', '', base_name)
                base_color = theme.FG_FAINT if base_name.startswith('.') else theme.EDITOR_FG
                if new_state == _Qt.CheckState.Checked:
                    item.setForeground(_QColor("{theme.LINK_ALT}"))
                else:
                    item.setForeground(_QColor(base_color))
                p = item.parent()
                if p is not None:
                    touched_parents.add(id(p))
                    if not hasattr(model, "_hf61_parent_index"):
                        model._hf61_parent_index = {}
                    model._hf61_parent_index[id(p)] = p
                return True

            def do_uncheck(c):
                set_state(c, _Qt.CheckState.Unchecked)

            def do_check_if_in_target(c):
                if c.data(_Qt.UserRole) in target:
                    set_state(c, _Qt.CheckState.Checked)

            def do_uncheck_if_in_target(c):
                if c.data(_Qt.UserRole) in target:
                    set_state(c, _Qt.CheckState.Unchecked)

            prev_updating = getattr(model, "_is_updating", False)
            model._is_updating = True
            if not hasattr(model, "_hf61_parent_index"):
                model._hf61_parent_index = {}
            model._hf61_parent_index.clear()
            touched_parents.clear()

            if action == "replace":
                walk_files(model.invisibleRootItem(), do_uncheck)
                walk_files(model.invisibleRootItem(), do_check_if_in_target)
            elif action == "add":
                walk_files(model.invisibleRootItem(), do_check_if_in_target)
            elif action == "remove":
                walk_files(model.invisibleRootItem(), do_uncheck_if_in_target)

            to_fix = set()
            for pid in touched_parents:
                p = model._hf61_parent_index.get(pid)
                while p is not None:
                    to_fix.add(id(p))
                    model._hf61_parent_index[id(p)] = p
                    p = p.parent()

            def count_checked(item):
                n = 0
                for i in range(item.rowCount()):
                    ch = item.child(i, 0)
                    if ch.data(_Qt.UserRole + 1) == "file":
                        if ch.checkState() == _Qt.CheckState.Checked:
                            n += 1
                    else:
                        n += count_checked(ch)
                return n

            def depth(p):
                d = 0
                while p.parent() is not None:
                    d += 1
                    p = p.parent()
                return d

            fix_items = sorted(
                (model._hf61_parent_index[pid] for pid in to_fix),
                key=depth, reverse=True
            )
            for parent in fix_items:
                total = parent.rowCount()
                checked = 0
                partial = 0
                for i in range(total):
                    cs = parent.child(i, 0).checkState()
                    if cs == _Qt.CheckState.Checked:
                        checked += 1
                    elif cs == _Qt.CheckState.PartiallyChecked:
                        partial += 1
                base_name = parent.data(_Qt.UserRole).split("/")[-1] if parent.data(_Qt.UserRole) else parent.text()
                base_name = _re.sub(r' \(\d+\)$', '', base_name)
                base_color = theme.FG_FAINT if base_name.startswith('.') else theme.EDITOR_FG
                if checked == total and total > 0:
                    state = _Qt.CheckState.Checked
                    color = _QColor("{theme.LINK_ALT}")
                elif checked > 0 or partial > 0:
                    state = _Qt.CheckState.PartiallyChecked
                    color = _QColor(theme.WARN)
                else:
                    state = _Qt.CheckState.Unchecked
                    color = _QColor(base_color)
                parent.setCheckState(state)
                sel_count = count_checked(parent)
                parent.setText(f"{base_name} ({sel_count})" if sel_count > 0 else base_name)
                parent.setForeground(color)

            model._is_updating = prev_updating
            model._hf61_parent_index.clear()

            # patch110: REPAINT pass. Source-side setCheckState above updates
            # data but does not repaint a freshly-loaded proxy generation
            # (guardrail §8). Drive the checked leaves through the PROXY via
            # setData(CheckStateRole) — the user-click path — so the view
            # paints and folder tri-state recomputes. Checked-only: unchecks
            # were already applied source-side and a reloaded model starts
            # all-unchecked. Best-effort; never aborts the apply.
            try:
                proxy = getattr(host.explorer_panel, "proxy_model", None)
                if proxy is not None and target:
                    from PySide6.QtCore import QModelIndex as _QMI

                    def _repaint(parent):
                        for r in range(proxy.rowCount(parent)):
                            ix = proxy.index(r, 0, parent)
                            if proxy.data(ix, _Qt.UserRole + 1) == "file":
                                if proxy.data(ix, _Qt.UserRole) in target:
                                    proxy.setData(ix, _Qt.CheckState.Checked,
                                                  _Qt.CheckStateRole)
                            _repaint(ix)
                    _repaint(_QMI())
            except Exception as _e:
                global_logs.append("System Log",
                    f"[CONTEXT] _apply_selection proxy repaint failed: {_e}")

            # patch338/D1b: source-of-truth rebuild. set_state/setCheckState
            # ran under _is_updating (no on_item_changed -> no _sync_checked)
            # and the patch110 proxy repaint is checked-only, so unchecks never
            # reached model.checked. Authoritatively rebuild from real checkstate.
            try:
                _ck = set()
                def _collect(node):
                    for i in range(node.rowCount()):
                        ch = node.child(i, 0)
                        if ch.data(_Qt.UserRole + 1) == "file":
                            if ch.checkState() == _Qt.CheckState.Checked:
                                _ck.add(ch.data(_Qt.UserRole))
                        else:
                            _collect(ch)
                _collect(model.invisibleRootItem())
                model.checked = _ck
            except Exception as _e:
                global_logs.append("System Log", f"[CONTEXT] checked rebuild failed: {_e}")
            model.selectionChanged.emit(model.get_selected_count())

        except Exception as e:
            try:
                model._is_updating = prev_updating
            except Exception:
                pass
            global_logs.append("System Log", f"[CONTEXT] _apply_selection failed: {e}")
