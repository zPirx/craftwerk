"""The terminal's add-environment button asks through a Qt dialog and saves the command it is given."""

from types import SimpleNamespace

from craftwerk.ui_qt.components import terminal


class _Cfg:
    def __init__(self):
        self.settings = {}
        self.saved = 0

    def save(self):
        self.saved += 1


def _panel():
    combo = SimpleNamespace(current=None)
    combo.setCurrentText = lambda t: setattr(combo, "current", t)
    return SimpleNamespace(app_config=_Cfg(), _load_envs=lambda: None, env_combo=combo)


def test_a_given_command_is_saved_and_selected(qapp, monkeypatch):
    monkeypatch.setattr(terminal.QInputDialog, "getText", lambda *a, **k: ("  conda activate ml  ", True))
    p = _panel()
    terminal.TerminalPanel._add_env(p)
    assert p.app_config.settings["saved_envs"] == ["source venv/bin/activate", "conda activate ml"]
    assert p.env_combo.current == "conda activate ml" and p.app_config.saved == 1


def test_a_cancelled_dialog_saves_nothing(qapp, monkeypatch):
    monkeypatch.setattr(terminal.QInputDialog, "getText", lambda *a, **k: ("conda activate ml", False))
    p = _panel()
    terminal.TerminalPanel._add_env(p)
    assert p.app_config.settings == {} and p.app_config.saved == 0
