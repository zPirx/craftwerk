from pathlib import Path
import os

DEFAULT_EXCLUDES = [
    'tests', 'node_modules', 'target', 'dist', 'build', 'deployed', 'backups',
    '__pycache__', '.pytest_cache', '.git', '.vite', '.idea', '.vscode',
    'output', 'data/db', 'data/temp', 'workspace', 'legacy',
    '.pyc', '.pyo', '.mp4', '.png', '.jpg', '.db', '.sqlite3', '.zip', '.ico',
    '*.bak_*', '*.backup_*'
]

def get_excludes():
    """Load the project's exclude patterns. Lives in .craftwerk/excludes.txt"""
    import os
    from pathlib import Path
    project_root = os.environ.get("DEV_CENTER_PROJECT_ROOT",
        os.environ.get("DEV_CENTER_PROJECT_ROOT", "."))
    from agentkern.config import dc_dir as _dc665
    ex_file = _dc665(project_root) / "excludes.txt"
    if not ex_file.exists():
        # patch664: legacy fallback - non-migrated projects still use .dev_center/
        legacy = Path(project_root) / ".dev_center" / "excludes.txt"
        if legacy.exists():
            return [l.strip() for l in legacy.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not ex_file.exists():
        ex_file.parent.mkdir(parents=True, exist_ok=True)
        ex_file.write_text("\n".join(DEFAULT_EXCLUDES), encoding="utf-8")
        return DEFAULT_EXCLUDES
    return [line.strip() for line in ex_file.read_text(encoding="utf-8").splitlines() if line.strip()]

def is_excluded(path: Path, root_path: Path, excludes: list) -> bool:
    try:
        parts = path.relative_to(root_path).parts
        rel = str(path.relative_to(root_path))
    except ValueError: return True

    import fnmatch
    for ex in excludes:
        if ex in parts: return True
        if path.suffix == ex: return True
        if fnmatch.fnmatch(path.name, ex): return True
        if rel.startswith(ex) or ("/" + ex + "/") in ("/" + rel + "/"): return True
    return False

def scan_files(apply_excludes=True, progress_cb=None, root=None):
    # patch302: explicit root (thread-safe; no cwd dependency / os.chdir).
    root = Path(root).resolve() if root is not None else Path(".").resolve()
    excludes = get_excludes() if apply_excludes else []
    file_list = []

    for dirpath, dirnames, filenames in os.walk(root):
        curr_dir = Path(dirpath)
        if apply_excludes:
            dirnames[:] = [d for d in dirnames if not is_excluded(curr_dir / d, root, excludes)]
        for f in filenames:
            p = curr_dir / f
            if apply_excludes and is_excluded(p, root, excludes): continue
            file_list.append(p.relative_to(root))
    return sorted(file_list)

def build_tree_text(selected_paths, root_name="project"):
    if not selected_paths: return ""
    tree = {}
    for p in selected_paths:
        curr = tree
        for part in p.parts:
            if part not in curr: curr[part] = {}
            curr = curr[part]
    lines = [root_name + "/"]
    def render(node, prefix):
        keys = sorted(node.keys(), key=lambda k: (len(node[k])==0, k.lower()))
        for i, k in enumerate(keys):
            is_last = (i == len(keys) - 1)
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{k}{'/' if node[k] else ''}")
            if node[k]:
                render(node[k], prefix + ("    " if is_last else "│   "))
    render(tree, "")
    return "\n".join(lines)


