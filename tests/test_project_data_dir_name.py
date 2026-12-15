"""craftwerk reaches the engine's project folder by project_data_dir, the name agentkern 0.1.5 carries."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "craftwerk"


def test_no_module_imports_dc_dir_from_the_engine():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "agentkern.config":
                offenders += [str(path.relative_to(SRC)) for a in node.names if a.name == "dc_dir"]
    assert offenders == []
