"""Pure file-tree selection + tri-state math (patch312/D1a).

No Qt. Operates on relative POSIX path strings (as scan_files returns).
Source of truth is a set of checked FILE paths; folder tri-state and the
"(N)" selected-count labels are DERIVED. Extracted from FileTreeModel so the
math is unit-testable without a QStandardItemModel; D1b rewires the model to
project from these functions (the data/view split).

Tri-state rule (byte-faithful to the old _update_parents_upward):
  a directory is CHECKED iff every immediate child is CHECKED;
  PARTIAL iff any immediate child is CHECKED or PARTIAL (but not all checked);
  else UNCHECKED. Child directories' states are themselves derived bottom-up,
  so the whole tree resolves to one fixpoint — identical to the old recursive
  setCheckState walk.

Count rule (byte-faithful to _count_checked_files):
  the label count under a directory is the number of CHECKED leaf FILES in its
  whole subtree (recursive), NOT immediate children.
"""

CHECKED = "checked"
PARTIAL = "partial"
UNCHECKED = "unchecked"


def _dir_prefix(d):
    """Normalize a dir key to a '<dir>/' prefix ('' = root matches all)."""
    if not d:
        return ""
    return d if d.endswith("/") else d + "/"


def files_under(all_files, dir_path):
    """Every file path in `all_files` inside `dir_path` (recursive). dir_path
    '' = the whole tree."""
    pre = _dir_prefix(dir_path)
    if pre == "":
        return [f for f in all_files]
    return [f for f in all_files if f.startswith(pre)]


def checked_leaf_count(all_files, checked, dir_path=""):
    """Recursive count of CHECKED leaf files under dir_path (the (N) label)."""
    cset = checked if isinstance(checked, set) else set(checked)
    return sum(1 for f in files_under(all_files, dir_path) if f in cset)


def selected_files(checked):
    """The selected file list (sorted) — mirror of get_selected_files."""
    return sorted(checked if isinstance(checked, set) else set(checked))


def immediate_children(all_files, dir_path=""):
    """(files, dirs) that are IMMEDIATE children of dir_path. Files are full
    relative paths; dirs are full relative dir paths (no trailing slash)."""
    pre = _dir_prefix(dir_path)
    files, dirs = [], set()
    for f in all_files:
        if pre and not f.startswith(pre):
            continue
        rest = f[len(pre):]
        if "/" in rest:
            dirs.add(pre + rest.split("/", 1)[0])
        else:
            files.append(f)
    return sorted(files), sorted(dirs)


def dir_state(all_files, checked, dir_path=""):
    """Tri-state of dir_path from its IMMEDIATE children (child dirs resolved
    recursively). Empty dir -> UNCHECKED (old rule: total==0 -> not checked)."""
    cset = checked if isinstance(checked, set) else set(checked)
    files, dirs = immediate_children(all_files, dir_path)
    total = len(files) + len(dirs)
    if total == 0:
        return UNCHECKED
    n_checked = 0
    n_partial = 0
    for f in files:
        if f in cset:
            n_checked += 1
    for d in dirs:
        st = dir_state(all_files, cset, d)
        if st == CHECKED:
            n_checked += 1
        elif st == PARTIAL:
            n_partial += 1
    if n_checked == total:
        return CHECKED
    if n_checked > 0 or n_partial > 0:
        return PARTIAL
    return UNCHECKED


def toggle_dir(all_files, checked, dir_path, on):
    """Return a NEW checked-set with every leaf file under dir_path set on/off
    (mirror of _set_children_state cascading to leaves)."""
    cset = set(checked)
    sub = set(files_under(all_files, dir_path))
    if on:
        cset |= sub
    else:
        cset -= sub
    return cset
