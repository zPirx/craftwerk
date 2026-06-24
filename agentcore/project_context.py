from typing import Protocol, runtime_checkable, Set, List
from pathlib import Path

@runtime_checkable
class ProjectContext(Protocol):
    file_cache: list[Path]
    config: dict

    def get_selected_files(self) -> set[Path]: ...
    def select_files_by_pattern(self, pattern: str, action: str) -> list[str]: ...
    def clear_selection(self) -> None: ...
