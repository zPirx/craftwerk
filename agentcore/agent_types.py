from dataclasses import dataclass, field
from typing import Any, Literal, Union, List, Optional
from uuid import uuid4

@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any] = field(default_factory=dict)
    _raw_args: str = field(default="", repr=False)
    index: int = 0

@dataclass
class UserMessage:
    role: Literal["user"] = "user"
    content: str = ""
    id: str = field(default_factory=lambda: str(uuid4()))

@dataclass
class AssistantMessage:
    role: Literal["assistant"] = "assistant"
    content: str = ""
    thinking: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid4()))

@dataclass
class ToolResultMessage:
    role: Literal["tool_result"] = "tool_result"
    tool_call_id: str = ""
    content: str = ""
    is_error: bool = False
    details: str | None = None  # Shown in UI, but stripped from LLM context
    id: str = field(default_factory=lambda: str(uuid4()))

@dataclass
class CompactionMessage:
    role: Literal["compaction"] = "compaction"
    summary: str = ""
    first_kept_entry_id: str = ""
    read_files: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    covers_from_seq: Optional[int] = None
    covers_to_seq: Optional[int] = None
    level: int = 1
    id: str = field(default_factory=lambda: str(uuid4()))

# The union of all internal app-domain messages
AgentMessage = Union[UserMessage, AssistantMessage, ToolResultMessage, CompactionMessage]

@dataclass
class AgentEvent:
    type: str
    data: Any = None


