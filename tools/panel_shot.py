"""Render a craftwerk panel offscreen at a given width and save it as PNG slices, to check a layout by eye.

    python tools/panel_shot.py [--width 1085] [--panel settings] [--preset NAME] [--out DIR]

It runs on a copy of ~/.config/craftwerk (presets and benchmark results) in a temporary HOME, so nothing of the real
configuration is written. The slices land in DIR (a new temporary folder by default), 1400 px tall each.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CHILD = r"""
import sys
sys.path.insert(0, sys.argv[1] + "/tests")
from panel_driver import open_window, close, spin
from PySide6.QtWidgets import QScrollArea
out, width, preset = sys.argv[2], int(sys.argv[3]), sys.argv[4]
app, window = open_window(sys.argv[5])
panel = window.settings_panel
if preset:
    panel.model_combo.setCurrentText(preset)
area = panel.findChild(QScrollArea)
panel.setParent(None)
panel.resize(width, 1000)
panel.show()
spin(app, lambda: False, timeout=1.5)
img = area.widget().grab()
n = 0
for y in range(0, img.height(), 1400):
    img.copy(0, y, img.width(), min(1400, img.height() - y)).save(f"{out}/settings-{width}-{n}.png")
    n += 1
print(f"{n} slice(s) of {img.width()}x{img.height()} in {out}; min width {area.widget().minimumSizeHint().width()}, "
      f"sideways scroll {area.horizontalScrollBar().maximum()}")
close(app, window)
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--width", type=int, default=1085)
    ap.add_argument("--panel", choices=("settings",), default="settings")
    ap.add_argument("--preset", default="")
    ap.add_argument("--out")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="panel-shot-"))
    out = Path(a.out) if a.out else tmp / "shots"
    out.mkdir(parents=True, exist_ok=True)
    home, project = tmp / "home", tmp / "project"
    project.mkdir(parents=True)
    src = Path.home() / ".config" / "craftwerk"
    for sub in ("models", "bench"):
        if (src / sub).is_dir():
            shutil.copytree(src / sub, home / ".config" / "craftwerk" / sub)
    env = dict(os.environ, HOME=str(home), AGENTKERN_PROJECT_ROOT=str(project), QT_QPA_PLATFORM="offscreen")
    r = subprocess.run(
        [sys.executable, "-c", CHILD, str(ROOT), str(out), str(a.width), a.preset, str(project)],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    print(r.stdout.strip() or r.stderr[-1500:])
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
