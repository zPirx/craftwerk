"""The settings keys craftwerk's UI owns, declared to agentkern so a global one lives in the user's global settings.

Registered on import (theme imports this) and again by engine_host.wire_agentkern, before any AppConfig is built;
agentkern.config.register_host_keys makes a repeat a no-op.
"""
from agentkern.config import Key, register_host_keys

HOST_KEYS = {
    # element size floors in px; 0 = no floor, the font decides; the scrollbar width is absolute
    "button_size": Key(0, group="element"),
    "tab_size": Key(0, group="element"),
    "header_size": Key(0, group="element"),
    "tree_row_size": Key(0, group="element"),
    "scrollbar_size": Key(9, group="element"),
    # the selection colour as #rrggbb; empty = theme.SELECT_BG_DEFAULT
    "highlight_color": Key("", group="theme"),
    # per-panel column layout, {panel_id: "auto" | "manual"} (shared/column_mode.py)
    "column_mode": Key({}, group="layout"),
    "auto_jump_compaction": Key(False, group="chat"),
    "chat_session_id": Key("qt_session", scope="project", group="chat"),  # r-052: the chat last used
}


def register():
    register_host_keys(HOST_KEYS)


register()
