"""Shared UI state and helpers: the log and LLM-server singletons, project persistence, contexts and processes."""

from .projects import GLOBAL_CONFIG_DIR, load_projects, save_project, remove_project_from_list, scaffold_craftwerk
from .logs import LogManager
from .processes import ScriptProcessManager, LLMProcessManager
from .context import SimpleProjectContext

# one instance of each, created where both classes are visible; consumers import them from this package
global_logs = LogManager()
llm_manager = LLMProcessManager()
llm_manager.log_emitted.connect(lambda msg: global_logs.append("LLM Server Log", msg.strip()))

__all__ = [
    "GLOBAL_CONFIG_DIR",
    "load_projects",
    "save_project",
    "remove_project_from_list",
    "scaffold_craftwerk",
    "LogManager",
    "ScriptProcessManager",
    "LLMProcessManager",
    "SimpleProjectContext",
    "global_logs",
    "llm_manager",
]
