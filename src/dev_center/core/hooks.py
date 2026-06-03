from enum import Enum
from dataclasses import dataclass, field
from typing import Optional
from collections.abc import Callable
from threading import Lock
import logging

class HookEvent(str, Enum):
    SESSION_START      = "session_start"
    SESSION_END        = "session_end"
    USER_PROMPT_SUBMIT = "user_prompt_submit"
    PRE_MODEL_CALL     = "pre_model_call"
    POST_MODEL_CALL    = "post_model_call"
    PRE_TOOL_USE       = "pre_tool_use"
    POST_TOOL_USE      = "post_tool_use"
    PRE_COMPACTIFY     = "pre_compactify"
    POST_COMPACTIFY    = "post_compactify"
    STOP               = "stop"
    SUBAGENT_SPAWN     = "subagent_spawn"
    SUBAGENT_RETURN    = "subagent_return"
    FILE_EDIT          = "file_edit"
    FILE_READ          = "file_read"
    BASH_COMMAND       = "bash_command"
    ERROR_OCCURRED     = "error_occurred"
    MESSAGE_SENT       = "message_sent"
    CONTEXT_WARNING    = "context_warning"

@dataclass
class HookResult:
    cancel: bool = False
    modify: dict | None = None    # for PRE_* hooks: override args
    message: str | None = None    # explanation shown to user/agent
    metadata: dict = field(default_factory=dict)

    @classmethod
    def passthrough(cls) -> "HookResult":
        return cls()

    @classmethod
    def deny(cls, message: str) -> "HookResult":
        return cls(cancel=True, message=message)

class HookRegistry:
    def __init__(self):
        self._lock = Lock()
        self._hooks: dict[HookEvent, list[tuple[int, Callable]]] = {e: [] for e in HookEvent}

    def register(self, event: HookEvent, callback: Callable, priority: int = 50):
        """Lower priority runs first. 0–100 range conventional."""
        with self._lock:
            self._hooks[event].append((priority, callback))
            self._hooks[event].sort(key=lambda x: x[0])

    def fire(self, event: HookEvent, **payload) -> list[HookResult]:
        """Fire all hooks for an event. Returns all results."""
        results = []
        for _priority, cb in self._hooks[event]:
            try:
                r = cb(**payload)
                if not isinstance(r, HookResult):
                    r = HookResult.passthrough()
                results.append(r)
                if r.cancel:
                    break  # short-circuit on first deny
            except Exception as e:
                self._log_hook_error(event, cb, e)
                results.append(HookResult.passthrough())
        return results

    def _log_hook_error(self, event, cb, e):
        logging.warning(f"Hook error in {event} ({cb.__name__}): {e}")
