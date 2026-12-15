# each panel lives in its own module and stays importable from this package

from .monaco import (
    WheelDelayFilter,
    MonacoPage,
    MonacoWebView,
    MONACO_EDITOR_TEMPLATE,
    DIFF_EDITOR_TEMPLATE,
)
from .file_tree import (
    ShiftClickTreeView,
    ShiftClickTreeWidget,
    FileTreeProxyModel,
    FileTreeModel,
)
from .panel_base import (
    BaseTreePanel,
    FileTreePanelBase,
)

from .favorites import FavoritesPanel
from .explorer import ExplorerPanel
from .scripts import ScriptsPanel
from .context import ContextPanel, ContextTreeItem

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

# the names this package offers
__all__ = [
    # Foundation
    "WheelDelayFilter",
    "MonacoPage",
    "MonacoWebView",
    "MONACO_EDITOR_TEMPLATE",
    "DIFF_EDITOR_TEMPLATE",
    "ShiftClickTreeView",
    "ShiftClickTreeWidget",
    "FileTreeProxyModel",
    "FileTreeModel",
    "BaseTreePanel",
    "FileTreePanelBase",
    # Tree panels
    "FavoritesPanel",
    "ExplorerPanel",
    "ScriptsPanel",
    "ContextPanel",
    "ContextTreeItem",
    # Remaining panels
    "ChatPanel",
    "ChatPage",
    "SettingsPanel",
    "ExportPanel",
    "DiffPanel",
    "WorkspaceEditor",
    "ActivityPanel",
    "ApprovalQueuePanel",
    "StatusLedRow",
    "ServicesButton",
    "LogsPanel",
    "DynamicLogPane",
    "LOG_BUCKETS",
    "TerminalPanel",
]
