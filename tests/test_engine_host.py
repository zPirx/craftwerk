"""craftwerk keeps the data it shares with the engine in its own folders and hears the engine's log lines."""
from agentkern import config, log_sink

from craftwerk import engine_host


def test_wire_points_the_engine_at_craftwerk_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "_HOST_PATHS", dict.fromkeys(config._HOST_PATHS))
    monkeypatch.setattr(log_sink, "_SINKS", [])
    engine_host.wire_agentkern()
    context_dir, excludes_file = config.host_paths(tmp_path)
    assert context_dir == tmp_path / ".craftwerk" / "context"
    assert excludes_file == tmp_path / ".craftwerk" / "excludes.txt"
    assert config.user_dir() == engine_host.GLOBAL_CONFIG_DIR
    project = config.ProjectConfig(tmp_path)
    assert project.config_file == tmp_path.resolve() / ".craftwerk" / "craftwerk_settings.json"
    assert project.scripts_dir == tmp_path.resolve() / ".craftwerk" / "scripts"
    assert log_sink._SINKS == [engine_host.global_logs.append]
