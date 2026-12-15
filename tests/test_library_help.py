"""The Library's help pages live in the package, every index link resolves, and none carries the old name."""

import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_every_index_link_resolves_and_the_old_name_is_gone():
    from craftwerk.ui_qt.components.library import _HELP_DIR

    index = (_HELP_DIR / "index.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)]+\.md)\)", index)
    assert len(links) == 6 and all((_HELP_DIR / name).is_file() for name in links)
    for page in _HELP_DIR.glob("*.md"):
        text = page.read_text(encoding="utf-8")
        assert "Dev-Center" not in text and ".craftwerk/" not in text, page.name
