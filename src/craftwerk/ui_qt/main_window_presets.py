"""Favorites preset loading for the main window.

Extracted from main_window.py in patch 15. Free functions taking the
window instance; they drive window.project_context and
window.context_panel exactly as the original methods did. All imports
are deferred inside the functions (as in the originals).

The CraftwerkWindow keeps thin @Slot-decorated delegate methods that
call these — Qt requires the decorator on the connected method.
"""

def load_preset_from_favorites(window, json_path: str):
    """Replace the explorer selection with the files from a single
    preset JSON. Same behavior as ContextPanel uncheck-all → check-this."""
    import json as _json
    from pathlib import Path as _P
    try:
        data = _json.loads(_P(json_path).read_text(encoding="utf-8"))
        files = list(data.get("files", []) or [])
        patterns = list(data.get("patterns", []) or [])
        # Use the project context's selection machinery, which already
        # knows how to apply files + patterns to the explorer.
        ctx = window.project_context
        # Replace the selection: clear, then add resolved paths
        ctx.clear_selection()
        if patterns:
            # Use the pattern path for patterns
            for pat in patterns:
                ctx.select_files_by_pattern(pat, "add")
        present = [f for f in files if (_P(ctx.project_root) / f).exists()]
        if present:
            # Apply explicit files via the internal helper
            ctx._apply_selection(present, "add")
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log",
            f"[FAVORITES] loaded preset {_P(json_path).name} "
            f"({len(present)} files + {len(patterns)} patterns"
            + (f", {len(files) - len(present)} missing" if len(files) > len(present) else "") + ")")
        # hotfix52: reflect solo preset in context panel so the
        # checkbox matches what was just loaded into the explorer.
        try:
            if hasattr(window, "context_panel") and hasattr(
                    window.context_panel, "check_presets_by_paths"):
                window.context_panel.check_presets_by_paths([json_path])
        except Exception as e:
            global_logs.append("System Log",
                f"[FAVORITES] context panel sync failed: {e}")
    except Exception as e:
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log",
            f"[FAVORITES] load preset failed: {e}")

def load_preset_folder_from_favorites(window, folder_path: str):
    """Replace the explorer selection with the UNION of every preset
    JSON inside the folder."""
    import json as _json
    from pathlib import Path as _P
    folder = _P(folder_path)
    if not folder.is_dir():
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log",
            f"[FAVORITES] folder gone: {folder_path}")
        return
    all_files = []
    all_patterns = []
    for jp in sorted(folder.glob("*.json")):
        try:
            data = _json.loads(jp.read_text(encoding="utf-8"))
            all_files.extend(data.get("files", []) or [])
            all_patterns.extend(data.get("patterns", []) or [])
        except Exception:
            continue
    ctx = window.project_context
    ctx.clear_selection()
    if all_patterns:
        for pat in all_patterns:
            ctx.select_files_by_pattern(pat, "add")
    if all_files:
        ctx._apply_selection(all_files, "add")
    from craftwerk.ui_qt.shared import global_logs
    # hotfix52: reflect folder preset in context panel
    try:
        preset_paths = [str(p) for p in sorted(folder.glob("*.json"))]
        if hasattr(window, "context_panel") and hasattr(
                window.context_panel, "check_presets_by_paths"):
            window.context_panel.check_presets_by_paths(preset_paths)
    except Exception as e:
        global_logs.append("System Log",
            f"[FAVORITES] context panel folder sync failed: {e}")
    global_logs.append("System Log",
        f"[FAVORITES] loaded folder-favorite {folder.name} "
        f"({len(all_files)} files + {len(all_patterns)} patterns from "
        f"{len(list(folder.glob('*.json')))} preset(s))")
