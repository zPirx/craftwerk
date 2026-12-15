"""An agent edit in Monaco is one undo step that leaves the user's own edits below it on the stack.

Runs the real editor page in a child process against the Monaco the user cached; skipped where none is cached.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MONACO = Path.home() / ".config" / "craftwerk" / "cache" / "monaco" / "package" / "min" / "vs" / "loader.js"


@pytest.mark.skipif(not MONACO.exists(), reason="no Monaco in ~/.config/craftwerk/cache - Settings -> Update Monaco")
def test_one_ctrl_z_undoes_the_whole_agent_edit(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu")
    tpl = ROOT / "src/craftwerk/ui_qt/assets/monaco_editor.html.tpl"
    run = subprocess.run(
        [sys.executable, str(ROOT / "tests/monaco_undo_probe.py"), str(tpl), str(tmp_path / "p.html")],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    lines = [ln for ln in run.stdout.splitlines() if ln.startswith("RES ")]
    assert lines, run.stdout[-2000:] + run.stderr[-2000:]
    for speed, r in json.loads(lines[0][4:]).items():
        assert r["after"] == "Ualpha BETA gamma delta\n", speed
        assert r["undo1"] == r["before"] == "Ualpha beta gamma\n", speed
        assert r["undo2"] == "alpha beta gamma\n", speed
