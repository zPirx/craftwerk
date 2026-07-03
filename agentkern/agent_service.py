from typing import Optional
from collections.abc import Callable
from pathlib import Path
from agentkern.ai_client import AgentLoop
from agentkern.hooks import HookRegistry
from agentkern.hook_loader import load_project_hooks

class AgentService:
    def __init__(self, project, model_config: dict, options: dict,
                 hook_registry: HookRegistry | None = None,
                 confirm_ui_callback: Callable[[str], bool] | None = None,
                 review_ui_callback: Callable | None = None):
        self.project = project
        self.model_config = model_config
        self.options = options
        # patch412/413: G1 jail ON by default; jail_roots from project config.
        self.options.setdefault("sandbox_jail", True)
        _proot = getattr(project, "project_root", project)
        self.options.setdefault("project_root", str(_proot))
        if "jail_roots" not in self.options:
            try:
                import json as _j
                from agentkern.config import dc_dir as _dc665
                _cfg = _dc665(str(_proot)) / "agent.json"
                _jr = _j.loads(_cfg.read_text()).get("jail_roots") if _cfg.exists() else None
            except Exception:
                import logging as _lg
                _lg.exception("agent.json jail_roots read failed")
                _jr = None
            self.options["jail_roots"] = _jr   # None = whole project writable
        self.hooks = hook_registry or HookRegistry()
        self.confirm_ui_callback = confirm_ui_callback
        self.review_ui_callback = review_ui_callback

        # Install built-in hooks first (bash screener + confirmation gate).
        # User hooks loaded next can override priorities if they want.
        if confirm_ui_callback is not None or review_ui_callback is not None:
            try:
                from agentkern.builtin_hooks import install_builtin_hooks
                install_builtin_hooks(self.hooks, confirm_ui_callback, review_ui_callback)
            except Exception as e:
                import logging
                logging.warning("Could not install built-in hooks: %s", e)

        # Load custom user hooks dynamically from the project's own root.
        root = getattr(self.project, "project_root", None) or Path(".").resolve()
        load_project_hooks(root, self.hooks)

        self.loop: AgentLoop | None = None
        self.subscribers: list[Callable] = []

    def subscribe(self, callback: Callable):
        self.subscribers.append(callback)
        if self.loop:
            self.loop.subscribe(callback)

    def run(self, prompt: str, session_id: str, messages: list, on_messages_replaced: Callable) -> None:
        ctx = {
            "project": self.project,
            "tree_view": self.project,  # backwards compatibility
            "config": getattr(self.project, "config", {}),
            "session_id": session_id,
            "model_config": self.model_config,
            "options": self.options,
            "hooks": self.hooks,
        }
        # patch194c: re-arm an open skill span into the fresh per-turn context.
        # The marker is per-turn (rebuilt every run); the OPEN-ness is durable on
        # the spine. Re-seat it so the write_authority lock survives turn-rebuild
        # AND restart, matching what the Workshop panel reports as active.
        try:
            from agentkern import session_store as _ss194
            from agentkern.skills import discover_skills as _disc194
            _open = [s for s in _ss194.skill_spans(session_id) if s.get("active")]
            if _open:
                _proot = getattr(self.project, "project_root", None)
                _cat = _disc194(Path(_proot) if _proot else None)
                _want = _open[-1].get("name")
                _sk = next((s for s in _cat if s.name == _want), None)
                if _sk is not None:
                    ctx["active_skill"] = _sk
        except Exception:
            pass
        self.loop = AgentLoop(self.model_config, self.options, ctx)
        self.loop.messages = list(messages)
        self.loop.on_messages_replaced = on_messages_replaced

        for sub in self.subscribers:
            self.loop.subscribe(sub)

        self.loop.run(prompt)

    def request_stop(self):
        if self.loop:
            self.loop.request_stop()

    def steer(self, text: str):
        if self.loop and getattr(self.loop, "is_running", False):
            self.loop.steer(text)

    @property
    def is_running(self):
        return self.loop.is_running if self.loop else False

    @property
    def messages(self):
        return self.loop.messages if self.loop else []
