"""The agent controller's comments and docstrings carry no patch, item or step id, and its docstrings stay short.

A ratchet: each file holds at most its CEILING of breaks, and a cleaned file stays at 0. The history an id names
lives in git and the patch log; a reader of the code has no store to resolve it in.
"""
import ast
import io
import re
import tokenize
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt"
ID = re.compile(r"\bpatch\s?\d+|\br-\d{2,4}\b|\bzpi-\d+|\bwg-\d+|\[[a-z0-9-]+-v\d\]|^#\s*\d{3,4}[a-z]?\b"
                r"|\(\d{3,4}[a-z]?\)|\b\d{3,4}[a-z]?:"
                r"|\b\d{3,4}[a-z]?/\d{3,4}[a-z]?\b", re.I)
ALIAS = re.compile(r"\bas _[A-Za-z]*\d{2,4}[a-z]?\b")
# breaks per file: comments with an id + docstrings with an id + docstrings over three lines + id-suffixed aliases
CEILING = {"agent_controller.py": 0, "bench.py": 0, "skills.py": 0, "common.py": 0, "__init__.py": 0,
           "chats.py": 0, "compaction.py": 0, "events.py": 0, "files.py": 0, "tokens.py": 0}


def breaks(path):
    src = path.read_text(encoding="utf-8")
    out = [f"{path.name}:{t.start[0]} comment {t.string[:60]!r}"
           for t in tokenize.generate_tokens(io.StringIO(src).readline)
           if t.type == tokenize.COMMENT and ID.search(t.string)]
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
            out += [f"{path.name}:{st.lineno} string statement" for st in body[1:] if isinstance(st, ast.Expr)
                    and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str)]
    out += [f"{path.name} alias {m}" for m in ALIAS.findall(src)]
    return out


def test_each_file_stays_at_or_under_its_ceiling():
    files = [UI / "agent_controller.py", *sorted((UI / "agent").glob("*.py"))]
    assert {f.name for f in files} == set(CEILING), "a new file of the controller takes a ceiling here"
    over = []
    for f in files:
        b = breaks(f)
        if len(b) > CEILING[f.name]:
            over += b
    assert over == []
