"""The agent session controller: how a user message becomes an agent run, how the agent asks for confirmation, and
how a proposed edit reaches the diff viewer.

AgentSessionController owns chat_history, the live run (service, agent_thread) and review_bridge, and reaches the
panels through self.window. Its other concerns live in the mixins of craftwerk.ui_qt.agent; this module keeps the
constructor, the send path and the review path. tests/test_agent_review.py guards the cross-thread review flow.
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
        # a chat is a session; the project remembers the last one used
        try:
            self.chat_session_id = window.app_config.settings.get("chat_session_id") or "qt_session"
        except Exception:
            self.chat_session_id = "qt_session"
        # the persona name last seen, so a rename mid-session is noticed
        self._last_agent_name = None
        # the session row and its git shadow branch exist before the first edit commits onto them
        try:
            from agentkern import session_store
            session_store.ensure_session(self.chat_session_id)
            try:
                from agentkern import debug
                debug.set_project_root(self._project_root())
                debug.set_all_enabled(
                    self.window.app_config.settings.get("debug_channels", {}) or {})
            except Exception:
                import logging
                logging.exception("debug seed failed")
        except Exception:
            import logging
            logging.exception("ensure_session failed")
        self._compaction_suspended = False
        self._skip_next_compaction = False
        self._server_exact_tokens = None
        self.chat_history = self._load_persisted_chat()
        self.service = None
        self.agent_thread = None
        # made on the main thread, so the worker's review emit is queued there (tests/test_agent_review.py)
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
        # the turns loaded from the store are painted once the chat view is ready
        self._replay_done = False
        try:
            from PySide6.QtCore import QTimer as _QTimer
            _QTimer.singleShot(0, self._arm_chat_replay)
            # the channel arms apart from the replay, so the compaction bridge attaches on every load, empty too
            _QTimer.singleShot(0, self._arm_channel)
            _QTimer.singleShot(0, self._install_ui_watchdog)
            _QTimer.singleShot(0, self._warm_tokenizer)
            _QTimer.singleShot(0, self._ensure_ctx_watcher)
            _QTimer.singleShot(0, self._ensure_skill_watcher)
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
        self._maybe_emit_rename_notice()
        pending = list(getattr(self.window.chat_panel, "pending_images", None) or [])
        if not text and not pending: return
        images = []
        if pending:  # a server reporting no vision refuses; one that cannot be asked gets the turn
            if _att.server_has_vision(self._resolve_model_config()) is False:
                _name = self.window.app_config.settings.get("llm_model") or "the running model"
                self.window.chat_panel.web_view.page().runJavaScript(
                    f"appendSystem({json.dumps(_att.no_vision_line(_name))});")
                return
            images = [_att.store(self._project_root(), self.chat_session_id, p) for p in pending]
            self.window.chat_panel.take_pending_images()
        self.window.chat_panel.input_box.clear()
        self.window.chat_panel.set_running(True)

        # the user turn id lets the hover menu target the turn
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

        # every agent limit comes from Settings
        s = self.window.app_config.settings
        opts = {
            "agent_mode":              s.get("agent_mode", "agent"),
            "curation_eagerness":      s.get("curation_eagerness", "balanced"),
            "allow_agent_delete":      s.get("allow_agent_delete", False),
            "curation_matrix":         s.get("curation_matrix", {}) or {},
            "autonomy_grant":          bool(s.get("autonomy_grant", False)),        # for this session only
            "enable_thinking":         s.get("enable_thinking", True),
            "strip_thinking_from_history": s.get("strip_thinking_from_history", STRIP_THINKING_DEFAULT),
            "thinking_budget_tokens":  s.get("thinking_budget_tokens"),  # unset: unlimited thinking
            "keep_recent_tokens":      s.get("keep_recent_tokens"),  # None: the engine keeps a quarter of the window
            "tool_call_limit":         s.get("agent_tool_call_limit", 25),
            "max_read_tokens":          s.get("max_read_tokens"),  # unset reads half the window
            "confirmation_timeout":    s.get("confirmation_timeout", 300),
            "sandbox_use_docker":      s.get("sandbox_use_docker", False),
            "sandbox_docker_image":    s.get("sandbox_docker_image", "craftwerk-sandbox"),
            "stream_timeout":          s.get("stream_timeout", 300),
            "context_window":          s.get("context_window", 80000),
            # the active model's n_ctx from _resolve_model_config; None lets AgentLoop choose
            "context_hard_limit":      model_config.get("context_hard_limit"),
            # a compaction trigger in tokens; 0 or unset falls back to context_window minus the reserve
            "compaction_trigger_tokens": s.get("compaction_trigger_tokens", 0),
            "compaction_trigger_pct": int(s.get("compaction_limit_pct") or 0),  # 0: the engine's default point
            "compaction_suspended": bool(getattr(self, "_compaction_suspended", False)),
            "skip_next_compaction": bool(getattr(self, "_skip_next_compaction", False)),
            "dropped_thinking_ids": set(getattr(self, "_dropped_thinking_ids", ()) or ()),
            "kept_thinking_ids": set(getattr(self, "_kept_thinking_ids", ()) or ()),
        }
        # server_params: the merged launch view get_context_status reads; the engine never imports the host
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
        _turn_sid = self.chat_session_id  # the chat this turn belongs to
        def _on_finish():
            self.window.chat_panel.set_running(False)
            if self.agent_thread and self.agent_thread.service and self.chat_session_id != _turn_sid:
                # the chat was switched before this queued finish ran: its turns stay with their chat
                self._persist_chat(self.agent_thread.service.messages, _turn_sid)
            elif self.agent_thread and self.agent_thread.service:
                self.chat_history = self.agent_thread.service.messages
                self._persist_chat()  # appends the new turns to the spine
                # the run's transient CAR ratings: a dict update, cheap on the GUI thread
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
                # the two store scans run off the GUI thread: run in line they froze every turn that ran a tool
                self._run_finish_tail()
            self.spine_changed.emit(self.chat_session_id)
            self._start_queued_bench()
        self.agent_thread.finished_stream.connect(_on_finish)
        self.agent_thread.start()

    # the path being read now, or None: in memory only, since a read is in flight in this process alone
    _reading_path = None

    def reading_path(self):
        return self._reading_path

    def _install_ui_watchdog(self):
        # a background sampler reports a blocked GUI thread while the watchdog debug channel is on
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
