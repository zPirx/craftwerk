"""craftwerk's side of the agentkern seam: shared data, the prompt line, craftwerk's skills and the log sink."""

from pathlib import Path

from agentkern.config import set_host_paths, set_host_prompt, set_host_skills
from craftwerk.ui_qt.shared import host_keys
from agentkern.log_sink import add_log_sink

from craftwerk.ui_qt.shared import GLOBAL_CONFIG_DIR, global_logs

# Data craftwerk shares with the engine stays craftwerk's; a relative path resolves per project root.
HOST_FOLDER = ".craftwerk"
# craftwerk's own skills, offered to the agent beside the package skills; a project skill of one name wins.
SKILLS_DIR = Path(__file__).resolve().parent / "skills"


def wire_agentkern():
    """Point the engine at craftwerk's shared data, prompt line and skills; route its log lines to the panels."""
    from craftwerk.ui_qt.main_window import CRAFTWERK_PROMPT_LINE

    host_keys.register()  # craftwerk's own settings keys, before any AppConfig
    set_host_paths(
        context_dir=HOST_FOLDER + "/context",
        excludes_dir=HOST_FOLDER,
        settings_file=HOST_FOLDER + "/craftwerk_settings.json",
        config_dir=str(GLOBAL_CONFIG_DIR),
        scripts_dir=HOST_FOLDER + "/scripts",
    )
    set_host_prompt(CRAFTWERK_PROMPT_LINE)
    set_host_skills(str(SKILLS_DIR))
    from craftwerk import bench_tools

    bench_tools.register()  # read_llm_benchmarks and queue_llm_benchmark, taught by the measure-llm-server skill
    add_log_sink(global_logs.append)
