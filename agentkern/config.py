"""
craftwerk/core/config.py
=========================
M-001: Split AppConfig into GlobalConfig + ProjectConfig.

GlobalConfig  — lives in ~/.config/dev_center/
               User preferences that survive across projects:
               window geometry, fonts, model selection, LLM settings.

ProjectConfig — lives in <project_root>/.craftwerk/
               Per-project data: contexts, scripts, hooks, excludes,
               architect instructions, edit history, chat sessions.

AppConfig     — thin compatibility shim that owns both and exposes the
               same dict-style API that all existing call sites use.
               Existing code that does `app.config.settings[key]` or
               `app.config.scripts_dir` continues to work unchanged
               during the migration; call sites are updated incrementally.

Migration
---------
Settings live in ~/.config/dev_center/settings.json.

If <project>/.craftwerk/ does not exist but craftwerk/user/ exists,
ProjectConfig leaves the old paths in place and logs a warning so the
M-003 migration helper can be run explicitly.
"""

from __future__ import annotations
import json
import logging
import os
from pathlib import Path
from typing import Any


# ── Global defaults ────────────────────────────────────────────────────────────
# Keys that live in GlobalConfig (user preferences, not project-specific).
GLOBAL_KEYS = {
    "window_width", "window_height", "window_x", "window_y",
    "font_tree_dirs", "font_tree_files", "font_ui", "font_chat",
    "font_think", "font_input", "font_term", "font_titles",
    "font_dropdown", "font_tabs", "font_ed", "font_cmd", "font_out",
    "font_sys", "font_llama_log", "font_preview",
    "font_debug_trace", "debug_panel_open", "ui_options_open", "editor_minimap",
    "llm_model", "stream_timeout", "think_budget_slider",
    "enable_thinking", "copy_think", "copy_tools",
    "use_conda", "conda_env", "saved_envs", "env_type",
    "sandbox_use_docker", "sandbox_docker_image",
    "acked_warnings",
    "gpu_power_limit_w", "gpu_fix_fans", "gpu_apply_on_startup",
    "gpu_fan_speed_pct",
    "search_delay_ms",
    "tooltip_delay_ms",
    "auto_expand_presets",
    "agent_auto_open",
    "agent_auto_expand",
    "agent_tool_call_limit",
    "agent_backup",
    "auto_expand_think", "auto_expand_tools",
    "confirmation_timeout",
    "cb_open_after_export",
    "cb_gpu_limit",
    "autoscroll_backend", "autoscroll_frontend",
    "autoscroll_script", "autoscroll_llama", "autoscroll_system",
    "append_cmd",
    "browser_width", "browser_height", "browser_x", "browser_y",
    # sash positions are global (window layout preference)
    "sash_v_pane", "sash_h_pane", "sash_left_v_pane",
    "sash_term_v_pane", "sash_term_h_pane",
    "sash_work_v1", "sash_work_v2",
    "sash_settings_main", "sash_settings_main2", "sash_settings_top_h",
}

GLOBAL_DEFAULTS: dict[str, Any] = {
    "window_width": 1400, "window_height": 950,
    "font_tree_dirs": 9, "font_tree_files": 9, "font_ui": 9,
    "font_chat": 9, "font_think": 8, "font_input": 6,
    "font_term": 9, "font_titles": 8, "font_dropdown": 9,
    "font_tabs": 9, "font_ed": 9, "font_cmd": 9, "font_out": 9,
    "font_sys": 9, "font_llama_log": 9, "font_preview": 8,
    "font_debug_trace": False, "debug_panel_open": False,
    "ui_options_open": True,
    "editor_minimap": True,
    "llm_model": "",
    "stream_timeout": 300,
    "think_budget_slider": 47,
    "enable_thinking": True,
    "copy_think": False, "copy_tools": False,
    "use_conda": False, "conda_env": "",
    "saved_envs": [], "env_type": "none",
    "sandbox_use_docker": False,
    "sandbox_docker_image": "dev-center-sandbox",
    "acked_warnings": [],
    "gpu_power_limit_w": 350,
    "gpu_fix_fans": True,
    "gpu_apply_on_startup": False,
    "gpu_fan_speed_pct": 33,
    "search_delay_ms": 300,
    "auto_expand_presets": True,
    "agent_auto_open": True,
    "agent_auto_expand": False,
    "agent_tool_call_limit": 25,
    "max_read_chars": 80000,  # patch136: canonical (was architect_max_read_chars)
    "agent_backup": True,
    "auto_expand_think": False, "auto_expand_tools": False,
    "confirmation_timeout": 300,
    "cb_open_after_export": True,
    "cb_gpu_limit": False,
    "autoscroll_backend": True, "autoscroll_frontend": True,
    "autoscroll_script": True, "autoscroll_llama": True,
    "autoscroll_system": True,
    "append_cmd": True,
}

PROJECT_DEFAULTS: dict[str, Any] = {
    "tree_state": {},
    "selected_files": [],
    "selected_context": [],
    "ask_delete_script": True,
    "delete_prompt": True,
    "auto_reload_backend": True,
}


# ── RoutedDict ─────────────────────────────────────────────────────────────────

class RoutedDict(dict):
    """A dict whose __setitem__ and update() route each key to the correct
    sub-config (global vs project) via a callback. This ensures that every
    write path — config["k"]=v, config.settings["k"]=v, and
    config.settings.update({...}) — all go through the same routing logic."""

    def __init__(self, data: dict, on_set):
        super().__init__(data)
        self._on_set = on_set

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self._on_set(key, value)

    def update(self, other=(), **kwargs):  # type: ignore[override]
        items = other.items() if hasattr(other, "items") else other
        for k, v in items:
            self[k] = v
        for k, v in kwargs.items():
            self[k] = v


# ── patch142: project instructions filename + fallback resolver ───────────────
INSTRUCTIONS_FILENAME = "agent_instructions.md"


def dc_dir(project_root=".") -> "Path":
    """patch665: THE project data-dir resolver. .craftwerk if present, else
    legacy .dev_center (non-migrated projects), else .craftwerk (fresh)."""
    from pathlib import Path as _P
    r = _P(project_root)
    new = r / ".craftwerk"
    if new.exists(): return new
    old = r / ".dev_center"
    if old.exists(): return old
    return new


def resolve_instructions_path(dc_dir):
    """Return the project-instructions path (agent_instructions.md)."""
    from pathlib import Path as _P
    return _P(dc_dir) / INSTRUCTIONS_FILENAME

# ── patch156: per-project agent identity ─────────────────────────────────────
AGENT_NAME_FILENAME = "agent.json"
DEFAULT_AGENT_NAME = "Agent"

def resolve_agent_name(dc_dir):
    """Read the agent's display/persona name from .craftwerk/agent.json.
    One source of truth (cf. resolve_instructions_path). Falls back to
    DEFAULT_AGENT_NAME on any miss so prompt assembly never breaks."""
    import json
    from pathlib import Path as _P
    f = _P(dc_dir) / AGENT_NAME_FILENAME
    try:
        name = json.loads(f.read_text(encoding="utf-8")).get("agent_name", "")
        return name.strip() or DEFAULT_AGENT_NAME
    except Exception:
        return DEFAULT_AGENT_NAME


# ── GlobalConfig ───────────────────────────────────────────────────────────────

class GlobalConfig:
    """User preferences stored in ~/.config/dev_center/settings.json."""

    CONFIG_DIR = Path.home() / ".config" / "craftwerk"

    def __init__(self):
        self.config_dir = self.CONFIG_DIR
        self.config_dir.mkdir(parents=True, exist_ok=True)

        self.config_file  = self.config_dir / "settings.json"
        self.models_dir   = self.config_dir / "models"
        self.logs_dir     = self.config_dir / "logs"

        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        self.settings = self._load()

    def _load(self) -> dict:
        settings = dict(GLOBAL_DEFAULTS)

        if self.config_file.exists():
            try:
                saved = json.loads(self.config_file.read_text(encoding="utf-8"))
                settings.update(saved)
            except Exception as e:
                logging.warning("GlobalConfig: could not read %s: %s", self.config_file, e)

        return settings

    def _write(self, data: dict):
        self.config_file.write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )

    def save(self):
        self._write(self.settings)

    # dict-style access
    def get(self, key, default=None): return self.settings.get(key, default)
    def __getitem__(self, key):       return self.settings[key]
    def __setitem__(self, key, val):  self.settings[key] = val
    def __contains__(self, key):      return key in self.settings


# ── ProjectConfig ──────────────────────────────────────────────────────────────

class ProjectConfig:
    """Per-project data stored in <project_root>/.craftwerk/."""

    DC_DIR = ".craftwerk"  # folder name inside every project root

    def __init__(self, project_root: Path):
        self.project_root = project_root.resolve()
        self.dc_dir       = self.project_root / self.DC_DIR

        # If .craftwerk/ doesn't exist yet, fall back to the old layout
        # so the app keeps working before M-003 migration is run.
        # patch670: middle rung - a non-migrated project's .dev_center/ IS the
        # data dir; without this, mkdir below creates a fresh empty .craftwerk
        # and the app silently reads a shadow config (crowd-eye/rldeck bug).
        _old670 = self.project_root / ".dev_center"
        if not self.dc_dir.exists() and _old670.exists():
            self.dc_dir = _old670
        self._legacy = not self.dc_dir.exists()
        if self._legacy:
            logging.info(
                "[M-001] Project '%s' has no .craftwerk/ — using legacy "
                "craftwerk/user/ layout. Run the M-003 migration helper to upgrade.",
                self.project_root.name,
            )
            self._base = self.project_root / "craftwerk" / "user"
        else:
            self._base = self.dc_dir

        self._base.mkdir(parents=True, exist_ok=True)

        # Public paths — all code should use these, not hardcoded strings
        self.config_file              = self._base / "craftwerk_settings.json"
        # patch669b: legacy fallback - adopt the old file if the new one is absent
        _legacy669 = self._base / "dev_center_settings.json"
        if not self.config_file.exists() and _legacy669.exists():
            self.config_file = _legacy669
        self.context_dir              = self._base / "context"
        self.presets_dir              = self.context_dir   # deprecated alias
        self.scripts_dir              = self._base / "scripts"
        self.knowledge_dir            = self._base / "knowledge"
        self.hooks_dir                = self._base / "hooks"
        self.edit_history_db          = self._base / "edit_history.db"
        self.chat_sessions_dir        = self._base / "chat_sessions"
        self.excludes_file            = self._base / "excludes.txt"
        self.architect_instructions   = resolve_instructions_path(self._base)

        for d in [self.context_dir, self.scripts_dir, self.knowledge_dir]:
            d.mkdir(parents=True, exist_ok=True)

        self.settings = self._load()

        # Exporter ID lives in project root
        self._id_file  = self.project_root / ".exporter_id"
        self.export_id = self._load_id()

    def _load(self) -> dict:
        settings = dict(PROJECT_DEFAULTS)
        if self.config_file.exists():
            try:
                saved = json.loads(self.config_file.read_text(encoding="utf-8"))
                # Handle old key rename
                if "selected_presets" in saved and "selected_context" not in saved:
                    saved["selected_context"] = saved.pop("selected_presets")
                # Only load project keys — ignore any global keys that may
                # have been saved together in the old combined file
                for k, v in saved.items():
                    if k not in GLOBAL_KEYS:
                        settings[k] = v
            except Exception as e:
                logging.warning("ProjectConfig: could not read %s: %s",
                                self.config_file, e)
        return settings

    def save(self):
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        self.config_file.write_text(
            json.dumps(self.settings, indent=2), encoding="utf-8"
        )

    def _load_id(self) -> int:
        try:
            return int(self._id_file.read_text().strip())
        except Exception:
            return 1

    def increment_export_id(self):
        self.export_id += 1
        try:
            self._id_file.write_text(str(self.export_id))
        except Exception:
            pass

    # dict-style access
    def get(self, key, default=None): return self.settings.get(key, default)
    def __getitem__(self, key):       return self.settings[key]
    def __setitem__(self, key, val):  self.settings[key] = val
    def __contains__(self, key):      return key in self.settings


# ── AppConfig — compatibility shim ────────────────────────────────────────────

class AppConfig:
    """
    Owns both GlobalConfig and ProjectConfig and merges their settings
    into a single dict-style interface so all existing call sites keep
    working unchanged during the M-001 migration.

    Priority: project settings > global settings > defaults.

    As call sites are migrated to use app.config.global_cfg or
    app.config.project_cfg directly, this shim can be slimmed down.
    """

    def __init__(self, project_root: Path | None = None):
        if project_root is None:
            project_root = Path(
                os.environ.get("DEV_CENTER_PROJECT_ROOT", ".")
            ).resolve()

        self.global_cfg  = GlobalConfig()
        self.project_cfg = ProjectConfig(project_root)

        # Expose the most-used paths directly for back-compat
        self.config_file   = self.global_cfg.config_file
        self.context_dir   = self.project_cfg.context_dir
        self.presets_dir   = self.project_cfg.context_dir   # deprecated alias
        self.scripts_dir   = self.project_cfg.scripts_dir
        self.export_id     = self.project_cfg.export_id

        # Merged settings view: project values override global ones.
        # RoutedDict ensures every write (including .update()) routes the key
        # to the correct sub-config so nothing is silently lost on save().
        self.settings = RoutedDict(
            {**self.global_cfg.settings, **self.project_cfg.settings},
            on_set=self._route_key,
        )

    def _route_key(self, key: str, value):
        """Write a key to the correct sub-config immediately."""
        if key in GLOBAL_KEYS:
            self.global_cfg.settings[key] = value
        else:
            self.project_cfg.settings[key] = value

    # ── save ──────────────────────────────────────────────────────────────────

    def save(self):
        """Write each key to the correct config (global vs project).
        Reads from self.settings (the RoutedDict) as the single source of
        truth — avoids stale sub-config values overwriting live changes.
        """
        global_data = {}
        project_data = {}
        for k, v in self.settings.items():
            if k in GLOBAL_KEYS:
                global_data[k] = v
            else:
                project_data[k] = v
        self.global_cfg.settings.update(global_data)
        self.project_cfg.settings.update(project_data)
        self.global_cfg.save()
        self.project_cfg.save()
        self.export_id = self.project_cfg.export_id

    # ── export_id passthrough ─────────────────────────────────────────────────

    def _load_id(self):
        return self.project_cfg._load_id()

    def increment_export_id(self):
        self.project_cfg.increment_export_id()
        self.export_id = self.project_cfg.export_id

    # ── dict-style access (back-compat) ───────────────────────────────────────

    def get(self, key, default=None):
        return self.settings.get(key, default)

    def __getitem__(self, key):
        return self.settings[key]

    def __setitem__(self, key, value):
        self.settings[key] = value  # RoutedDict calls _route_key automatically

    def __contains__(self, key):
        return key in self.settings
