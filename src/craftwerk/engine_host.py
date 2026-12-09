"""craftwerk's side of the agentkern seam: where shared data lives and where engine log lines go."""
from agentkern.config import set_host_paths
from agentkern.log_sink import add_log_sink

from craftwerk.ui_qt.shared import GLOBAL_CONFIG_DIR, global_logs

# Data craftwerk shares with the engine stays craftwerk's; a relative path resolves per project root.
HOST_FOLDER = ".craftwerk"


def wire_agentkern():
    """Point the engine at craftwerk's shared data and route its log lines into craftwerk's log panels."""
    set_host_paths(context_dir=HOST_FOLDER + "/context", excludes_dir=HOST_FOLDER,
                   settings_file=HOST_FOLDER + "/craftwerk_settings.json",
                   config_dir=str(GLOBAL_CONFIG_DIR), scripts_dir=HOST_FOLDER + "/scripts")
    add_log_sink(global_logs.append)
