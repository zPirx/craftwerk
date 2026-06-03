# === Re-exports from foundation submodules (patch 09) =================
# These names used to be defined here. After patch 09 they live in
# dedicated submodules but remain importable from this package so
# external consumers (main_window.py, shared.py) need no change.

from .monaco import (
    WheelDelayFilter,
    MonacoPage,
    MonacoWebView,
    _load_template_p03,
    _TemplateString,
    MONACO_EDITOR_TEMPLATE,
    DIFF_EDITOR_TEMPLATE,
)
from .file_tree import (
    ShiftClickTreeView,
    ShiftClickTreeWidget,
    FileTreeProxyModel,
    FileTreeModel,
    _ICON_PROVIDER,
    _icon_for_path,
    _icon_for_kind,
)
from .panel_base import (
    BaseTreePanel,
    FileTreePanelBase,
)

# === End re-exports ===================================================

# === Re-exports from tree-panel submodules (patch 10) =================
from .favorites import FavoritesPanel
from .explorer import ExplorerPanel
from .scripts import ScriptsPanel
from .context import ContextPanel, ContextTreeItem
# === End re-exports (patch 10) ========================================

# === Re-exports from remaining panel submodules (patch 11) ===========
from .chat import ChatPanel, ChatPage
from .settings import SettingsPanel
from .export import ExportPanel
from .diff import DiffPanel
from .workspace import WorkspaceEditor
from .activity import ActivityPanel
from .approval import ApprovalQueuePanel
from .status import StatusLedRow, ServicesButton
from .logs import LogsPanel, DynamicLogPane, LOG_BUCKETS
from .terminal import TerminalPanel
# === End re-exports (patch 11) ========================================

# === Public API ========================================================
# Explicit __all__ so re-exports above are recognized as public by ruff
# (silences F401) and by `from components import *` if anyone uses it.
__all__ = [
    # Foundation
    "WheelDelayFilter", "MonacoPage", "MonacoWebView",
    "MONACO_EDITOR_TEMPLATE", "DIFF_EDITOR_TEMPLATE",
    "ShiftClickTreeView", "ShiftClickTreeWidget",
    "FileTreeProxyModel", "FileTreeModel",
    "BaseTreePanel", "FileTreePanelBase",
    # Tree panels
    "FavoritesPanel", "ExplorerPanel", "ScriptsPanel",
    "ContextPanel", "ContextTreeItem",
    # Remaining panels
    "ChatPanel", "ChatPage", "SettingsPanel", "ExportPanel",
    "DiffPanel", "WorkspaceEditor", "ActivityPanel",
    "ApprovalQueuePanel", "StatusLedRow", "ServicesButton",
    "LogsPanel", "DynamicLogPane", "LOG_BUCKETS",
    "TerminalPanel",
]



# =====================================================================
# FILE EXPLORER MODELS
# =====================================================================


# _match_glob_or_regex was removed (patch 02). It was never called from this
# module. The canonical implementation lives in shared.py with an LRU-cached
# compiler. Import from there if a future call site needs it.


# ── Native file/folder icon helpers ──────────────────────────────────


# =====================================================================
# PANELS & COMPONENTS
# =====================================================================


# ── Log line buckets — mutually exclusive, evaluated in order ────────

