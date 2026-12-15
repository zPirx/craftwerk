"""Opening the settings panel writes nothing: a control writes only when the user moves it."""


def _build(cfg):
    from craftwerk.ui_qt.components.settings import SettingsPanel

    saves = []
    orig = cfg.save
    cfg.save = lambda: (saves.append(1), orig())
    panel = SettingsPanel(cfg, lambda *a: None)
    cfg.save = orig
    return panel, saves


def test_a_first_open_records_no_fold_state(qapp, tmp_path, monkeypatch):
    from agentkern import config
    from agentkern.config import AppConfig

    monkeypatch.setitem(config._HOST_PATHS, "config_dir", str(tmp_path / "global"))
    cfg = AppConfig(tmp_path / "project")
    panel, _ = _build(cfg)
    assert "settings_collapsed" not in cfg.settings
    panel.deleteLater()


def test_a_second_open_saves_nothing_and_the_budget_is_a_dial(qapp, tmp_path, monkeypatch):
    from agentkern import config
    from agentkern.config import AppConfig

    monkeypatch.setitem(config._HOST_PATHS, "config_dir", str(tmp_path / "global"))
    cfg = AppConfig(tmp_path / "project")
    first, _ = _build(cfg)  # a fresh config may take the first model as its choice
    panel, saves = _build(cfg)
    assert saves == []
    assert panel.bgt_lbl.text() == "unlimited" and "thinking_budget_tokens" not in cfg.settings
    panel.bgt_slider.setValue(4096)
    assert cfg.settings["thinking_budget_tokens"] == 4096 and panel.bgt_lbl.text() == "4,096 tok"
    panel.bgt_slider.setValue(0)
    assert "thinking_budget_tokens" not in cfg.settings and panel.bgt_lbl.text() == "unlimited"
    first.deleteLater()
    panel.deleteLater()
