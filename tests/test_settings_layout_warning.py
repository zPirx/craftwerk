"""Building the settings panel parents no layout twice: the start of craftwerk logs no addChildLayout warning."""


def test_no_layout_is_parented_twice(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import qInstallMessageHandler
    from agentkern import config
    from agentkern.config import AppConfig

    monkeypatch.setitem(config._HOST_PATHS, "config_dir", str(tmp_path / "global"))
    seen = []
    previous = qInstallMessageHandler(lambda mode, ctx, msg: seen.append(msg))
    try:
        from craftwerk.ui_qt.components.settings import SettingsPanel

        panel = SettingsPanel(AppConfig(tmp_path / "project"), lambda *a: None)
    finally:
        qInstallMessageHandler(previous)
    assert [m for m in seen if "already has a parent" in m] == []
    panel.deleteLater()
