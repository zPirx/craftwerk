"""No hard-coded hex colour is left in craftwerk's Qt code outside theme.py; each lives in one theme token."""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt"
HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")


def test_no_hex_outside_the_theme():
    left = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "theme.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            code = line.split("  # ")[0]
            if HEX.search(code):
                left.append(f"{path.relative_to(SRC)}:{n}")
    assert left == []
