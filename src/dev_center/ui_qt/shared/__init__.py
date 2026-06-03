import json
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QProcess


GLOBAL_CONFIG_DIR = Path.home() / ".config" / "dev_center"
PROJECTS_FILE = GLOBAL_CONFIG_DIR / "projects.json"


# === Re-exports from leaf submodules (patch 13a) =====================
from .patterns import _compile_pattern, _match_glob_or_regex
from .projects import (
    SCAFFOLD_INSTRUCTIONS_TEMPLATE, load_projects, save_project,
    remove_project_from_list, scaffold_dev_center,
)
# === End re-exports (patch 13a) ======================================

# === Re-exports from coupled submodules (patch 13b) ==================
from .logs import LogManager
from .processes import ScriptProcessManager, LLMProcessManager
from .context import SimpleProjectContext
from .wheel_filter import _install_wheel_filter_globally
# === End re-exports (patch 13b) ======================================

# === Singletons + wiring (patch 13b) =================================
# Instantiated here, where both LogManager and LLMProcessManager are
# visible. global_logs and llm_manager were module-level singletons in
# the original shared.py; consumers import them unchanged.

global_logs = LogManager()
llm_manager = LLMProcessManager()
llm_manager.log_emitted.connect(
    lambda msg: global_logs.append("LLM Server Log", msg.strip()))
# === End singletons + wiring (patch 13b) ============================


