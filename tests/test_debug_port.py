"""A --debug launch opens CDP on CW_DEBUG_PORT, else 9223 where tools/jseval.py looks; no --debug opens none."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_the_debug_port_follows_the_launcher():
    from craftwerk.main import debug_port

    assert debug_port(["run.py"], {}) is None
    assert debug_port(["run.py", "--debug"], {}) == 9223
    assert debug_port(["run.py", "--debug"], {"CW_DEBUG_PORT": "9300"}) == 9300
    assert debug_port(["run.py", "--d"], {}) == 9223


def test_no_launch_path_names_9222():
    root = Path(__file__).resolve().parents[1]
    for rel in ("src/craftwerk/main.py", "src/craftwerk/ui_qt/main_window.py", "run.sh", "tools/jseval.py"):
        assert "9222" not in (root / rel).read_text(encoding="utf-8"), rel
