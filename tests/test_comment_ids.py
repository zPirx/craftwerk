"""No comment or docstring carries a patch, item or step id, and docstrings stay short, in every Python file.

A ratchet: a file holds exactly its CEILING of breaks, so cleaning one lowers its number here and a new file starts at
0. The history an id names lives in git and the patch log; a reader of the code has no store to resolve it in.
"""

import ast
import io
import re
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(
    r"\bpatch\s?\d+|\br-\d{2,4}\b|\bzpi-\d+|\bwg-\d+|\[[a-z0-9-]+-v\d\]|^#\s*\d{3,4}[a-z]?\b"
    r"|\(\d{3,4}[a-z]?\)|\b\d{3,4}[a-z]?:"
    r"|\b\d{3,4}[a-z]?/\d{3,4}[a-z]?\b",
    re.I,
)
ALIAS = re.compile(r"\bas _[A-Za-z]*\d{2,4}[a-z]?\b")
# breaks per file: comments with an id + docstrings with an id + long docstrings + id-suffixed aliases
CEILING = {}  # the breaks a file may hold: none, in any file


def breaks(path):
    src = path.read_text(encoding="utf-8")
    out = [
        f"{path.name}:{t.start[0]} comment {t.string[:60]!r}"
        for t in tokenize.generate_tokens(io.StringIO(src).readline)
        if t.type == tokenize.COMMENT and ID.search(t.string)
    ]
    tree = ast.parse(src)
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            d = ast.get_docstring(n) or ""
            line = getattr(n, "lineno", 1)
            limit = 10 if isinstance(n, ast.Module) else 3
            if ID.search(d):
                out.append(f"{path.name}:{line} docstring with an id")
            if len(d.splitlines()) > limit:
                out.append(f"{path.name}:{line} docstring of {len(d.splitlines())} lines")
        body = getattr(n, "body", None)
        if isinstance(body, list):  # a string statement past the first is no docstring, only dead text
            out += [
                f"{path.name}:{st.lineno} string statement"
                for st in body[1:]
                if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str)
            ]
    out += [f"{path.name} alias {m}" for m in ALIAS.findall(src)]
    return out


def files():
    return sorted(
        [
            *(ROOT / "src").rglob("*.py"),
            *(ROOT / "tests").rglob("*.py"),
            *(ROOT / "tools").rglob("*.py"),
            ROOT / "run.py",
        ]
    )


def test_each_file_holds_exactly_its_ceiling():
    off = {}
    for f in files():
        rel = f.relative_to(ROOT).as_posix()
        n = len(breaks(f))
        if n != CEILING.get(rel, 0):
            off[rel] = (n, CEILING.get(rel, 0), breaks(f)[:3])
    assert off == {}, "a file over its ceiling gained a break; one under it lowers its ceiling here"


def test_every_ceiling_names_a_file():
    assert sorted(k for k in CEILING if not (ROOT / k).is_file()) == []
