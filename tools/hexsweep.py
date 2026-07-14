#!/usr/bin/env python3
"""1146: the ONE hex-sweep tool (replaces per-file patches). Census-internal, column-0 import anchor, plain-vs-f-string aware, zero-remainder gated. Usage: --file <path> --map 'hex=token,...' [--allow hex,...] [--dry-run|--revert]"""
import sys, shutil, ast, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMPORT_ADD = "from craftwerk.ui_qt.shared import theme\n"

def arg(name, default=None):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default

def main():
    dry = "--dry-run" in sys.argv
    target = ROOT / arg("--file")
    bak = ROOT / "docs/.bak" / (target.name + ".presweep.bak")
    if "--revert" in sys.argv:
        shutil.copy(bak, target); print("↩️ REVERTED"); return
    mapping = dict(kv.split("=") for kv in arg("--map").split(","))
    allow = set((arg("--allow") or "").split(",")) - {""}
    src = target.read_text()
    resweep = "--resweep" in sys.argv
    if IMPORT_ADD in src and not resweep:
        print("❌ ABORT (nothing written): theme already imported - use --resweep for tail sweep"); sys.exit(1)

    # internal census: every hex in the file must be mapped or allowed
    census = {}
    for h in re.findall(r'#[0-9a-fA-F]{3,6}\b', src):
        census[h] = census.get(h, 0) + 1
    unmapped = set(census) - set(mapping) - allow
    if unmapped:
        print(f"❌ ABORT (nothing written): unmapped hexes {sorted(unmapped)} - extend --map or --allow"); sys.exit(1)

    # per-line replace: f-string lines get {theme.X}, plain lines get splice; comments skipped
    out, total, fstr_n = [], 0, 0
    for ln in src.splitlines(keepends=True):
        stripped = ln.lstrip()
        hexes = [h for h in mapping if h in ln]
        if not hexes or stripped.startswith("#"):
            out.append(ln); continue
        is_f = re.search(r'''f["']''', ln) is not None
        for h in hexes:
            n = ln.count(h)
            tok = mapping[h]
            ln = ln.replace(h, "{" + tok + "}" if is_f else '" + ' + tok + ' + "')
            total += n
            fstr_n += n if is_f else 0
        out.append(ln)
    new = "".join(out)

    # import at column 0 after the LAST module-level import
    lines = new.splitlines(keepends=True)
    idx = max(i for i, l in enumerate(lines) if re.match(r'^(from |import )\w', l))
    # skip past a continuation paren block
    while idx + 1 < len(lines) and (lines[idx].rstrip().endswith(("(", ",", "\\")) or (lines[idx+1].startswith((" ", ")")) and "(" in lines[idx])):
        idx += 1
        if lines[idx].lstrip().startswith(")") or lines[idx].rstrip().endswith(")"):
            break
    import re as _re
    already = _re.search(r'^from craftwerk\.ui_qt\.shared import [^\n]*\btheme\b', new, _re.M)
    _import_inserted = False
    if not already:
        lines.insert(idx + 1, IMPORT_ADD)
        new = "".join(lines)
        _import_inserted = True

    try:
        ast.parse(new)
    except SyntaxError as e:
        print(f"❌ ABORT (nothing written): syntax broke at line {e.lineno}: {lines[e.lineno-1].strip()[:70]}"); sys.exit(1)
    left = set(re.findall(r'#[0-9a-fA-F]{3,6}\b', new)) - allow
    # comment-line hexes survive deliberately
    left = {h for h in left if any(h in l and not l.lstrip().startswith("#") for l in new.splitlines())}
    if left:
        print(f"❌ ABORT (nothing written): hexes remain {sorted(left)}"); sys.exit(1)
    if dry:
        print(f"🔍 DRY RUN OK ({total} replacements, {fstr_n} f-string form, import at line {idx+2}, 0 unallowed hexes remain)"); return
    bak.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(target, bak)
    target.write_text(new)
    _imp = "; theme import added" if _import_inserted else ""
    print(f"✅ APPLIED ({total} replacements in {target.name}{_imp})")

if __name__ == "__main__":
    main()
