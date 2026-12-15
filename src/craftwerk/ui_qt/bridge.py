"""QWebChannel bridge object.

_CompactionBridge: a JS-callable QObject whose slots the chat page calls over the QWebChannel. Each slot delegates
to the controller passed in __init__; all logic stays in AgentSessionController. The controller owns the page and
the channel and builds this object in _register_web_channel.
"""

from PySide6.QtCore import QObject, Slot


class _CompactionBridge(QObject):
    """JS-callable bridge. Slots are invoked from the page's JS over the
    QWebChannel. Delegates straight back to the controller so all real
    logic stays in AgentSessionController (one place, testable)."""

    def __init__(self, controller):
        super().__init__()
        self._c = controller

    @Slot(int, int, str)
    def expand_folded_range(self, from_seq, to_seq, bar_id):
        try:
            self._c.expand_folded_range(from_seq, to_seq, bar_id)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] expand_folded_range bridge failed: {_e}")

    @Slot(int, int, str)
    def preview_folded_range(self, from_seq, to_seq, bar_id):
        try:
            self._c.preview_folded_range(from_seq, to_seq, bar_id)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] preview_folded_range bridge failed: {_e}")

    @Slot(str)
    def restore_evicted_tool(self, tool_call_id):
        try:
            self._c.restore_evicted_tool(tool_call_id)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] restore_evicted_tool bridge failed: {_e}")

    @Slot(int, int, str)
    def undo_compaction(self, from_seq, to_seq, bar_id):
        try:
            self._c.undo_compaction(from_seq, to_seq, bar_id)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] undo_compaction bridge failed: {_e}")

    @Slot(bool)
    def set_compaction_suspended(self, on):
        try:
            self._c.set_compaction_suspended(on)
        except Exception:
            pass

    @Slot(bool)
    def set_skip_next_compaction(self, on):
        try:
            self._c.set_skip_next_compaction(on)
        except Exception:
            pass

    @Slot()
    @Slot(int)  # QWebChannel exposes SLOTS only - bare method was invisible
    def focus_inspector_seq(self, seq):
        # chat menu seq -> raise Workshop/Inspector + select the row
        try:
            ti = getattr(self._c, "token_inspector", None)
            if ti is not None:
                ti.select_seq(int(seq))
        except Exception:
            import traceback
            import logging

            logging.warning("focus_inspector_seq failed:\n%s", traceback.format_exc())

    @Slot(str, str)  # UI prefs persist via app_config (localStorage profile is ephemeral)
    def set_ui_pref(self, key, value):
        try:
            s = self._c.window.app_config.settings
            s["ui_pref_" + str(key)] = str(value)
            self._c.window.app_config.save()
        except Exception:
            import logging
            import traceback

            logging.warning("set_ui_pref failed:\n%s", traceback.format_exc())

    @Slot(str, result=str)
    def get_ui_pref(self, key):
        try:
            return str(self._c.window.app_config.settings.get("ui_pref_" + str(key), ""))
        except Exception:
            return ""

    def compact_now(self):
        try:
            self._c.compact_now()
        except Exception:
            pass

    @Slot(str, str, int, int, str)
    def export_compaction(self, bar_id, dest, from_seq, to_seq, summary):
        try:
            self._c.export_compaction(bar_id, dest, from_seq, to_seq, summary)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] export_compaction bridge failed: {_e}")

    @Slot(str, bool)  # pin/unpin a turn
    def set_turn_pinned(self, turn_id, on):
        try:
            self._c.set_turn_pinned(turn_id, bool(on))
        except Exception:
            import traceback

            traceback.print_exc()

    @Slot(str)  # per-block thinking drop
    def set_thinking_dropped(self, ids_json):
        try:
            self._c.set_thinking_dropped(ids_json)
        except Exception:
            import traceback

            traceback.print_exc()

    @Slot(str)  # per-block keep (overrides global strip)
    def set_thinking_kept(self, ids_json):
        try:
            self._c.set_thinking_kept(ids_json)
        except Exception:
            import traceback

            traceback.print_exc()

    @Slot(str)
    def distill_selected(self, ranges_json):
        try:
            self._c.distill_selected(ranges_json)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] distill_selected bridge failed: {_e}")

    @Slot(str)
    def rollup_selected(self, ranges_json):
        try:
            self._c.rollup_selected(ranges_json)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs

            global_logs.append("System Log", f"[CHAT] rollup_selected bridge failed: {_e}")
