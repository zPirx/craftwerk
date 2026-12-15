"""Agent session controller — owns the agent runtime.

Extracted from main_window.py in patch 18. This is the single object
that knows how a user message becomes an agent run, how the agent asks
for confirmation, and how a proposed edit reaches the diff viewer.

It owns:
  - chat_history          (the conversation state)
  - service / agent_thread (the live agent run)
  - review_bridge          (cross-thread marshalling for diff review)

It reaches the UI panels through `self.window` (chat_panel, diff_panel,
approval_panel, central_tabs) and shared config/context via the window.
CraftwerkWindow keeps thin delegate methods so existing call sites and
signal connections are unchanged.

The cross-thread review flow (worker thread emits review_bridge signal →
main thread slot populates diff panel) is guarded by
tests/test_agent_review.py.
"""

import json
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWidgets import QMessageBox
from agentkern.agent_service import AgentService

from craftwerk.ui_qt.agent_thread import AgentWorkerThread
from craftwerk.ui_qt.shared import attachments as _att, global_logs, read_cap as _read_cap
from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT
from craftwerk.ui_qt.agent.skills import SkillsMixin
from craftwerk.ui_qt.agent.files import FileContextMixin
from craftwerk.ui_qt.agent.chats import ChatsMixin
from craftwerk.ui_qt.agent.bench import BenchMixin
from craftwerk.ui_qt.agent.compaction import CompactionMixin
from craftwerk.ui_qt.agent.tokens import TokensMixin
from craftwerk.ui_qt.agent.events import EventsMixin
from craftwerk.ui_qt.agent.common import _hygiene_chat_line  # noqa: F401 - tests import it from here


class ReviewBridge(QObject):
    """Thread-safe bridge: the agent worker emits review_requested from
    its thread; Qt marshals it to the main-thread slot."""
    review_requested = Signal(str, str, str, str, object)
    run_on_main = Signal(object)  # a callable the worker needs run on the main thread


class AgentSessionController(SkillsMixin, FileContextMixin, ChatsMixin, BenchMixin,
                             CompactionMixin, TokensMixin, EventsMixin, QObject):
    spine_changed = Signal(str)  # the chat's store rows changed: a turn landed, a switch, a snapshot, a restore

    def __init__(self, window):
        super().__init__()
        self.window = window
        # patch29 / r-052: the chat session id - a chat is a session; the project remembers the last one used
        try:
            self.chat_session_id = window.app_config.settings.get("chat_session_id") or "qt_session"
        except Exception:
            self.chat_session_id = "qt_session"
        # patch157: last persona name seen, to detect mid-session rename.
        self._last_agent_name = None
        # patch134: bootstrap the session row + git shadow branch so
        # commit-on-edit has a parent + branch to commit onto. Idempotent.
        try:
            from agentkern import session_store as _store134
            _store134.ensure_session(self.chat_session_id)
            try:
                from agentkern import debug as _dbg207
                _dbg207.set_project_root(self._project_root())
                _dbg207.set_all_enabled(
                    self.window.app_config.settings.get("debug_channels", {}) or {})
            except Exception:
                import logging as _lg207
                _lg207.exception("[patch207] debug seed failed")
        except Exception:
            import logging
            logging.exception("[patch134] ensure_session failed")
        self._compaction_suspended = False
        self._skip_next_compaction = False
        self._server_exact_tokens = None
        self.chat_history = self._load_persisted_chat()
        self.service = None
        self.agent_thread = None
        # The bridge lives here now (was on the window). Created on the
        # main thread (controller is built during window __init__), so its
        # slot has main-thread affinity — the queued cross-thread delivery
        # that test_agent_review.py verifies.
        self.review_bridge = ReviewBridge()
        self.review_bridge.review_requested.connect(self._handle_review_main_thread)
        self.review_bridge.run_on_main.connect(lambda fn: fn())
        # the benchmark runner: an agent-queued run starts after its turn, and its result continues the chat
        from craftwerk.ui_qt.shared.bench_runner import runner as _bench_runner
        _br = _bench_runner()
        _br.context_provider = self._bench_context
        _br.started.connect(self._on_bench_started)
        _br.finished.connect(self._on_bench_finished)
        _br.line.connect(self._on_bench_line)
        # patch29b: once the chat panel's web view is ready, paint the
        # turns we loaded from the store so a restored chat is VISIBLE
        # (patch 29 restored the data; this restores the view).
        self._replay_done = False
        try:
            from PySide6.QtCore import QTimer as _QTimer
            _QTimer.singleShot(0, self._arm_chat_replay)
            # patch49: arm channel registration independently of replay so
            # the compaction-bar bridge attaches on EVERY load (incl. reload
            # and empty-history pages), not just when there are turns.
            _QTimer.singleShot(0, self._arm_channel)
            _QTimer.singleShot(0, self._install_ui_watchdog)
            _QTimer.singleShot(0, self._warm_tokenizer)  # patch301
            _QTimer.singleShot(0, self._ensure_ctx_watcher)  # patch491
            _QTimer.singleShot(0, self._ensure_skill_watcher)  # patch493
        except Exception:
            pass

    @Slot()
    def _on_stop_clicked(self):
        """User clicked the orange Stop button in the chat panel."""
        try:
            if getattr(self, "agent_thread", None) is not None:
                self.agent_thread.request_stop()
                global_logs.append("System Log", "[AGENT] Stop requested by user.")
        except Exception as e:
            global_logs.append("System Log", f"[AGENT] Stop failed: {e}")

    def _resolve_model_config(self):
        """The active model's host, port and n_ctx, read from its YAML (shared.read_cap.active_model_server)."""
        return _read_cap.active_model_server(self.window.app_config.settings)

    def _on_agent_confirm(self, message: str) -> bool:
        """Called from the agent worker thread when a tool requires user
        confirmation. Must be marshalled to the Qt main thread and must
        block the worker until the user decides (or until the timeout)."""

        result = {"value": False, "done": False}

        def _ask_on_main():
            # the queue lives on the window, never on this controller; a failure denies at once, never at timeout
            try:
                panel = getattr(self.window, "approval_panel", None)
                if panel is not None and hasattr(panel, "enqueue_confirmation"):
                    def _resolve(v):
                        result["value"] = bool(v)
                        result["done"] = True
                    panel.enqueue_confirmation(message, _resolve)
                else:
                    ans = QMessageBox.question(
                        self.window, "Agent confirmation", message,
                        QMessageBox.Yes | QMessageBox.No
                    )
                    result["value"] = (ans == QMessageBox.Yes)
                    result["done"] = True
            except Exception as e:
                global_logs.append("System Log", f"[AGENT] Confirmation could not be shown ({e}) - denying.")
                result["done"] = True

        # a QTimer made on the worker thread never fires (it has no event loop), which left every confirmation
        # unasked until the timeout denied it; the bridge lives on the main thread, so the emit is queued there
        self.review_bridge.run_on_main.emit(_ask_on_main)

        timeout = float(self.window.app_config.settings.get("confirmation_timeout", 300))
        deadline = time.monotonic() + timeout
        while not result["done"]:
            if time.monotonic() > deadline:
                global_logs.append("System Log",
                    "[AGENT] Confirmation timed out — denying.")
                return False
            time.sleep(0.05)
        return result["value"]

    def _on_agent_review(self, path, orig, prop, tool_name, resolve_cb):
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log", f"[DEBUG] Agent requested review for {path}. Emitting signal to main thread...")
        # Emit from the background thread
        self.review_bridge.review_requested.emit(str(path), str(orig), str(prop), str(tool_name), resolve_cb)

    @Slot(str, str, str, str, object)
    def _handle_review_main_thread(self, path, orig, prop, tool_name, resolve_cb):
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log", f"[DEBUG] Main thread received review request for {path}. Popping UI.")
        self.window.diff_panel.enqueue_diff(path, orig, prop, tool_name, resolve_cb)
        self.window.central_tabs.setCurrentWidget(self.window.diff_panel)

    def _hold_thread(self, name, th):
        """Keep th in the list self.<name> so it is not collected mid-run, dropping the threads that finished."""
        held = [t for t in (getattr(self, name, None) or []) if not t.isFinished()]
        held.append(th)
        setattr(self, name, held)

    @Slot()
    def send_message(self):
        text = self.window.chat_panel.input_box.toPlainText().strip()
        self._maybe_emit_rename_notice()  # patch157: surface rename pre-turn
        pending = list(getattr(self.window.chat_panel, "pending_images", None) or [])
        if not text and not pending: return
        images = []
        if pending:  # r-131: a server reporting no vision refuses; one that cannot be asked gets the turn
            if _att.server_has_vision(self._resolve_model_config()) is False:
                _name = self.window.app_config.settings.get("llm_model") or "the running model"
                self.window.chat_panel.web_view.page().runJavaScript(
                    f"appendSystem({json.dumps(_att.no_vision_line(_name))});")
                return
            images = [_att.store(self._project_root(), self.chat_session_id, p) for p in pending]
            self.window.chat_panel.take_pending_images()
        self.window.chat_panel.input_box.clear()
        self.window.chat_panel.set_running(True)

        # patch30a: stamp the user turn id so the hover menu can target it.
        _uid = None
        try:
            for _m in reversed(getattr(self, "chat_history", []) or []):
                if getattr(_m, "role", "") == "user":
                    _uid = getattr(_m, "id", None); break
        except Exception:
            _uid = None
        self.window.chat_panel.web_view.page().runJavaScript(
            f"appendUser({json.dumps(text)}, {json.dumps(_uid)}, "
            f"{json.dumps([_att.thumbnail_data_uri(r['path']) for r in images])});")

        # Resolve the active model from Settings (host/port live in the YAML)
        model_config = self._resolve_model_config()

        # Pull all agent limits from settings — no more hardcoded values.
        s = self.window.app_config.settings
        opts = {
            "agent_mode":              s.get("agent_mode", "agent"),
            "curation_eagerness":      s.get("curation_eagerness", "balanced"),
            "allow_agent_delete":      s.get("allow_agent_delete", False),
            "curation_matrix":         s.get("curation_matrix", {}) or {},          # K6(1001)
            "autonomy_grant":          bool(s.get("autonomy_grant", False)),        # K6(1001) session grant
            "enable_thinking":         s.get("enable_thinking", True),
            "strip_thinking_from_history": s.get("strip_thinking_from_history", STRIP_THINKING_DEFAULT),
            "thinking_budget_tokens":  s.get("thinking_budget_tokens"),  # unset: unlimited thinking
            "keep_recent_tokens":      s.get("keep_recent_tokens"),  # None: the engine keeps a quarter of the window
            "tool_call_limit":         s.get("agent_tool_call_limit", 25),
            "max_read_tokens":          s.get("max_read_tokens"),  # r-084: unset reads half the window
            "confirmation_timeout":    s.get("confirmation_timeout", 300),
            "sandbox_use_docker":      s.get("sandbox_use_docker", False),
            "sandbox_docker_image":    s.get("sandbox_docker_image", "craftwerk-sandbox"),
            "stream_timeout":          s.get("stream_timeout", 300),
            "context_window":          s.get("context_window", 80000),
            # patch58: hard limit read from the active model's n_ctx by
            # _resolve_model_config; None falls back in AgentLoop.
            "context_hard_limit":      model_config.get("context_hard_limit"),
            # patch56: explicit compaction trigger (tokens). 0/unset =
            # fall back to context_window-reserve. Set low to test.
            "compaction_trigger_tokens": s.get("compaction_trigger_tokens", 0),
            "compaction_trigger_pct": int(s.get("compaction_limit_pct") or 0),  # 0: the engine's default point
            "compaction_suspended": bool(getattr(self, "_compaction_suspended", False)),
            "skip_next_compaction": bool(getattr(self, "_skip_next_compaction", False)),
            "dropped_thinking_ids": set(getattr(self, "_dropped_thinking_ids", ()) or ()),  # 1059
            "kept_thinking_ids": set(getattr(self, "_kept_thinking_ids", ()) or ()),  # 1065
        }
        # 1049b server_params: merged launch view for get_context_status (options seam, core never imports host)
        try:
            from craftwerk.ui_qt.shared import model_overrides as _mo
            _mn = model_config.get("name") or model_config.get("model_name")
            if _mn:
                opts["server_params"] = dict(_mo.merged_params(_mn))
        except Exception as _e:
            from agentkern.debug import log as _dbg
            _dbg("controller", f"server_params freeze failed: {_e}")

        self.service = AgentService(
            self.window.project_context, model_config, opts,
            confirm_ui_callback=self._on_agent_confirm,
            review_ui_callback=self._on_agent_review,
        )
        self.agent_thread = AgentWorkerThread(self.service, text, getattr(self, 'chat_history', []),
                                              session_id=self.chat_session_id, images=images)
        self.agent_thread.event_emitted.connect(self.handle_agent_event)
        _turn_sid = self.chat_session_id  # r-052: the chat this turn belongs to
        def _on_finish():
            self.window.chat_panel.set_running(False)
            if self.agent_thread and self.agent_thread.service and self.chat_session_id != _turn_sid:
                # r-052: the chat was switched before this queued finish ran - its turns stay with their chat
                self._persist_chat(self.agent_thread.service.messages, _turn_sid)
            elif self.agent_thread and self.agent_thread.service:
                self.chat_history = self.agent_thread.service.messages
                self._persist_chat()  # patch29: append new turns to spine
                # patch106: stash the run's transient CAR ratings (cheap; on the
                # GUI thread is fine — it's a dict update, not a store scan).
                try:
                    _ctx = getattr(self.agent_thread.service, "context", None)
                    if isinstance(_ctx, dict):
                        _car = _ctx.get("car_ratings")
                        if isinstance(_car, dict):
                            if not hasattr(self, "_car_ratings"):
                                self._car_ratings = {}
                            self._car_ratings.update(_car)
                except Exception:
                    pass
                # patch300: the two store SCANS (192ms+270ms) move off the GUI
                # thread via _run_finish_tail; GUI mutation runs once on the
                # queued callback. The synchronous tail froze every tool-running
                # turn (§9 watchdog: skill_spans <- stale_skill_body_spans).
                self._run_finish_tail()
            self.spine_changed.emit(self.chat_session_id)
            self._start_queued_bench()
        self.agent_thread.finished_stream.connect(_on_finish)
        self.agent_thread.start()

    # patch194c: memory-only live-read overlay. transient (a read is only "in
    # flight" in THIS process); never persisted. path currently being read, or
    # None. The active_files panel renders a synthetic 'reading' row from it.
    _reading_path = None

    def reading_path(self):
        return self._reading_path

    def _install_ui_watchdog(self):
        # patch297: bg-sampler stall detector, gated on the 'watchdog' channel.
        import threading as _th
        import time as _t
        import traceback as _tb
        from PySide6.QtCore import QTimer as _QTw
        if getattr(self, "_wd_on", False):
            return
        self._wd_on = True
        self._wd_beat = _t.monotonic()
        self._wd_main = _th.main_thread().ident
        hb = _QTw(self); hb.setInterval(20)
        hb.timeout.connect(lambda: setattr(self, "_wd_beat", _t.monotonic()))
        hb.start(); self._wd_hb = hb
        def _trim(fr):
            # keep only craftwerk frames, last 3, as "file:line func"
            out = []
            for f in _tb.extract_stack(fr):
                if "craftwerk" in f.filename:
                    out.append("%s:%d %s" % (Path(f.filename).name, f.lineno, f.name))
            return " <- ".join(reversed(out[-3:])) or "(no app frame)"
        def _sampler():
            from agentkern import debug as _dbg
            while True:
                _t.sleep(0.05)
                _en = _dbg.is_enabled("watchdog")
                if not getattr(self, "_wd_dbg_once", False):
                    self._wd_dbg_once = True
                    import sys as _s2
                    _s2.stderr.write("[WD-GATE] is_enabled=%s\n" % _en); _s2.stderr.flush()
                if not _en:
                    continue
                gap = (_t.monotonic() - self._wd_beat) * 1000.0
                if gap > 150.0:
                    import sys as _s
                    fr = _s._current_frames().get(self._wd_main)
                    _msg = "BLOCKED %.0fms @ %s" % (gap, _trim(fr) if fr else "?")
                    _dbg.log("watchdog", _msg)
                    import sys as _s3
                    _s3.stderr.write("[watchdog] " + _msg + "\n"); _s3.stderr.flush()
                    while (_t.monotonic() - self._wd_beat) * 1000.0 > 150.0:
                        _t.sleep(0.05)
        _th.Thread(target=_sampler, daemon=True).start()

    def _set_reading(self, path):
        self._reading_path = path or None
        panel = getattr(self, "active_files_panel", None)
        if panel is not None:
            try:
                panel.refresh()
            except Exception:
                pass
