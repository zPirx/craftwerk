"""craftwerk keeps its shared data, names itself in the prompt, offers its skills and hears the engine's logs."""

from agentkern import config, log_sink, skills

from craftwerk import engine_host


def test_wire_points_the_engine_at_craftwerk_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "_HOST_PATHS", dict.fromkeys(config._HOST_PATHS))
    monkeypatch.setattr(log_sink, "_SINKS", [])
    monkeypatch.setattr(config, "_HOST", {"prompt": None, "skills_dir": None})
    engine_host.wire_agentkern()
    context_dir, excludes_file = config.host_paths(tmp_path)
    assert context_dir == tmp_path / ".craftwerk" / "context"
    assert excludes_file == tmp_path / ".craftwerk" / "excludes.txt"
    assert config.user_dir() == engine_host.GLOBAL_CONFIG_DIR
    project = config.ProjectConfig(tmp_path)
    assert project.config_file == tmp_path.resolve() / ".craftwerk" / "craftwerk_settings.json"
    assert project.scripts_dir == tmp_path.resolve() / ".craftwerk" / "scripts"
    assert log_sink._SINKS == [engine_host.global_logs.append]
    from craftwerk.ui_qt.main_window import CRAFTWERK_PROMPT_LINE

    assert config.host_prompt() == CRAFTWERK_PROMPT_LINE
    catalog = {s.name: s.source for s in skills.discover_skills(tmp_path)}
    assert catalog["debug-instrumentation"] == catalog["ui-theming"] == "host"
