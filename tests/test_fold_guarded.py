"""Every settings fold opens through _fold_guarded: painting held off until the relayout lands, state saved by key."""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_a_fold_holds_painting_then_releases_it_and_saves_its_state():
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget
    from craftwerk.ui_qt.components.settings import SettingsPanel
    app = QApplication.instance() or QApplication([])
    top = QWidget()
    body, btn = QWidget(top), QPushButton(top)
    top.show()
    saved = []
    cfg = SimpleNamespace(settings={}, save=lambda: saved.append(1))
    panel = SimpleNamespace(window=lambda: top, app_config=cfg)
    SettingsPanel._fold_guarded(panel, body, True, btn, "Fonts", key="Fonts")
    assert not top.updatesEnabled() and body.isVisibleTo(top) and btn.text() == "▼ Fonts"
    end = time.time() + 2
    while not top.updatesEnabled() and time.time() < end:
        app.processEvents()
    assert top.updatesEnabled()
    assert cfg.settings["settings_collapsed"] == {"Fonts": True} and saved == [1]
    SettingsPanel._fold_guarded(panel, body, False, btn, "Fonts")
    assert btn.text() == "▶ Fonts" and not body.isVisibleTo(top) and saved == [1]


def test_no_fold_toggles_visibility_bare():
    text = "\n".join(p.read_text(encoding="utf-8")
                     for p in sorted((ROOT / "src/craftwerk/ui_qt/components/settings").glob("*.py")))
    assert text.count("setVisible(checked)") == 1
    assert text.count("self._fold_guarded(") == 7  # the section restore calls it too
