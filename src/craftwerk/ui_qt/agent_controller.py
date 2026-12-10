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

from PySide6.QtCore import QObject, Signal, Slot, QTimer
from PySide6.QtWidgets import QMessageBox

from pathlib import Path

import time

from craftwerk.ui_qt.shared import read_cap as _read_cap
from craftwerk.ui_qt.shared import attachments as _att

from agentkern.agent_service import AgentService
from craftwerk.ui_qt.agent_thread import AgentWorkerThread
from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared import global_logs


class ReviewBridge(QObject):
    """Thread-safe bridge: the agent worker emits review_requested from
    its thread; Qt marshals it to the main-thread slot."""
    review_requested = Signal(str, str, str, str, object)
    run_on_main = Signal(object)  # a callable the worker needs run on the main thread


from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT  # noqa: E402

CH_THINKING = "thinking"  # debug channel: the agent titlebar shows the thinking state line

# what the chat shows in an evicted container, per hygiene action; a keep_result pin is never greyed
HYGIENE_STUBS = {
    "size_cap": "[auto-evicted: oversized result - restore_evicted to reload, or grep a span]",
    "size_cap_store": "[auto-evicted: oversized result - restore_evicted to reload, or grep a span]",
    "ephemeral_sweep": "[auto-collapsed: transient introspection result]",
}
# actions the chat names in a system line: evictions that take content out of the context
HYGIENE_CHAT_LABELS = {
    "size_cap": "oversized tool result(s) auto-evicted",
    "size_cap_store": "oversized tool result(s) auto-evicted",
}


def _hygiene_chat_line(d):
    """The chat system line for a hygiene_report that took content out of the context, else None."""
    label = HYGIENE_CHAT_LABELS.get(d.get("action"))
    count = int(d.get("count") or 0)
    if not label or not count:
        return None
    tok = int(d.get("tokens") or 0)
    size = (f" ({tok / 1000:.1f}k tokens)" if tok >= 1000 else f" ({tok} tokens)") if tok else ""
    return (f'<div style="color:{theme.FG_MUTE};margin-top:6px;border-left:2px solid {theme.WARN};'
            f'padding-left:8px">Context hygiene: {count} {label}{size} - restore_evicted reloads them.</div>')


class AgentSessionController(QObject):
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

    # --- patch493: skills filesystem watcher ------------------------------
    def _ensure_skill_watcher(self):
        """Lazy init (s16 scar). Watches project skills + pending_skills:
        dirs (add/remove) AND each SKILL.md (edits)."""
        if getattr(self, "_skill_watcher", None) is not None:
            return
        try:
            from PySide6.QtCore import QFileSystemWatcher, QTimer
            self._skill_watcher = QFileSystemWatcher(self)
            self._skill_watch_timer = QTimer(self)
            self._skill_watch_timer.setSingleShot(True)
            self._skill_watch_timer.setInterval(300)
            self._skill_watch_timer.timeout.connect(self._skill_watch_fire)
            self._skill_changed = set()
            self._skill_watcher.fileChanged.connect(self._on_skill_fs_changed)
            self._skill_watcher.directoryChanged.connect(self._on_skill_fs_changed)
            self._rebuild_skill_watch_set()
        except Exception:
            import logging
            logging.exception("patch493: skill watcher init failed")

    def _skill_watch_roots(self):
        import os
        roots = []
        try:
            from agentkern.config import project_data_dir
            base = project_data_dir(Path(str(self._project_root())))
            for d in (base / "skills", base / "pending_skills"):
                if d.is_dir():
                    roots.append(d)
        except Exception:
            pass
        return roots

    def _rebuild_skill_watch_set(self):
        w = getattr(self, "_skill_watcher", None)
        if w is None:
            return
        try:
            want = set()
            for d in self._skill_watch_roots():
                want.add(str(d))
                for f in d.glob("*/SKILL.md"):
                    want.add(str(f))
                for sub in d.iterdir():
                    if sub.is_dir():
                        want.add(str(sub))  # catch SKILL.md create/delete
            have = set(w.files()) | set(w.directories())
            if have - want:
                w.removePaths(sorted(have - want))
            if want - have:
                w.addPaths(sorted(want - have))
        except Exception:
            import logging
            logging.exception("patch493: skill watch-set rebuild failed")

    def _on_skill_fs_changed(self, path):
        try:
            self._skill_changed.add(str(path))
        except Exception:
            pass
        try:
            import os
            w = self._skill_watcher
            if os.path.exists(path) and path not in (set(w.files()) | set(w.directories())):
                w.addPath(path)  # replace-on-save re-add
        except Exception:
            pass
        try:
            self._skill_watch_timer.start()
        except Exception:
            pass

    def _skill_watch_fire(self):
        try:
            from craftwerk.ui_qt.shared import global_logs
            changed = sorted(getattr(self, "_skill_changed", set()) or [])
            self._skill_changed = set()
            names = sorted({Path(p).parent.name if p.endswith("SKILL.md")
                            else Path(p).name for p in changed})
            if names:
                global_logs.append("System Log",
                    "[SKILLS] changed on disk: %s - store/panel refreshed. "
                    "Note: an ACTIVE span keeps its injected body; the next "
                    "use_skill picks up the new bytes." % ", ".join(names))
            self._rebuild_skill_watch_set()  # new/removed folders + re-adds
            self.refresh_skill_panel()
            sp = getattr(getattr(self, "window", None), "skill_store_panel", None)
            if sp is not None:
                sp.refresh()
        except Exception:
            import logging
            logging.exception("patch493: skill watch-fire failed")
    # --- end patch493 ------------------------------------------------------

    def refresh_skill_panel(self):
        panel = getattr(self, "skill_panel", None)
        if panel is not None:
            try:
                panel.refresh()
            except Exception:
                pass

    # patch194c: memory-only live-read overlay. transient (a read is only "in
    # flight" in THIS process); never persisted. path currently being read, or
    # None. The active_files panel renders a synthetic 'reading' row from it.
    _reading_path = None

    def reading_path(self):
        return self._reading_path

    def _install_ui_watchdog(self):
        # patch297: bg-sampler stall detector, gated on the 'watchdog' channel.
        import time as _t, threading as _th, traceback as _tb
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

    def skill_meta(self, name):
        """patch199b: resolve a skill by name -> {warnings, path, has_scripts,
        write_authority} for the panel's inspect/editor actions. {} on miss."""
        from agentkern.skills import discover_skills
        try:
            proot = getattr(self.window, "project_path", None)
            for s in discover_skills(Path(proot) if proot else None):
                if s.name == name:
                    return {"warnings": list(getattr(s, "warnings", []) or []),
                            "path": str(s.path),
                            "has_scripts": bool(getattr(s, "has_scripts", False)),
                            "write_authority": s.write_authority}
        except Exception:
            pass
        return {}

    def open_skill_in_editor(self, name):
        """patch199b: load a skill's SKILL.md into the Monaco editor tab."""
        meta = self.skill_meta(name)
        p = meta.get("path")
        if not p:
            return
        try:
            self.window.workspace.load_script(Path(p))
            self.window.central_tabs.setCurrentWidget(self.window.workspace)
        except Exception:
            pass

    def inspect_skill(self, name):
        """patch199b: ask the agent to inspect (and optionally repair) a skill.
        Injects a prompt into the chat input + sends via the one send path. The
        prompt names the skill, lists any soft-validation warnings, and REQUIRES
        a backup before any edit (the always-available repair affordance)."""
        meta = self.skill_meta(name)
        p = meta.get("path", "(unknown path)")
        warns = meta.get("warnings", [])
        lines = [f"Inspect the skill '{name}' (file: {p}).",
                 "Explain what it does and how it is meant to be used."]
        if warns:
            lines.append("It has these validation warnings: "
                         + "; ".join(warns) + ".")
            lines.append("If I ask you to fix them, FIRST copy the file to "
                         f"{p}.bak, then edit the original.")
        prompt = " ".join(lines)
        try:
            box = self.window.chat_panel.input_box
            box.setPlainText(prompt)
            self.send_message()
        except Exception:
            pass

    def pending_skill_installs(self):
        """patch456: pending_tasks kind='skill_install' for the Skill store."""
        from agentkern import store_db as _db
        import json as _j
        out = []
        try:
            c = _db.connect()
            for r in _db.list_pending_tasks(c, kind="skill_install"):
                try:
                    p = _j.loads(r["payload_json"]) or {}
                except Exception:
                    p = {}
                r["name"] = p.get("name") or p.get("skill") or "(unknown)"
                r["payload"] = p
                out.append(r)
        except Exception:
            pass
        return out

    def install_skill(self, name):
        """patch456: HUMAN approval path - the button IS the approval.
        install_pending_skill does its own task bookkeeping."""
        from agentkern.skills import install_pending_skill
        return install_pending_skill(self.window.project_path, name)

    def discard_skill_install(self, event_id):
        """patch456: status flip ONLY - staged folder stays (rm is human)."""
        from agentkern import store_db as _db
        c = _db.connect()
        _db.set_pending_task_status(c, event_id, "dismissed")
        c.commit()

    def skill_spans_rows(self):
        """patch194b: thin pass-through to session_store.skill_spans for the
        Workshop skill panel (panel never touches the store directly)."""
        from agentkern import session_store as _store
        try:
            return _store.skill_spans(self.chat_session_id)
        except Exception:
            return []

    def force_fold_skill(self):
        """patch194b: end the active skill from the UI. SAME effect as
        EndSkillTool (one algorithm): clear the live active_skill marker AND
        append a skill_end spine event so the span closes. Best-effort."""
        from agentkern import session_store as _store
        try:
            svc = getattr(getattr(self, "agent_thread", None), "service", None)
            loop = getattr(svc, "loop", None)
            ctx = getattr(loop, "ctx", None)
            if isinstance(ctx, dict):
                ctx["active_skill"] = None
        except Exception:
            pass
        try:
            spans = _store.skill_spans(self.chat_session_id)
            if not any(s.get("active") for s in (spans or [])):
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("System Log",
                    "[SKILL] force_fold: no active span; skip skill_end.")
                return
        except Exception:
            pass  # if the reader fails, fall through (old behavior)
        try:
            c = _store.connect()
            try:
                _store.append_event(c, "session", "skill_end",
                                    self.chat_session_id)
                c.commit()
            finally:
                c.close()
        except Exception:
            pass

    def _run_finish_tail(self):
        """patch300: orchestrate the post-run tail OFF the GUI thread. The two
        dedups each split into a pure store SCAN (worker) + a GUI APPLY (main).
        They have an ordering dependency (reread dedup, then skill dedup, then
        the panel refreshes all read post-dedup state), so they chain: scan A ->
        apply A -> scan B -> apply B -> final GUI refreshes. One worker at a time;
        GUI mutation only ever on the main thread. Never raises into the slot."""
        try:
            self._finish_reread_scan()
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[TAIL] start failed: {_e}")
            self._finish_tail_done()

    def _finish_reread_scan(self):
        """patch300 step 1: scan stale re-reads off-thread."""
        from agentkern import session_store as _store
        sid = self.chat_session_id
        th = _StoreScanThread(lambda: _store.loaded_files_in_context(sid))
        th.scanned.connect(self._finish_reread_apply)
        self._tail_thread = th
        th.start()

    @Slot(object)
    def _finish_reread_apply(self, rows):
        """patch300 step 1 apply (main thread): evict older live reads per path
        (the patch173 logic), then chain to the skill-dedup scan. GUI-only work
        (grey, counter) stays here; the store scan already happened off-thread."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:  # 1068c: seq back-fill (post-persist; fills any stamped bubble missing data-seq)
            import json as _j1068
            _pairs1068 = _store.recent_id_seq_pairs(self.chat_session_id, limit=30)
            if _pairs1068:
                self.window.chat_panel.web_view.page().runJavaScript(
                    "(function(m){window._seqMap807=Object.assign(window._seqMap807||{},m);"
                    "document.querySelectorAll('[data-turn-id]:not([data-seq])').forEach(function(el){"
                    "var s=window._seqMap807[el.getAttribute('data-turn-id')];"
                    "if(s!=null)el.setAttribute('data-seq',s);});})("
                    + _j1068.dumps(dict(_pairs1068)) + ");")
        except Exception:
            import logging; logging.exception("1068c seq backfill failed")
        any_change = False
        try:
            for rec in (rows or []):
                if rec.get("status") != "active" or rec.get("reads", 0) <= 1:
                    continue
                path = rec["path"]
                ids = _store.tool_result_ids_for_path(path, self.chat_session_id)
                if len(ids) <= 1:
                    continue
                older = ids[:-1]
                stub = "[superseded by a later read of " + str(path) + "]"
                n = _store.evict_turns(older, self.chat_session_id, stub=stub)
                if n:
                    any_change = True
                    self._push_evicted_to_view(older, stub)
                    global_logs.append("System Log",
                        "[REREAD] superseded %d stale read(s) of %s" % (n, path))
        except Exception as _e:
            global_logs.append("System Log", f"[REREAD] apply failed: {_e}")
        if any_change:
            try:
                self.chat_history = _store.load_active_context(self.chat_session_id)
            except Exception:
                pass
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            # patch517: REREAD evict-apply owes file-view + inspector legs
            try:
                self.refresh_active_files()
            except Exception:
                pass
            try:
                self.refresh_token_inspector()
            except Exception:
                pass
        self._finish_skill_scan()

    def _finish_skill_scan(self):
        """patch300 step 2: scan stale skill-body spans off-thread (the 192ms
        skill_spans <- stale_skill_body_spans the watchdog named)."""
        from agentkern import session_store as _store
        sid = self.chat_session_id
        th = _StoreScanThread(lambda: _store.stale_skill_body_spans(sid))
        th.scanned.connect(self._finish_skill_apply)
        self._tail_thread = th
        th.start()

    @Slot(object)
    def _finish_skill_apply(self, stale):
        """patch300 step 2 apply (main thread): drop stale skill-body spans
        (the patch271 logic), grey them, then run the final panel refreshes."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        if stale:
            try:
                _n, aff_all = _store.drop_skill_spans(stale, self.chat_session_id)
                if _n > 0:
                    global_logs.append("System Log",
                        "[SKILL-DEDUP] dropped %d stale skill-body span(s)" % len(stale))
                    try:
                        import json as _j300
                        panel = getattr(self.window, "chat_panel", None)
                        if panel is not None and aff_all:
                            page = panel.web_view.page()
                            _calls = ";".join(
                                "if(window._greyTurn) _greyTurn(%s)" % _j300.dumps(str(_e))
                                for _e in aff_all)
                            page.runJavaScript(_calls)
                    except Exception:
                        pass
                    try:
                        self.chat_history = _store.load_active_context(
                            self.chat_session_id)
                    except Exception:
                        pass
                    try:
                        self._refresh_token_counter(use_server_exact=False)
                    except Exception:
                        pass
            except Exception as _e:
                global_logs.append("System Log", f"[SKILL-DEDUP] apply failed: {_e}")
        self._finish_tail_done()

    def _finish_tail_done(self):
        """patch300 step 3 (main thread): the final panel refreshes, once, after
        both dedups have settled. Each panel is itself a projection (visibility-
        gated, patch280/290); the heavy store work is already off-thread."""
        try:
            self.refresh_active_files()
        except Exception:
            pass
        try:
            self.refresh_skill_panel()  # patch292: once/run, not /tool
        except Exception:
            pass
        try:
            self.refresh_token_inspector()  # patch290: once/run, not /tool
        except Exception:
            pass

    def _tcids_for_turn_ids(self, turn_ids):
        """Map tool_result event_ids -> tool_call_id (the DOM container id)."""
        import json as _j
        out = []
        if not turn_ids:
            return out
        try:
            from agentkern import session_store as _store
            c = _store.connect()
            try:
                for tid in turn_ids:
                    row = c.execute(
                        "SELECT tool_calls_json FROM chat_turns WHERE event_id=?",
                        (tid,)).fetchone()
                    if not row or not row[0]:
                        continue
                    try:
                        tcid = _j.loads(row[0]).get("tool_call_id")
                    except Exception:
                        tcid = None
                    if tcid:
                        out.append(tcid)
            finally:
                c.close()
        except Exception:
            pass
        return out

    def _push_evicted_to_view(self, turn_ids, stub):
        """patch175: grey + close the evicted tool containers in-place by
        their tool_result event_id (== the DOM container id). Targeted JS;
        no full replay (avoids the _MAX_REPLAYS guard)."""
        try:
            import json as _json
            panel = getattr(self.window, "chat_panel", None)
            if panel is None:
                return
            page = panel.web_view.page()
            _tc537 = self._tcids_for_turn_ids(turn_ids)
            from agentkern.debug import log as _dlog537  # patch537
            _dlog537("evict", "push: %d turn_ids -> tcids=%s" % (len(turn_ids), _tc537))
            for tcid in _tc537:
                page.runJavaScript(
                    "if(window.markToolEvicted) markToolEvicted(%s, %s);"
                    % (_json.dumps(str(tcid)), _json.dumps(str(stub))))
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log",
                "[REREAD] view repaint failed: %s" % _e)

    # ── patch106: active-files panel support ───────────────────────────
    def _push_restored_to_view(self, turn_ids):
        """patch543: un-grey restored containers in-place with the real bytes
        (inverse of the 175 evict push). Targeted JS; no replay."""
        try:
            import json as _json
            from agentkern.store_db import connect as _conn543
            panel = getattr(self.window, "chat_panel", None)
            if panel is None:
                return
            page = panel.web_view.page()
            c = _conn543()
            try:
                for tid in turn_ids:
                    row = c.execute(
                        "SELECT tool_calls_json, content FROM chat_turns "
                        "WHERE event_id=? AND COALESCE(in_context,1)=1",  # patch546: only live rows have a node to un-grey
                        (tid,)).fetchone()
                    if not row or not row[0]:
                        continue
                    try:
                        tcid = _json.loads(row[0]).get("tool_call_id")
                    except Exception:
                        tcid = None
                    if tcid:
                        page.runJavaScript(
                            "if(window.markToolRestored) markToolRestored(%s, %s);"
                            % (_json.dumps(str(tcid)), _json.dumps(row[1] or "")))
            finally:
                c.close()
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log",
                "[RESTORE] view repaint failed: %s" % _e)

    def _disk_delta(self, path):
        """patch490: ONE algorithm, two consumers (skip + indicator).
        Returns 'unchanged' | 'stale' | 'missing'. Compares the newest
        in-context tool_result bytes vs disk read through the SAME
        read_file path at the read cap (truncated-vs-truncated)."""
        from agentkern import store_files as _sf
        s = self.window.app_config.settings
        max_chars = _read_cap.cap_chars(s)  # r-084: the dial, else half the window
        # patch520: algorithm lifted to store_files.disk_delta (one algorithm,
        # three consumers: skip + indicator + read_file unchanged-stub).
        return _sf.disk_delta(str(path), self.chat_session_id, max_chars,
                              self._project_root())

    def reread_stale_files(self):
        """patch490: batch re-read - touches ONLY rows marked stale."""
        from craftwerk.ui_qt.shared import global_logs
        stale = [r.get("path") for r in self.active_files_rows()
                 if r.get("stale")]
        if not stale:
            global_logs.append("System Log",
                "[REFRESH] re-read all: no stale files.")
            return
        for p in stale:
            self.refresh_file_manual(p)
        global_logs.append("System Log",
            "[REFRESH] re-read all: %d stale file(s) refreshed." % len(stale))
        self.refresh_active_files()

    def active_files_rows(self):
        """Rows for the ActiveFilesPanel: store facts (loaded files) overlaid
        with the transient CAR ratings stashed after each run."""
        from agentkern import session_store as _store
        rows = []
        try:
            rows = _store.loaded_files_in_context(self.chat_session_id)
        except Exception:
            rows = []
        car = getattr(self, "_car_ratings", {}) or {}
        _act546 = [str(rec.get("path")) for rec in rows
                   if rec.get("status") == "active"]
        _delta546 = {}
        if _act546:
            try:  # patch546: ONE bulk pass (was per-row connect, ~130ms each)
                from agentkern import store_files as _sf546
                _s546 = self.window.app_config.settings
                _delta546 = _sf546.disk_deltas(
                    _act546, self.chat_session_id,
                    _read_cap.cap_chars(_s546),  # r-084
                    self._project_root())
            except Exception as _de:
                from craftwerk.ui_qt.shared import global_logs as _gl546
                _gl546.append("System Log", "[ROWS] bulk delta failed: %s" % _de)
        for rec in rows:
            rec["car"] = car.get(rec.get("path"))
            if rec.get("status") == "active":
                rec["stale"] = (_delta546.get(str(rec.get("path"))) == "stale")
        return rows

    def refresh_active_files(self):
        # patch551: coalesce - click handler + watch-fire + debounce all land
        # in one 60ms window; only the LAST schedules the real pass.
        try:
            from PySide6.QtCore import QTimer
            t = getattr(self, "_raf_timer551", None)
            if t is None:
                t = QTimer(self)
                t.setSingleShot(True)
                t.setInterval(60)
                t.timeout.connect(self._refresh_active_files_now)
                self._raf_timer551 = t
            t.start()
            return
        except Exception:
            pass  # headless / no QApplication: fall through synchronously
        self._refresh_active_files_now()

    def _refresh_active_files_now(self):
        """patch555: rows computed on _StoreScanThread (s6 guardrail: no store
        on the GUI thread); latest-wins via _af_seq; sync fallback."""
        panel = getattr(self, "active_files_panel", None)
        if panel is None:
            return
        try:
            self._af_seq = getattr(self, "_af_seq", 0) + 1
            _my = self._af_seq
            th = _StoreScanThread(self.active_files_rows)
            th._cw_seq = _my  # 1074
            th.scanned.connect(self._on_af_scanned)
            th.start()
        except Exception:
            try:
                panel.refresh()
                self._rebuild_ctx_watch_set()
            except Exception:
                pass

    def _on_af_scanned(self, rows):
        # 1074: bound slot = queued to GUI thread; seq rides sender
        _s = getattr(self.sender(), "_cw_seq", None)
        self._apply_af_rows(rows, _s)

    def _apply_af_rows(self, rows, seq=None):
        if seq is not None and seq != getattr(self, "_af_seq", None):
            return  # stale worker result
        panel = getattr(self, "active_files_panel", None)
        try:
            if panel is not None:
                panel.refresh(rows=rows if isinstance(rows, list) else None)
        except Exception:
            pass
        self._rebuild_ctx_watch_set()  # memo-warm after the worker pass: cheap

    # --- patch491: ctx-files filesystem watcher -------------------------
    def _ensure_ctx_watcher(self):
        """Lazy init (NEVER at import time - s16 pre-QApplication scar)."""
        if getattr(self, "_ctx_watcher", None) is not None:
            return
        try:
            from PySide6.QtCore import QFileSystemWatcher, QTimer
            self._ctx_watcher = QFileSystemWatcher(self)
            self._ctx_watch_timer = QTimer(self)
            self._ctx_watch_timer.setSingleShot(True)
            self._ctx_watch_timer.setInterval(300)  # debounce
            self._ctx_watch_timer.timeout.connect(self._ctx_watch_fire)
            self._ctx_watcher.fileChanged.connect(self._on_ctx_file_changed)
            self._rebuild_ctx_watch_set()
        except Exception:
            import logging
            logging.exception("patch491: ctx watcher init failed")

    def _ctx_abs(self, path):
        import os
        p = str(path or "")
        if os.path.isabs(p):
            return p
        try:
            return os.path.join(str(self._project_root()), p)
        except Exception:
            return p

    def _rebuild_ctx_watch_set(self):
        """Watch exactly the active ctx-file paths (abs, existing)."""
        w = getattr(self, "_ctx_watcher", None)
        if w is None:
            return
        try:
            import os
            from agentkern import session_store as _store
            rows = _store.loaded_files_in_context(self.chat_session_id) or []
            want = {self._ctx_abs(r.get("path")) for r in rows
                    if r.get("status") == "active"}
            want = {p for p in want if p and os.path.isfile(p)}
            have = set(w.files())
            if have - want:
                w.removePaths(sorted(have - want))
            if want - have:
                w.addPaths(sorted(want - have))
        except Exception:
            import logging
            logging.exception("patch491: watch-set rebuild failed")

    def _on_ctx_file_changed(self, path):
        # replace-on-save (rename+create) drops the watch - re-add if back.
        try:
            import os
            w = self._ctx_watcher
            if os.path.isfile(path) and path not in w.files():
                w.addPath(path)
        except Exception:
            pass
        try:
            self._ctx_watch_timer.start()  # coalesce bursts
        except Exception:
            pass

    def _ctx_watch_fire(self):
        try:
            self.refresh_active_files()
        except Exception:
            import logging
            logging.exception("patch491: watch-fire refresh failed")
    # --- end patch491 ----------------------------------------------------

    def refresh_file_manual(self, path):
        """patch129: re-read fresh bytes for `path`, fold the PRIOR
        in-context read result(s) to in_context=0, and append a fresh load
        pair so the agent reads one current copy. Manual; the auto layer
        calls this from a post-compaction policy."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:
            if self._disk_delta(path) == "unchanged":  # patch490: skip
                global_logs.append("System Log",
                    f"[REFRESH] {path}: unchanged on disk - kept in-context copy (no fold/stage).")
                return
            # fold the current in-context result(s) for this path first so
            # the stale copy stops counting / being read.
            old = _store.tool_result_ids_for_path(
                path, self.chat_session_id)
            if old:
                from agentkern import store_files as _sf539
                _pair539 = _sf539.parent_call_ids_for_results(
                    old, self.chat_session_id)  # patch539: fold the PAIR
                _store.mark_out_of_context(
                    list(old) + _pair539, self.chat_session_id)
            # now stage fresh bytes as a live load (reuses stage path).
            self.stage_file_from_path(path, load=True)
            global_logs.append("System Log",
                f"[REFRESH] {path}: fresh bytes now live in context "
                f"({len(old)} stale copy(ies) folded, recoverable).")
        except Exception as _e:
            global_logs.append("System Log",
                f"[REFRESH] failed for {path}: {_e}")

    def stage_file_from_path(self, path, load=True):
        """patch128: put an explorer/preset file into context as a synth
        read. load=True -> agent sees bytes; load=False -> staged (folded)
        + availability note. Reads real bytes up to the read cap, then calls
        session_store.stage_or_load_file."""
        from agentkern import session_store as _store
        from agentkern.file_tools import read_file
        from craftwerk.ui_qt.shared import global_logs
        try:
            proot = self._project_root()
            s = self.window.app_config.settings
            max_chars = _read_cap.cap_chars(s)  # r-084: the dial, else half the window
            content, err = read_file(str(path), max_chars=max_chars,
                                     project_root=proot)
            if err:
                global_logs.append("System Log",
                    f"[STAGE] read failed for {path}: {err}")
                return
            _store.stage_or_load_file(
                str(path), content or "", self.chat_session_id,
                load=bool(load), notify=True)
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            verb = "loaded" if load else "staged"
            global_logs.append("System Log",
                f"[STAGE] {verb} {path} into context files.")
            self.refresh_active_files()
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[STAGE] failed for {path}: {_e}")

    def unload_file_manual(self, path):
        """patch128: gentle user unload — EVICT the file's tool_result(s) to
        in_context=2 + stub (patch538) - container greys live, pair stays
        intact for the 528 heal, recoverable. Was a bare fold."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:
            tids = _store.tool_result_ids_for_path(
                path, self.chat_session_id)
            if not tids:
                global_logs.append("System Log",
                    f"[UNLOAD] nothing loaded for {path}.")
                return
            import time as _t544b
            _e0544 = _t544b.monotonic()
            n = _store.evict_turns(tids, self.chat_session_id,
                stub="unloaded by user - bytes reclaimed, recoverable")  # patch538
            self._push_evicted_to_view(tids, "unloaded - bytes reclaimed")  # patch538
            # patch362: null the live run service so the counter re-sums the
            # FOLDED chat_history, not the stale pre-fold service.messages
            # (the manual-fold path at compact_now does the same, patch123).
            self.service = None
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[UNLOAD] evicted {n} result(s) for {path} (recoverable).")  # patch538
            self.refresh_active_files()
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()  # patch362: the missing 3rd
            except Exception:
                pass
            try:
                _ssp569 = getattr(getattr(self, "window", None), "skill_store_panel", None)
                if _ssp569 is not None:
                    _ssp569.refresh()  # patch569: 556 gate blocks the debounce skill leg off-run
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[UNLOAD] failed for {path}: {_e}")

    def reload_file_manual(self, path):
        """patch128: restore a file's results from folded(0) OR evicted(2)
        back to in_context=1. Generalizes restore_file_manual (which only
        handled =2 and so could not reload a STAGED file at 0)."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        import json as _j
        try:
            c = _store.connect()
            try:
                rrows = c.execute(
                    "SELECT t.event_id, t.tool_calls_json FROM chat_turns t "
                    "JOIN events e ON e.id=t.event_id "
                    "WHERE e.session_id=? AND t.role='tool_result' "
                    "AND COALESCE(t.in_context,1) IN (0,2)",
                    (self.chat_session_id,)).fetchall()
                arows = c.execute(
                    "SELECT t.tool_calls_json FROM chat_turns t "
                    "JOIN events e ON e.id=t.event_id "
                    "WHERE e.session_id=? AND t.role='assistant' "
                    "AND t.tool_calls_json IS NOT NULL",
                    (self.chat_session_id,)).fetchall()
            finally:
                c.close()
            id_to_path = {}
            for (tcj,) in arows:
                try:
                    for tc in _j.loads(tcj or "[]"):
                        a = tc.get("args", {}) or {}
                        p = a.get("path") or a.get("directory")
                        if p and tc.get("id"):
                            id_to_path[tc["id"]] = p
                except Exception:
                    continue
            targets = []
            for (eid, payload) in rrows:
                try:
                    tcid = _j.loads(payload or "{}").get("tool_call_id")
                except Exception:
                    tcid = None
                if id_to_path.get(tcid) == path:
                    targets.append(eid)
            newest = self._newest_result_for_path(path)  # r-100: only the newest copy of the file returns
            targets = [newest] if newest in targets else []
            if not targets:
                global_logs.append("System Log",
                    f"[RELOAD] the newest read of {path} is already in context, or there is none.")
                return
            import time as _t544
            _t0544 = _t544.monotonic()
            _n544 = _store.restore_evicted(targets, self.chat_session_id)
            self._push_restored_to_view(targets)  # patch543: un-grey live
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[RELOAD] restored {_n544} result(s) for {path}"
                + ("" if _n544 else " - its newest read is folded under a summary") + ".")
            self._on_tool_end_refresh("")  # patch533: manual curation -> debounce (525 mid-span skill legs)
            self.refresh_active_files()
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()  # patch496
            except Exception:
                pass
            try:
                _ssp569 = getattr(getattr(self, "window", None), "skill_store_panel", None)
                if _ssp569 is not None:
                    _ssp569.refresh()  # patch569: 556 gate blocks the debounce skill leg off-run
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[RELOAD] failed for {path}: {_e}")

    def create_snapshot_now(self, name):
        """B1: capture a labeled instant = HEAD sha + current chat-seq ceiling.
        Copies nothing; appends a snapshot event (§0.1). Returns event_id or None."""
        from agentkern import session_store as _store
        from agentkern import git_tools as _git
        from craftwerk.ui_qt.shared import global_logs
        try:
            sha = _git.current_sha() or ""
            c = _store.connect()
            try:
                row = c.execute(
                    "SELECT MAX(e.seq) FROM events e WHERE e.session_id=?",
                    (self.chat_session_id,)).fetchone()
            finally:
                c.close()
            ceiling = row[0] if row and row[0] is not None else 0
            eid = _store.create_snapshot(self.chat_session_id, name, ceiling, sha, "")
            global_logs.append("System Log",
                f"[SNAPSHOT] created '{name}' seq<={ceiling} sha={sha[:8]}")
            self.spine_changed.emit(self.chat_session_id)
            return eid
        except Exception as _e:
            global_logs.append("System Log", f"[SNAPSHOT] create failed: {_e}")
            return None

    def do_restore_snapshot(self, snapshot_event_id):
        """B1: restore to a snapshot. git (stash-first checkout) -> append restore
        event -> reload chat (ceiling auto-resolves in the assembler) -> replay.
        Append-only: nothing rewound (§0.1). Returns True on success."""
        from agentkern import session_store as _store
        from agentkern import git_tools as _git
        from craftwerk.ui_qt.shared import global_logs
        try:
            snap = _store.get_snapshot(snapshot_event_id)
            if not snap:
                global_logs.append("System Log", "[RESTORE] snapshot not found")
                return False
            if snap.get("fs_sha"):
                res = _git.restore_to_sha(snap["fs_sha"])
                if not res.get("ok"):
                    global_logs.append("System Log",
                        f"[RESTORE] git failed: {res.get('error')}")
                    return False
                if res.get("stashed"):
                    global_logs.append("System Log",
                        "[RESTORE] dirty tree stashed before checkout")
            _store.restore_snapshot(self.chat_session_id, snapshot_event_id)
            self.chat_history = _store.load_active_context(self.chat_session_id) or []
            # 1120: clear stale DOM before restore replay (clear_chat's 186
            # pattern) - replay APPENDS; a dirty #chat doubles every bar.
            try:
                self.window.chat_panel.web_view.page().runJavaScript(
                    "if(window.clearChat) clearChat();")
                type(self)._REPLAY_INVOCATIONS = max(
                    0, type(self)._REPLAY_INVOCATIONS - 1)
            except Exception:
                pass
            try:
                self._replay_chat_into_view()
            except Exception:
                pass
            global_logs.append("System Log",
                f"[RESTORE] '{snap['name']}' -> seq<={snap['chat_until_seq']}")
            # patch496: restore changes context wholesale - refresh all views
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            self.refresh_active_files()
            try:
                self.refresh_token_inspector()  # patch496
            except Exception:
                pass
            self.spine_changed.emit(self.chat_session_id)
            return True
        except Exception as _e:
            global_logs.append("System Log", f"[RESTORE] failed: {_e}")
            return False

    def _fire_live_diff(self, name, args, details):
        """patch358: GUI-thread router calls this on tool_execution_end. v1:
        replace_text/replace_regex carry details=(old,new). apply_patch's
        details is a str -> §9 follow-up."""
        if name not in ("replace_text", "replace_regex"):
            return
        if not (isinstance(details, (tuple, list)) and len(details) == 2):
            return
        ws = getattr(self.window, "workspace", None)
        if ws and hasattr(ws, "animate_edit"):
            try:
                ws.animate_edit((args or {}).get("path") or "",
                                details[0] or "", details[1] or "")
            except Exception:
                pass

    def _editor_preamble(self, path):
        """Resolve path against the project root -> the file, or None, logged, when it does not exist."""
        from pathlib import Path as _P
        from craftwerk.ui_qt.shared import global_logs
        p = _P(path)
        if not p.is_absolute():
            proot = self._project_root()
            if proot:
                p = _P(proot) / p
        if not p.exists():
            global_logs.append("System Log", "[EDITOR] skip open (no such file): %s" % path)
            return None
        return p

    def open_file_in_editor(self, path):
        """patch128: open a context-files row in the workspace editor."""
        from craftwerk.ui_qt.shared import global_logs
        try:
            p = self._editor_preamble(path)
            if p is None:
                return
            ws = getattr(self.window, "workspace", None)
            if ws and hasattr(ws, "load_script"):
                ws.load_script(p)
                try:
                    self.window.central_tabs.setCurrentWidget(ws)
                except Exception:
                    pass
            else:
                global_logs.append("System Log",
                    "[EDITOR] workspace editor unavailable.")
        except Exception as _e:
            global_logs.append("System Log",
                f"[EDITOR] open failed for {path}: {_e}")

    def evict_file_manual(self, path):
        """Manual evict from the panel — reclaim tokens, NO finding written
        (the user is not recording a fact). Plain stub; recoverable."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:
            tids = _store.tool_result_ids_for_path(path, self.chat_session_id)
            if not tids:
                global_logs.append("System Log",
                    f"[EVICT] manual: nothing loaded for {path}.")
                return
            stub = _store.render_eviction_stub(path)
            n = _store.evict_turns(tids, self.chat_session_id, stub=stub)
            self._push_evicted_to_view(tids, stub)  # patch175
            # mirror into the live history so the next turn assembly agrees
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[EVICT] manual: evicted {n} result(s) for {path}.")
            self._on_tool_end_refresh("")  # patch533: manual curation -> debounce (525 mid-span skill legs)
            # patch517: the missing file-view leg (the s9 unload desync)
            try:
                self.refresh_active_files()
            except Exception:
                pass
            # patch108: context shrank — refresh the chat token counter now
            # (estimate; reconciles to server-exact on the next turn).
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()  # patch496
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[EVICT] manual evict failed for {path}: {_e}")

    def _newest_result_for_path(self, path):
        """The event id of this chat's newest tool result that read path, in context or not; None if none did.
        An older read shows the file as it was before later edits, so reload and restore bring back this one only."""
        from agentkern import session_store as _store
        import json as _j
        c = _store.connect()
        try:
            calls = c.execute(
                "SELECT t.tool_calls_json FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='assistant' AND t.tool_calls_json IS NOT NULL",
                (self.chat_session_id,)).fetchall()
            results = c.execute(
                "SELECT t.event_id, t.tool_calls_json FROM chat_turns t JOIN events e ON e.id=t.event_id "
                "WHERE e.session_id=? AND t.role='tool_result' ORDER BY e.seq DESC",
                (self.chat_session_id,)).fetchall()
        finally:
            c.close()
        ids = set()
        for (tcj,) in calls:
            try:
                for tc in _j.loads(tcj or "[]"):
                    a = tc.get("args", {}) or {}
                    if (a.get("path") or a.get("directory")) == path and tc.get("id"):
                        ids.add(tc["id"])
            except ValueError:
                continue
        for eid, payload in results:
            try:
                if _j.loads(payload or "{}").get("tool_call_id") in ids:
                    return eid
            except ValueError:
                continue
        return None

    def restore_file_manual(self, path):
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:
            # restore covers all evicted results for this path's calls
            import json as _j
            c = _store.connect()
            try:
                rrows = c.execute(
                    "SELECT t.event_id, t.tool_calls_json FROM chat_turns t "
                    "JOIN events e ON e.id=t.event_id "
                    "WHERE e.session_id=? AND t.role='tool_result' "
                    "AND COALESCE(t.in_context,1)=2",
                    (self.chat_session_id,)).fetchall()
            finally:
                c.close()
            # map back to path via tool_result_ids_for_path is for in_context=1
            # only, so resolve evicted ones by matching the call args here.
            id_to_path = {}
            c = _store.connect()
            try:
                arows = c.execute(
                    "SELECT t.tool_calls_json FROM chat_turns t "
                    "JOIN events e ON e.id=t.event_id "
                    "WHERE e.session_id=? AND t.role='assistant' "
                    "AND t.tool_calls_json IS NOT NULL",
                    (self.chat_session_id,)).fetchall()
            finally:
                c.close()
            for (tcj,) in arows:
                try:
                    for tc in _j.loads(tcj or "[]"):
                        a = tc.get("args", {}) or {}
                        p = a.get("path") or a.get("directory")
                        if p and tc.get("id"):
                            id_to_path[tc["id"]] = p
                except Exception:
                    continue
            targets = []
            for (eid, payload) in rrows:
                try:
                    tcid = _j.loads(payload or "{}").get("tool_call_id")
                except Exception:
                    tcid = None
                if id_to_path.get(tcid) == path:
                    targets.append(eid)
            newest = self._newest_result_for_path(path)  # r-100: only the newest copy of the file returns
            targets = [newest] if newest in targets else []
            if not targets:
                return
            import time as _t544
            _t0544 = _t544.monotonic()
            _n544 = _store.restore_evicted(targets, self.chat_session_id)
            self._push_restored_to_view(targets)  # patch543: un-grey live
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[EVICT] manual: restored {len(targets)} result(s) for {path}.")
            # patch108: context grew back — refresh the chat token counter.
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()  # patch496
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[EVICT] manual restore failed for {path}: {_e}")

    @Slot()
    def clear_chat(self):
        # patch29: hide (don't delete) the persisted turns, then drop the
        # live list. The raw turns remain on the spine for history/restore.
        try:
            from agentkern import session_store as _store
            for m in self.chat_history or []:
                mid = getattr(m, "id", None)
                if mid:
                    _store.set_turn_status(mid, "dropped")
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[CHAT] clear persist failed: {_e}")
        # patch185: rebuild from the store — hidden raw turns drop out,
        # in_context=1 summaries survive, so the cleared chat keeps compactions.
        try:
            from agentkern import session_store as _store185
            self.chat_history = _store185.load_active_context(
                self.chat_session_id) or []
        except Exception:
            self.chat_history = []
        # patch185: re-arm replay so the reload's loadFinished re-emits the
        # surviving compaction bars (the replay also refreshes the counter).
        # Drop the invocation count by one: a deliberate clear is not the
        # re-entrant loop the _MAX_REPLAYS guard targets.
        # direct replay: reload()+one-shot loadFinished won't re-fire, so
        # repaint in place from the rebuilt chat_history (surviving compactions).
        self._server_exact_tokens = None
        # patch186: clear ONLY the #chat container (keeps the bridge + window.*
        # render fns alive — body.innerHTML='' destroyed them so replay below
        # had nothing to call). Then replay re-emits surviving compactions.
        try:
            page = self.window.chat_panel.web_view.page()
            page.runJavaScript("if(window.clearChat) clearChat();")
        except Exception:
            pass
        try:
            type(self)._REPLAY_INVOCATIONS = max(
                0, type(self)._REPLAY_INVOCATIONS - 1)
        except Exception:
            pass
        try:
            self._replay_chat_into_view()
        except Exception:
            pass
        try:
            self.refresh_active_files()
        except Exception:
            pass
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log", "[CHAT] Chat history cleared.")

    # patch29: persistence helpers ----------------------------------------
    def _persist_chat(self, messages=None, session_id=None):
        try:
            from agentkern import session_store as _store
            _store.save_turns((self.chat_history if messages is None else messages) or [],
                              session_id or self.chat_session_id)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[CHAT] persist failed: {_e}")

    # --- r-052: a chat is a session - start a new one, list them, switch between them ---------------
    def _bench_context(self):
        """The active preset and its benchmark-relevant Settings values, for the agent's benchmark tools."""
        from craftwerk import bench
        from craftwerk.ui_qt.shared import model_overrides as _mo
        name = self.window.app_config.settings.get("llm_model") or ""
        return {"preset": name, "settings": bench.settings_of(_mo.merged_params(name)) if name else {}}

    def _start_queued_bench(self):
        """Start a run the agent queued during the turn that just ended; it restarts the active model after."""
        from craftwerk.ui_qt.shared.bench_runner import runner
        r = runner()
        if r.busy():
            return
        req = r.take_pending()
        if req is not None:
            req["restart_model"] = self.window.app_config.settings.get("llm_model")
            r.start(req)

    def _bench_system(self, text):
        self.window.chat_panel.web_view.page().runJavaScript(f"appendSystem({json.dumps(text)});")

    def _on_bench_line(self, ln):
        global_logs.append("System Log", "[BENCH] " + ln)

    def _on_bench_started(self, req):
        self.window.chat_panel.set_running(True)
        self._bench_system(f"Benchmark of {req.get('preset')} ({req.get('mode') or 'measure'}) is running; "
                           "the LLM server is stopped until it ends.")

    def _on_bench_finished(self, out):
        """Show the result; an agent's run whose chat is open and idle goes back to the agent as the next message."""
        from craftwerk.ui_qt.shared.bench_runner import summary
        self.window.chat_panel.set_running(False)
        text = summary(out)
        self._bench_system(text)
        req = out.get("request") or {}
        if (req.get("source") == "agent" and req.get("chat_session_id") in (None, self.chat_session_id)
                and out.get("server_ready") is not False and not self._turn_running()
                and not self.window.chat_panel.input_box.toPlainText().strip()):
            self.window.chat_panel.input_box.setPlainText("[benchmark result]\n" + text)
            self.send_message()

    def _turn_running(self):
        return bool(getattr(self, "agent_thread", None)) and self.agent_thread.isRunning()

    def new_chat(self):
        """Start a fresh chat session; the current one stays whole on the spine. Returns the new id, or None."""
        from datetime import datetime
        sid = datetime.now().strftime("chat-%Y%m%d-%H%M%S")
        while sid == self.chat_session_id or any(c["id"] == sid for c in self.list_chats(limit=500)):
            sid += "x"
        return sid if self.switch_session(sid) else None

    def list_chats(self, limit=30):
        """Chats of this project, newest activity first: {'id', 'label', 'turns', 'last'}; label is the first user
        prompt. The current chat is always listed."""
        from agentkern import session_store as _store
        c = _store.connect()
        try:
            rows = c.execute(
                "SELECT e.session_id, COUNT(*), MAX(e.seq), MAX(e.ts) FROM chat_turns t "
                "JOIN events e ON e.id = t.event_id WHERE e.session_id IS NOT NULL "
                "GROUP BY e.session_id ORDER BY MAX(e.seq) DESC LIMIT ?", (int(limit),)).fetchall()
            out = []
            for sid, n, _seq, last in rows:
                first = c.execute(
                    "SELECT t.content FROM chat_turns t JOIN events e ON e.id = t.event_id "
                    "WHERE e.session_id = ? AND t.role = 'user' ORDER BY e.seq LIMIT 1", (sid,)).fetchone()
                label = " ".join(str(first[0] if first else "").split())[:60] or "(no prompt yet)"
                out.append({"id": sid, "label": label, "turns": n, "last": last or ""})
        finally:
            c.close()
        if not any(x["id"] == self.chat_session_id for x in out):
            out.insert(0, {"id": self.chat_session_id, "label": "(this chat, empty)", "turns": 0, "last": ""})
        return out

    def switch_session(self, session_id):
        """Make session_id the current chat: remember it for the project, reload its turns from the store and
        replay them, refresh the counters. Refused while a turn runs. Returns True on a switch."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        if self._turn_running():
            global_logs.append("System Log", "[CHAT] switch refused: a turn is running")
            return False
        self.chat_session_id = str(session_id)
        try:
            _store.ensure_session(self.chat_session_id)
        except Exception as _e:
            global_logs.append("System Log", f"[CHAT] ensure_session failed: {_e}")
        try:
            self.window.app_config.settings["chat_session_id"] = self.chat_session_id
            self.window.app_config.save()
        except Exception:
            pass
        self.chat_history = _store.load_active_context(self.chat_session_id) or []
        self._server_exact_tokens = None
        try:
            self.window.chat_panel.web_view.page().runJavaScript("if(window.clearChat) clearChat();")
            type(self)._REPLAY_INVOCATIONS = max(0, type(self)._REPLAY_INVOCATIONS - 1)
        except Exception:
            pass
        for refresh in (self._replay_chat_into_view, lambda: self._refresh_token_counter(use_server_exact=False),
                        self.refresh_active_files, self.refresh_token_inspector):
            try:
                refresh()
            except Exception:
                pass
        global_logs.append("System Log", f"[CHAT] chat is now {self.chat_session_id} ({len(self.chat_history)} turns)")
        self.spine_changed.emit(self.chat_session_id)
        return True

    def _load_persisted_chat(self):
        try:
            from agentkern import session_store as _store
            return _store.load_turns(self.chat_session_id)
        except Exception as _e:
            try:
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("System Log", f"[CHAT] load failed: {_e}")
            except Exception:
                pass
            return []

    # --- patch157: mid-session rename notice --------------------------
    def _current_agent_name(self):
        """One reader, mirrors _build_system (ai_client.py:64)."""
        try:
            from agentkern.config import project_data_dir, resolve_agent_name
            from pathlib import Path as _P
            proot = self._project_root()
            return resolve_agent_name(project_data_dir(_P(proot))) if proot else None
        except Exception:
            return None

    def _maybe_emit_rename_notice(self):
        """Live appendSystem line when agent.json's name changed since the
        last turn. First resolution this session is not a rename. Never
        raises into send."""
        from craftwerk.ui_qt.shared import global_logs
        try:
            new = self._current_agent_name()
            old = self._last_agent_name
            if not new or new == old:
                if new:
                    self._last_agent_name = new
                return
            self._last_agent_name = new
            if old is None:
                return  # first resolution, not a rename
            import json as _j
            notice = "From now on your name is " + new + "."
            self.window.chat_panel.web_view.page().runJavaScript(
                f"appendSystem({_j.dumps(notice)});")
            global_logs.append("System Log", f"[RENAME] {old} -> {new}")
        except Exception as _e:
            global_logs.append("System Log", f"[RENAME] notice failed: {_e}")

    # --- patch49: per-load channel registration -----------------------
    def _arm_channel(self):
        """Attach the QWebChannel on every chat-page load, independent of
        replay. Wired once; survives web_view.reload(). Idempotent."""
        try:
            panel = getattr(self.window, "chat_panel", None)
            if panel is None:
                return
            wv = getattr(panel, "web_view", None)
            if wv is None:
                return
            from craftwerk.ui_qt.shared import global_logs

            def _register(ok=True):
                try:
                    self._register_web_channel(wv.page())
                except Exception as _e:
                    global_logs.append("System Log",
                        f"[CHAT] channel register failed: {_e}")

            try:
                wv.loadFinished.connect(_register)
            except Exception:
                pass
            # Immediate attempt in case loadFinished already fired before
            # we connected (page may already be live).
            from PySide6.QtCore import QTimer as _QTimer
            _QTimer.singleShot(0, _register)
            _QTimer.singleShot(400, _register)
        except Exception:
            pass

    # --- patch29b:replay ---
    def _arm_chat_replay(self):
        """Wire a one-shot replay to the chat panel's loadFinished. Called
        after the window finishes building (via singleShot), so chat_panel
        exists by now."""
        try:
            panel = getattr(self.window, "chat_panel", None)
            if panel is None or not getattr(self, "chat_history", None):
                return
            wv = getattr(panel, "web_view", None)
            if wv is None:
                return
            # patch30a: register the JS->Python bridge for the hover menu.
            try:
                page = wv.page()
                from craftwerk.ui_qt.components.chat import ChatPage as _ChatPage
                if isinstance(page, _ChatPage):
                    _ChatPage.turn_action_cb = self._on_turn_action
                # patch49: channel registration moved to _arm_channel so it
                # runs on every load, not only when there is history to
                # replay. (This block intentionally left as the hover-menu
                # registration only.)
            except Exception:
                pass

            def _do_replay(ok=True):
                if getattr(self, "_replay_done", False):
                    return
                self._replay_done = True
                try:
                    self._replay_chat_into_view()
                    try:  # patch542: re-grey evicted containers store-resolved
                        from agentkern import store_files as _sf542
                        for _eid542, _stub542 in _sf542.evicted_stubs(self.chat_session_id):
                            self._push_evicted_to_view([_eid542], _stub542)
                    except Exception as _ge:
                        from craftwerk.ui_qt.shared import global_logs as _gl542
                        _gl542.append("System Log", "[REPLAY] re-grey failed: %s" % _ge)
                except Exception as _e:
                    from craftwerk.ui_qt.shared import global_logs
                    global_logs.append("System Log", f"[CHAT] replay failed: {_e}")

            # If the page is already loaded we can replay now; also connect
            # loadFinished in case it loads (or reloads) later.
            try:
                wv.loadFinished.connect(_do_replay)
            except Exception:
                pass
            # patch48: re-attach the QWebChannel on EVERY load so the
            # compaction bar's bridge survives web_view.reload()
            # (clear-chat path). Idempotent: reuses the same bridge.
            def _reregister(ok=True):
                try:
                    p = wv.page()
                    self._register_web_channel(p)
                except Exception as _e:
                    from craftwerk.ui_qt.shared import global_logs
                    global_logs.append("System Log",
                        f"[CHAT] reregister web channel failed: {_e}")
            try:
                wv.loadFinished.connect(_reregister)
            except Exception:
                pass
            # Best-effort immediate attempt shortly after arming, in case
            # loadFinished already fired before we connected.
            from PySide6.QtCore import QTimer as _QTimer
            _QTimer.singleShot(600, _do_replay)
        except Exception:
            pass

    def _chat_history_to_js(self):
        # patch310/D2b: pure builder lives in chat_replay_manager; this is
        # a thin wrapper over self.chat_history. _messages_to_js still swaps
        # self.chat_history then calls this — unchanged.
        from craftwerk.ui_qt.chat_replay_manager import chat_history_to_js
        return chat_history_to_js(self.chat_history)
    _REPLAY_INVOCATIONS = 0
    _MAX_REPLAYS = 5

    def _replay_chat_into_view(self):
        # patch54a-fix-guarded: hard cap on replay invocations. If replay is
        # being re-entered (loadFinished/replay loop), this stops the GPU flood
        # and logs the count + a short stack so the loop is visible instead of
        # white-screening.
        from craftwerk.ui_qt.shared import global_logs
        type(self)._REPLAY_INVOCATIONS += 1
        n = type(self)._REPLAY_INVOCATIONS
        if n > type(self)._MAX_REPLAYS:
            import traceback
            global_logs.append("System Log",
                f"[CHAT] REPLAY GUARD tripped (#{n}) — aborting replay to "
                f"avoid render flood. Stack:\n"
                + "".join(traceback.format_stack(limit=6)))
            return
        from agentkern import debug as _dbg210a
        _dbg210a.log("render", f"replay invocation #{n}")
        panel = getattr(self.window, "chat_panel", None)
        if panel is None:
            return
        page = panel.web_view.page()
        # patch219: render hidden turns greyed IN-PLACE (overlay-not-destroy
        # §0). Pull the hidden-aware list (active+hidden, seq-merged) for the
        # RENDER only; self.chat_history stays active-only so token/context
        # paths never see hidden. Reuse the existing chat_history-swap pattern
        # so _chat_history_to_js logic isn't duplicated.
        from agentkern import session_store as _store219
        try:
            _render_msgs, _hidden_ids = _store219.load_active_context(
                self.chat_session_id, include_hidden=True)
        except Exception:
            _render_msgs, _hidden_ids = (self.chat_history or []), set()
        # patch285: BOUND the replay render. Unbounded replay rebuilt ALL history
        # into #chat (113 turns -> ~21k live DOM nodes) -> the renderer churned on
        # every reflow -> the periodic UI freeze (invisible to Python timer probes;
        # the cost is in the WebEngine process). Render only the last N raw turns;
        # KEEP every compaction/summary entry (cheap, and slicing across one
        # corrupts the pyramid). Older raw turns stay in the store, fully intact —
        # viewable via fold-expand or restart. One appendSystem marker notes the cut.
        # The JS render path is UNCHANGED — it just receives a shorter list.
        _N285 = 25
        _full = _render_msgs or []
        _raw_idx = [i for i, _m in enumerate(_full)
                    if getattr(_m, "role", "") in ("user", "assistant", "tool_result")]
        _omitted = 0
        if len(_raw_idx) > _N285:
            _keep_from = _raw_idx[-_N285]
            # count omitted USER turns for the marker (one per conversation turn)
            _omitted = sum(1 for i in _raw_idx[:-_N285]
                           if getattr(_full[i], "role", "") == "user")
            # keep everything from the cut point on, PLUS any compaction entries
            # before it (they carry the folded history's summary).
            _bounded = [_m for i, _m in enumerate(_full)
                        if i >= _keep_from or getattr(_m, "role", "") == "compaction"]
        else:
            _bounded = _full
        _saved_ch = self.chat_history
        try:
            self.chat_history = _bounded
            calls = self._chat_history_to_js()
            # 952b/953: paint distilled tombstones at the TOP (replay-only)
            try:
                from agentkern.store_compaction import distilled_tombstones
                import json as _j952
                _tcalls = []
                for tb in sorted(distilled_tombstones(self.chat_session_id),
                                 key=lambda x: (x.get("from") or 0)):
                    _tcalls.append("if(window.startCompaction) startCompaction(0, "
                                   + str(int(tb.get("level") or 1)) + ");")
                    _fc1040 = 0
                    try:  # 1040: real count from the covers range (was literal 0)
                        if tb.get("from") is not None and tb.get("to") is not None:
                            from agentkern.store_db import connect as _c1040
                            _cn = _c1040()
                            try:
                                _fc1040 = _cn.execute(
                                    "SELECT COUNT(*) FROM chat_turns ct "
                                    "JOIN events e ON e.id=ct.event_id "
                                    "WHERE e.seq BETWEEN ? AND ? AND e.session_id=?",
                                    (int(tb["from"]), int(tb["to"]),
                                     self.chat_session_id)).fetchone()[0]
                            finally:
                                _cn.close()
                    except Exception as _e1040:
                        from craftwerk.ui_qt.shared import global_logs as _gl1040
                        _gl1040.append("System Log", f"[DISTILL] tombstone count failed: {_e1040}")
                    _tcalls.append("if(window.endCompaction) endCompaction("
                                   + _j952.dumps({
                                         "summary": tb.get("body") or "",
                                         "folded_count": int(_fc1040),
                                         "covers_from_seq": tb.get("from"),
                                         "covers_to_seq": tb.get("to"),
                                         "level": int(tb.get("level") or 1),
                                         "distilled": True,
                                         "digest_title": tb.get("title") or "",
                                     }) + ");")
                calls = _tcalls + calls
            except Exception as _e952:
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("System Log", f"[DISTILL] tombstone paint failed: {_e952}")
        finally:
            self.chat_history = _saved_ch
        if _omitted > 0:
            import json as _j285
            _marker = _j285.dumps(
                "<span style='color:" + theme.FG_MUTE + "'>\u2014 %d earlier turn(s) not "
                "rendered (in store; restart or expand to view) \u2014</span>"
                % _omitted)
            calls = [f"appendSystem({_marker});"] + calls
        for _hid in _hidden_ids:
            import json as _json219
            calls.append(f"if(window._greyTurn) _greyTurn({_json219.dumps(_hid)});")
        if not calls:
            return
        from agentkern import debug as _dbg210b
        _dbg210b.log("render", f"replay emitting {len(calls)} JS call(s)")
        # patch851: gate on render-fns being live. loadFinished can fire before
        # chat_render.js assigns window.appendUser (end of init) -> blind emit
        # no-ops -> blank chat until restart. Poll, retry bounded, then emit.
        _payload851 = ";".join(calls)
        def _emit851(_tries=0):
            def _cb(ready):
                if ready:
                    page.runJavaScript(_payload851)
                elif _tries < 24:
                    from PySide6.QtCore import QTimer as _QT851
                    _QT851.singleShot(100, lambda: _emit851(_tries + 1))
                else:
                    from craftwerk.ui_qt.shared import global_logs as _gl851
                    _gl851.append("System Log",
                        "[CHAT] replay render-fns never ready; emitting blind")
                    page.runJavaScript(_payload851)
            page.runJavaScript("typeof window.appendUser === 'function'", _cb)
        _emit851()
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log",
                           f"[CHAT] Restored {len([c for c in calls if c.startswith('appendUser')])} "
                           "user turn(s) into view.")
        # patch56: count [system prompt + restored turns] so the bottom
        # token counter shows the real context size from launch, not 0.
        try:
            self._server_exact_tokens = None
            _tot = self._refresh_token_counter(use_server_exact=False)
            _tot = _tot if _tot is not None else 0  # patch305: counter is async now
            global_logs.append("System Log",
                f"[CHAT] startup context ~{int(_tot)} tokens (estimate; "
                f"reconciles to server-exact after first turn).")
            # patch124: push a compaction status now so the
            # 'compact now' button has a correct enabled-state from
            # launch (not only after the first runtime status event).
            try:
                self._push_idle_compaction_status(int(_tot))
            except Exception:
                pass
        except Exception as _e56:
            global_logs.append("System Log",
                f"[CHAT] startup token count failed: {_e56}")

    # patch30a: hover-menu actions ----------------------------------------
    def _on_turn_action(self, verb, turn_id):
        """Called from ChatPage when the user picks Hide/Delete in the chat
        bubble menu. 'hide' -> status hidden (reloadable), 'drop' -> dropped.
        Both remove the turn from context; the raw turn stays on the spine."""
        from craftwerk.ui_qt.shared import global_logs
        # patch220: 'show' restores (status=active); was mis-mapping to dropped.
        # 1133: delete verb (L3 carve-out): hard-delete the WHOLE turn group.
        # Eligibility-gated in store_cleanup; refusal surfaced verbatim.
        if verb == "delete":
            try:
                from PySide6.QtWidgets import QMessageBox as _QMB1133
                _btn = _QMB1133.question(
                    self.window, "Delete turn",
                    "Permanently destroy this turn's stored content\n"
                    "(the whole exchange: prompt + replies + tool results).\n\n"
                    "Not undoable. Refused if a summary or snapshot\n"
                    "still references it. (SSD note: not secure-erase.)",
                    _QMB1133.StandardButton.Yes | _QMB1133.StandardButton.No,
                    _QMB1133.StandardButton.No)
                if _btn != _QMB1133.StandardButton.Yes:
                    global_logs.append("System Log", "[DELETE] cancelled.")
                    return
                from agentkern.store_cleanup import delete_turns_with_log as _del1133
                _n, _why = _del1133(turn_id, self.chat_session_id,
                                    "user: compromising content (bubble menu)")
                if _why:
                    global_logs.append("System Log", f"[DELETE] refused: {_why}")
                    return
                global_logs.append("System Log",
                    f"[DELETE] turn {turn_id[:8]} destroyed ({_n} rows).")
                from agentkern import session_store as _st1133
                self.chat_history = _st1133.load_active_context(self.chat_session_id) or []
                if getattr(self, "service", None) is not None:
                    self.service.messages = list(self.chat_history)
                self._refresh_token_counter(use_server_exact=False)
                self.refresh_token_inspector()
                self._replay_done = False
                self._replay_chat_into_view()
            except Exception as _e1133:
                global_logs.append("System Log", f"[DELETE] failed: {_e1133}")
            return
        # 1132: redact verb (s0.2 carve-out): the payload is the SECRET, not a
        # turn_id. Confirm-gated; sha1-8 only ever logged (scrub's contract).
        if verb == "redact":
            try:
                import hashlib as _h1132
                from PySide6.QtWidgets import QMessageBox as _QMB1132
                _tag = _h1132.sha1(turn_id.encode("utf-8", "replace")).hexdigest()[:8]
                _btn = _QMB1132.question(
                    self.window, "Redact secret",
                    "Hard-delete every stored occurrence of this secret\n"
                    f"(tag [REDACTED:{_tag}]) and insert redacted copies?\n\n"
                    "This is the ONE destructive operation - not undoable.\n"
                    "(SSD note: not a secure-erase.)",
                    _QMB1132.StandardButton.Yes | _QMB1132.StandardButton.No,
                    _QMB1132.StandardButton.No)
                if _btn != _QMB1132.StandardButton.Yes:
                    global_logs.append("System Log", "[REDACT] cancelled.")
                    return
                from agentkern.store_cleanup import scrub_secret as _scrub1132
                _res = _scrub1132(turn_id, self.chat_session_id)
                _ns, _nk = len(_res.get("scrubbed", [])), len(_res.get("skipped", []))
                global_logs.append("System Log",
                    f"[REDACT:{_tag}] {_ns} turn(s) scrubbed, {_nk} skipped.")
                if _ns:
                    from agentkern import session_store as _st1132
                    self.chat_history = _st1132.load_active_context(self.chat_session_id) or []
                    if getattr(self, "service", None) is not None:
                        self.service.messages = list(self.chat_history)
                    self._refresh_token_counter(use_server_exact=False)
                    self.refresh_token_inspector()
                    self._replay_done = False           # re-arm the latch (1234/1461 pattern)
                    self._replay_chat_into_view()       # store-resolved re-render (bounded-DOM)
            except Exception as _e1132:
                global_logs.append("System Log", f"[REDACT] failed: {_e1132}")
            return
        status = {"hide": "dropped", "show": "active"}.get(verb, "dropped")
        try:
            from agentkern import session_store as _store
            import json as _json220
            # patch218: hide the WHOLE turn; rebuild chat_history (active-only)
            # so context/tokens match disk. patch220: also grey/ungrey EVERY
            # bubble of the turn live via the affected-id list, so the live DOM
            # matches reload (clicked-id-only left the prompt visible).
            n, _aff = _store.set_turn_status_range(
                turn_id, status, self.chat_session_id)
            self.chat_history = _store.load_active_context(self.chat_session_id) or []
            # patch784: re-sync the service list the counter reads FIRST
            # (2260) — else it tokenizes the stale list incl. the dropped turn.
            if getattr(self, "service", None) is not None:
                self.service.messages = list(self.chat_history)
            # patch224: hide/restore changes active context — re-sum
            # (server-exact predates the edit, so estimate).
            self._refresh_token_counter(use_server_exact=False)
            self.refresh_token_inspector()  # patch495: hide/show feeds the inspector too
            try:
                _fn = "_ungreyTurn" if status == "active" else "_greyTurn"
                _js = ";".join(
                    f"if(window.{_fn}) {_fn}({_json220.dumps(_id)})" for _id in _aff)
                if status == "dropped":
                    _js = ";".join(
                        f"(function(el){{if(el)el.remove();}})("
                        f"document.querySelector('[data-turn-id=\\'+CSS.escape("
                        f"{_json220.dumps(_id)})+\\']'))" for _id in _aff)
                if _js:
                    self.window.chat_panel.web_view.page().runJavaScript(_js)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[CHAT] turn {turn_id[:8]} -> {status} (1 turn, {n} rows).")
        except Exception as _e:
            global_logs.append("System Log",
                f"[CHAT] set status failed: {_e}")

    # patch41b: QWebChannel bridge ---------------------------------------
    def _register_web_channel(self, page):
        # Attach a QWebChannel carrying a bridge QObject to the chat page.
        # Idempotent: re-registration on reload reuses the same bridge.
        from PySide6.QtWebChannel import QWebChannel
        from craftwerk.ui_qt.shared import global_logs
        _fresh_bridge = getattr(self, "_web_bridge", None) is None
        if getattr(self, "_web_bridge", None) is None:
            self._web_bridge = _CompactionBridge(self)
        if getattr(self, "_web_channel", None) is None:
            self._web_channel = QWebChannel()
            self._web_channel.registerObject("craftwerk", self._web_bridge)
        page.setWebChannel(self._web_channel)
        from agentkern import debug as _dbg
        _dbg.log("bridge", f"web channel attached (fresh_bridge={_fresh_bridge}, page={id(page)}).")

    def expand_folded_range(self, from_seq, to_seq, bar_id):
        # Called from JS (via the bridge) when the user expands a compaction
        # bar. Reads the folded raw turns for the seq range and renders them
        # into the bar's expand area using the SAME JS hooks the live/replay
        # paths use. Pure read - zero context tokens (section 3.2).
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log",
            f"[CHAT] expand_folded_range slot ENTERED "
            f"(from={from_seq}, to={to_seq}, bar={bar_id}).")
        try:
            from agentkern import session_store as _store
            msgs = _store.load_folded_range(
                self.chat_session_id, from_seq, to_seq)
            global_logs.append("System Log",
                f"[CHAT] load_folded_range returned {len(msgs)} turns.")
        except Exception as _e:
            global_logs.append("System Log",
                f"[CHAT] load_folded_range failed: {_e}")
            msgs = []
        calls = self._messages_to_js(msgs)
        from craftwerk.ui_qt.shared import global_logs as _gl87
        _gl87.append("System Log",
            f"[CHAT] expand-trace: msgs={len(msgs)} render_calls={len(calls)} "
            f"bar={bar_id} (from={from_seq} to={to_seq}).")
        page = self.window.chat_panel.web_view.page()
        import json as _json
        try:
            page.runJavaScript(
                f'if(window.foldedExpandBegin) window.foldedExpandBegin({_json.dumps(bar_id)});')
            if calls:
                page.runJavaScript(";".join(calls))
            page.runJavaScript(
                f'if(window.foldedExpandEnd) window.foldedExpandEnd({_json.dumps(bar_id)}, {len(msgs)});')
        except Exception as _e:
            global_logs.append("System Log",
                f"[CHAT] folded expand render failed: {_e}")

    @staticmethod
    def _fold_preview_text(msgs, limit=6, width=140):
        """r-057: a bar's hover text - the first folded turns, one line each, and how many more."""
        lines = []
        for m in msgs[:limit]:
            text = " ".join(str(getattr(m, "content", "") or "").split())
            if not text and getattr(m, "tool_calls", None):
                text = "calls " + ", ".join(getattr(tc, "name", "?") for tc in m.tool_calls)
            lines.append(f"{getattr(m, 'role', '?')}: {text[:width]}")
        if len(msgs) > limit:
            lines.append(f"... and {len(msgs) - limit} more turns")
        return "\n".join(lines) or "(no folded turns)"

    def preview_folded_range(self, from_seq, to_seq, bar_id):
        """r-057: read a bar's folded turns once, on hover, and set them as its header tooltip. Returns the text."""
        import json as _json
        from agentkern import session_store as _store
        text = self._fold_preview_text(_store.load_folded_range(self.chat_session_id, from_seq, to_seq))
        try:
            self.window.chat_panel.web_view.page().runJavaScript(
                f"if(window.setFoldPreview) setFoldPreview({_json.dumps(bar_id)}, {_json.dumps(text)});")
        except Exception:
            pass
        return text

    def restore_evicted_tool(self, tool_call_id):
        """r-053: put one evicted tool result back into the context from its badge, un-grey its container, and
        reload the context. Returns the rows restored, 0 when the container holds no evicted result."""
        import json as _j
        from agentkern import session_store as _store
        c = _store.connect()
        try:
            rows = c.execute(
                "SELECT t.event_id, t.tool_calls_json FROM chat_turns t JOIN events e ON e.id = t.event_id "
                "WHERE e.session_id = ? AND t.role = 'tool_result' AND COALESCE(t.in_context, 1) = 2",
                (self.chat_session_id,)).fetchall()
        finally:
            c.close()
        targets = []
        for eid, payload in rows:
            try:
                tcid = _j.loads(payload or "{}").get("tool_call_id")
            except ValueError:
                tcid = None
            if tcid == tool_call_id:
                targets.append(eid)
        if not targets:
            global_logs.append("System Log", f"[EVICT] badge restore: nothing evicted under {tool_call_id}")
            return 0
        n = _store.restore_evicted(targets, self.chat_session_id)
        self._push_restored_to_view(targets)
        self.chat_history = _store.load_active_context(self.chat_session_id) or []
        for refresh in (lambda: self._refresh_token_counter(use_server_exact=False), self.refresh_active_files,
                        self.refresh_token_inspector):
            try:
                refresh()
            except Exception:
                pass
        global_logs.append("System Log", f"[EVICT] badge restore: {n} result(s) back in context ({tool_call_id})")
        return n

    def undo_compaction(self, from_seq, to_seq, bar_id=""):
        """r-058: undo the fold covering [from_seq, to_seq] - its turns return to the context, its summary leaves -
        then reload the chat from the store and replay it. Returns the engine's result, {} when nothing matched."""
        from agentkern import store_compaction as _sc
        from agentkern import session_store as _store
        res = _sc.undo_fold(self.chat_session_id, int(from_seq), int(to_seq))
        if not res:
            global_logs.append("System Log", f"[CHAT] undo compaction: no standing fold covers seq {from_seq}-{to_seq}")
            return res
        global_logs.append("System Log", f"[CHAT] compaction undone: {res['turns']} turn(s) back in context, "
                                         f"{res['summaries']} earlier summary(ies) restored (seq {from_seq}-{to_seq})")
        self.chat_history = _store.load_active_context(self.chat_session_id) or []
        try:
            self.window.chat_panel.web_view.page().runJavaScript("if(window.clearChat) clearChat();")
            type(self)._REPLAY_INVOCATIONS = max(0, type(self)._REPLAY_INVOCATIONS - 1)
        except Exception:
            pass
        for refresh in (self._replay_chat_into_view, lambda: self._refresh_token_counter(use_server_exact=False),
                        self.refresh_active_files, self.refresh_token_inspector):
            try:
                refresh()
            except Exception:
                pass
        return res

    def _messages_to_js(self, messages):
        # Render an arbitrary message list to JS hook calls by reusing the
        # replay builder. Temporarily swaps chat_history so the existing
        # _chat_history_to_js logic (thinking/tool containers) is reused
        # verbatim - no second renderer to drift.
        _saved = getattr(self, "chat_history", [])
        try:
            self.chat_history = messages
            return self._chat_history_to_js()
        finally:
            self.chat_history = _saved

    def export_compaction(self, bar_id, dest, from_seq=None, to_seq=None, summary=""):
        # patch51: build the export from the STORE (summary + folded raw turns),
        # never from the bar's rendered innerText (just the header when
        # collapsed). dest='disk' writes a timestamped markdown file under the
        # project .agentkern/logs; dest='editor' opens it in the workspace
        # editor (real API resolved by patch 52), else falls back to disk.
        from craftwerk.ui_qt.shared import global_logs
        from pathlib import Path
        from datetime import datetime
        global_logs.append("System Log",
            f"[CHAT] export_compaction slot ENTERED "
            f"(bar={bar_id}, dest={dest}, from={from_seq}, to={to_seq}).")
        # JS sends -1 for an open/None bound; normalize back to None.
        if from_seq is not None and int(from_seq) < 0:
            from_seq = None
        if to_seq is not None and int(to_seq) < 0:
            to_seq = None
        text = self._build_compaction_export(from_seq, to_seq, summary)
        if dest == 'editor':
            if self._open_in_editor(text):
                global_logs.append("System Log",
                    "[CHAT] compaction exported to editor.")
                return
            global_logs.append("System Log",
                "[CHAT] no editor API found; falling back to disk.")
            # fall through to disk
        root = getattr(self.window, "project_context", None)
        base = getattr(root, "project_root", None) if root else None
        from agentkern.config import project_data_dir
        log_dir = (project_data_dir(Path(base)) / 'logs') if base \
            else (Path.home() / '.config' / 'craftwerk' / 'logs')
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            out = log_dir / ('compaction_' + ts + '.md')
            out.write_text(text, encoding='utf-8')
            global_logs.append("System Log",
                f"[CHAT] compaction exported to {out} ({len(text)} chars)")
        except Exception as _e:
            global_logs.append("System Log",
                f"[CHAT] compaction export failed: {_e}")

    def _build_compaction_export(self, from_seq, to_seq, summary):
        # Assemble a markdown transcript: the summary, then the folded raw turns
        # read straight from the store. Pure read; never raises into the UI.
        from agentkern.compaction import serialize_conversation
        lines = ["# Compaction export", ""]
        if from_seq is not None and to_seq is not None:
            lines.append(f"Covered seq range: {from_seq}\u2013{to_seq}")
            lines.append("")
        lines.append("## Summary")
        lines.append("")
        lines.append((summary or "").strip() or "(no summary)")
        lines.append("")
        msgs = []
        try:
            from agentkern import session_store as _store
            msgs = _store.load_folded_range(
                self.chat_session_id, from_seq, to_seq)
        except Exception:
            msgs = []
        lines.append(f"## Folded raw turns ({len(msgs)})")
        lines.append("")
        if msgs:
            try:
                lines.append(serialize_conversation(msgs))
            except Exception:
                for m in msgs:
                    role = getattr(m, "role", "?")
                    body = getattr(m, "content", "") or getattr(m, "summary", "") or ""
                    lines.append(f"[{role}]: {body}")
        else:
            lines.append("(no folded turns in range)")
        return chr(10).join(lines)

    def _open_in_editor(self, text):
        # patch51 stub: real editor API wired by patch 52 once confirmed. Probe
        # the previously-guessed names; returns True only on a real success.
        ws = getattr(self.window, "workspace_panel", None)
        for meth in ('open_untitled', 'open_buffer', 'new_buffer'):
            fn = getattr(ws, meth, None) if ws else None
            if callable(fn):
                try:
                    fn(text)
                    return True
                except Exception:
                    pass
        return False

    def set_turn_pinned(self, turn_id, on):  # 1062a
        try:
            from agentkern.store_files import set_pinned
            set_pinned([str(turn_id)], self.chat_session_id, pinned=bool(on))
            js = "window.applyPinnedState && window.applyPinnedState(%s, %s);" % (
                __import__('json').dumps(str(turn_id)), 'true' if on else 'false')
            self.window.chat_panel.web_view.page().runJavaScript(js)  # 1062c
        except Exception:
            import traceback; traceback.print_exc()

    def thinking_debug_label(self):
        """One line naming the thinking state a send uses: on or off, history stripped or sent, block overrides."""
        s = self.window.app_config.settings
        dropped = len(getattr(self, "_dropped_thinking_ids", ()) or ())
        kept = len(getattr(self, "_kept_thinking_ids", ()) or ())
        return "think %s · history %s · %d dropped · %d kept" % (
            "on" if s.get("enable_thinking", True) else "off",
            "stripped" if s.get("strip_thinking_from_history", STRIP_THINKING_DEFAULT) else "sent",
            dropped, kept)

    def refresh_thinking_label(self):
        """Show the thinking line in the agent titlebar while the thinking debug channel is on; hide it otherwise."""
        lbl = getattr(self.window, "thinking_lbl", None)
        if lbl is None:
            return
        from agentkern import debug as _dbg
        on = _dbg.is_enabled(CH_THINKING)
        lbl.setVisible(on)
        if on:
            lbl.setText(self.thinking_debug_label())

    def set_thinking_kept(self, ids_json):  # 1065
        import json as _j
        try:
            ids = set(_j.loads(ids_json or '[]'))
        except Exception:
            ids = set()
        _prev1072k = set(getattr(self, "_kept_thinking_ids", ()) or ())
        self._kept_thinking_ids = ids
        try:  # 1072, 1073c: persist deltas in ONE connection
            from agentkern.session_store import set_thinking_states_bulk
            _st = {t: 1 for t in ids - _prev1072k}
            _st.update({t: None for t in _prev1072k - ids
                        if t not in getattr(self, "_dropped_thinking_ids", set())})
            set_thinking_states_bulk(_st)
        except Exception:
            import logging; logging.exception("1072 persist kept failed")
        if self.service is not None:
            try:
                self.service.options['kept_thinking_ids'] = set(ids)
            except Exception:
                import traceback; traceback.print_exc()

        self._debounced_counter_refresh()  # 1073b
        self.refresh_thinking_label()
    def set_thinking_dropped(self, ids_json):  # 1059
        import json as _j
        try:
            ids = set(_j.loads(ids_json or '[]'))
        except Exception:
            ids = set()
        _prev1072 = set(getattr(self, "_dropped_thinking_ids", ()) or ())
        self._dropped_thinking_ids = ids
        try:  # 1072, 1073c: persist deltas in ONE connection
            from agentkern.session_store import set_thinking_states_bulk
            _st = {t: 0 for t in ids - _prev1072}
            _st.update({t: None for t in _prev1072 - ids
                        if t not in getattr(self, "_kept_thinking_ids", set())})
            set_thinking_states_bulk(_st)
        except Exception:
            import logging; logging.exception("1072 persist dropped failed")
        if self.service is not None:
            try:
                self.service.options['dropped_thinking_ids'] = set(ids)
            except Exception:
                import traceback; traceback.print_exc()

        self._debounced_counter_refresh()  # 1073b
        self.refresh_thinking_label()
    def set_compaction_suspended(self, on):
        self._compaction_suspended = bool(on)
        try:
            if getattr(self, "service", None) and getattr(self.service, "messages", None) is not None:
                self.service.options["compaction_suspended"] = bool(on)
        except Exception:
            pass
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log", f"[COMPACT] suspend={bool(on)}")

    def set_skip_next_compaction(self, on):
        self._skip_next_compaction = bool(on)
        try:
            if getattr(self, "service", None) and getattr(self.service, "messages", None) is not None:
                self.service.options["skip_next_compaction"] = bool(on)
        except Exception:
            pass
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log", f"[COMPACT] skip_next={bool(on)}")

    def compact_now(self):
        from craftwerk.ui_qt.shared import global_logs
        running = bool(getattr(self, "agent_thread", None)) and self.agent_thread.isRunning()
        if running and getattr(self, "service", None):
            try:
                self.service.options["force_compact_now"] = True
            except Exception:
                pass
            global_logs.append("System Log", "[COMPACT] compact-now queued for next pre-call check.")
            return
        if getattr(self, "_idle_compaction_thread", None) is not None \
                and self._idle_compaction_thread.isRunning():
            global_logs.append("System Log", "[COMPACT] manual compaction already running.")
            return
        try:
            mc = self._resolve_model_config()
            s = self.window.app_config.settings
            opts = {"keep_head_turns": s.get("keep_head_turns", 2)}
            _keep = int(s.get("manual_compact_keep_tokens", 8000) or 8000)
            self.window.chat_panel.set_running(True)
            self._idle_compaction_thread = _IdleCompactionThread(
                list(self.chat_history or []), mc, opts, self.chat_session_id,
                keep_recent_tokens=_keep)
            self._idle_compaction_thread.event_emitted.connect(self.handle_agent_event)
            self._idle_compaction_thread.replaced.connect(self._on_idle_compaction_replaced)
            self._idle_compaction_thread.done.connect(self._on_idle_compaction_done)
            self._idle_compaction_thread.start()
            global_logs.append("System Log", "[COMPACT] manual compaction (idle) started.")
        except Exception as _e:
            self.window.chat_panel.set_running(False)
            global_logs.append("System Log", f"[COMPACT] manual compaction failed: {_e}")

    def _on_idle_compaction_replaced(self, msgs):
        self.chat_history = msgs

    def _on_idle_compaction_done(self, info):
        from craftwerk.ui_qt.shared import global_logs
        self.window.chat_panel.set_running(False)
        try:
            folded = info.get("folded_count", 0)
            if info.get("error"):  # patch827: server-down; 826 shows the reason
                pass
            elif not folded:
                global_logs.append("System Log",
                    "[COMPACT] manual compaction: nothing to fold.")
            else:
                cf = info.get("covers_from_seq")
                ct = info.get("covers_to_seq")
                stoks = info.get("summary_tokens")
                rng = f" seq {cf}-{ct}" if cf is not None and ct is not None else ""
                global_logs.append("System Log",
                    f"[COMPACT] manual compaction done: folded {folded} turns{rng}, "
                    f"summary ~{stoks} tok.")
        except Exception:
            global_logs.append("System Log", "[COMPACT] manual compaction done.")
        try:
            # patch123: the run is over; self.service holds the PRE-fold
            # message list. Null it so _refresh_token_counter reads the
            # folded chat_history (authoritative after a manual fold),
            # not the stale service.messages. Next send_message rebuilds it.
            self.service = None
            # patch97: route through the ONE consolidated counter (messages +
            # system/skills). The old private sum omitted the ~5k system cost
            # and overwrote the correct total on every compact-now (10k -> 4k).
            self._refresh_token_counter(use_server_exact=False)
            try:
                self.refresh_token_inspector()  # patch496
            except Exception:
                pass
            # patch234: detach folded turns from the DOM (OOM fix). Remove
            # exactly the in_context=0 turn nodes by store-resolved id —
            # idempotent, self-limiting; bars/survivors are never in the set.
            try:
                import json as _json234
                from agentkern import session_store as _store234
                _ids = _store234.folded_turn_dom_ids(self.chat_session_id)
                _rm = list(_ids.get('event_ids', [])) + list(_ids.get('tool_call_ids', []))
                if _rm:
                    _page = self.window.chat_panel.web_view.page()
                    _page.runJavaScript(
                        'if(window.pruneFoldedTurns) pruneFoldedTurns('
                        + _json234.dumps(_rm) + ');')
            except Exception as _e234:
                global_logs.append('System Log',
                    f'[COMPACT] prune-folded push failed: {_e234}')
        except Exception:
            pass

    def distill_selected(self, ranges_json):
        """949: resolve checked bars' seq ranges (any level) to summary
        event_ids, distill via _DistillThread -> documents kind='distillate'."""
        from craftwerk.ui_qt.shared import global_logs
        import json as _json
        try:
            if getattr(self, "_distill_thread", None) is not None \
                    and self._distill_thread.isRunning():
                global_logs.append("System Log",
                    "[DISTILL] already running; ignored.")
                return
            pairs = _json.loads(ranges_json or "[]")
            from agentkern import store_db as _db
            ids = []
            c = _db.connect()
            try:
                for p in pairs:
                    # 949c: exact match first, else overlap (replayed
                    # bars can carry ranges the standing rows re-covered)
                    row = c.execute(
                        "SELECT s.event_id FROM summaries s "
                        "JOIN events e ON e.id = s.event_id "
                        "WHERE e.session_id=? AND COALESCE(s.in_context,1) IN (0,1) "
                        "AND s.covers_from_seq=? AND s.covers_to_seq=? "
                        "LIMIT 1",
                        (self.chat_session_id, p[0], p[1])).fetchone()
                    if not row:
                        row = c.execute(
                            "SELECT s.event_id FROM summaries s "
                            "JOIN events e ON e.id = s.event_id "
                            "WHERE e.session_id=? AND COALESCE(s.in_context,1) IN (0,1) "
                            "AND s.covers_from_seq<=? AND s.covers_to_seq>=? "
                            "ORDER BY (s.covers_to_seq - s.covers_from_seq) ASC "
                            "LIMIT 1",
                            (self.chat_session_id, p[1], p[0])).fetchone()
                    if row:
                        ids.append(row[0])
            finally:
                c.close()
            if not ids:
                global_logs.append("System Log",
                    "[DISTILL] no matching summaries resolved.")
                return
            from craftwerk.ui_qt.shared.threads import _DistillThread
            mc = self._resolve_model_config()
            self._distill_running = True  # 954b: fork progress to distill legs
            _think = bool((self.window.app_config.settings.get("curation_thinking", {}) or {}).get("distill"))
            self._distill_thread = _DistillThread(ids, mc, self.chat_session_id, thinking=_think)
            self._distill_thread.done.connect(self._on_distill_done)
            self._distill_thread.event_emitted.connect(self.handle_agent_event)
            self._distill_thread.start()
            import json as _j950
            _js950 = self.window.chat_panel.web_view.page().runJavaScript
            _js950(f"if(window.distillStart) window.distillStart({_j950.dumps([list(p[:2]) for p in pairs])});")
            global_logs.append("System Log",
                f"[DISTILL] distilling {len(ids)} summaries to findings.")
        except Exception as _e:
            global_logs.append("System Log", f"[DISTILL] failed: {_e}")

    def _on_distill_done(self, result):
        self._distill_running = False
        from craftwerk.ui_qt.shared import global_logs
        try:
            if result.get("error"):
                global_logs.append("System Log",
                    f"[DISTILL] error: {result['error']}")
            else:
                global_logs.append("System Log",
                    f"[DISTILL] done: {result.get('distilled_count', 0)} "
                    f"summaries -> digest ({result.get('tokens', 0)} tok).")
                import json as _j950b
                self.window.chat_panel.web_view.page().runJavaScript(
                    "if(window.distillDone) window.distillDone("
                    + _j950b.dumps(result.get("ranges") or []) + ", "
                    + _j950b.dumps(result.get("digest_body") or "") + ", "
                    + _j950b.dumps(result.get("digest_title") or "") + ");")
        except Exception:
            pass

    def rollup_selected(self, ranges_json):
        """patch145: roll up selected level-1 summaries into one level-2.
        ranges_json = JSON list of [from_seq,to_seq] pairs from checked bars."""
        from craftwerk.ui_qt.shared import global_logs
        import json as _json
        try:
            if getattr(self, "_idle_compaction_thread", None) is not None \
                    and self._idle_compaction_thread.isRunning():
                global_logs.append("System Log",
                    "[L2] a compaction is already running; ignored.")
                return
            if getattr(self, "_l2_thread", None) is not None \
                    and self._l2_thread.isRunning():
                global_logs.append("System Log",
                    "[L2] roll-up already running; ignored.")
                return
            pairs = _json.loads(ranges_json or "[]")
            from agentkern import session_store as _store
            ids = _store.summaries_by_ranges(pairs, self.chat_session_id)
            if len(ids) < 2:
                global_logs.append("System Log",
                    f"[L2] resolved {len(ids)} summaries from {len(pairs)} "
                    f"range(s); need >=2. Aborted.")
                return
            mc = self._resolve_model_config()
            self.window.chat_panel.set_running(True)
            self._l2_thread = _L2RollupThread(ids, mc, self.chat_session_id)
            self._l2_thread.event_emitted.connect(self.handle_agent_event)
            self._l2_thread.done.connect(self._on_l2_rollup_done)
            self._l2_thread.start()
            global_logs.append("System Log",
                f"[L2] rolling up {len(ids)} summaries.")
        except Exception as _e:
            try:
                self.window.chat_panel.set_running(False)
            except Exception:
                pass
            global_logs.append("System Log", f"[L2] roll-up failed: {_e}")

    def _on_l2_rollup_done(self, info):
        from craftwerk.ui_qt.shared import global_logs
        try:
            self.window.chat_panel.set_running(False)
        except Exception:
            pass
        err = (info or {}).get("error")
        if err:
            global_logs.append("System Log", f"[L2] roll-up error: {err}")
        else:
            n = (info or {}).get("folded_count", 0)
            cf = (info or {}).get("covers_from_seq")
            ct = (info or {}).get("covers_to_seq")
            global_logs.append("System Log",
                f"[L2] rolled up {n} summaries -> level-2 seq {cf}-{ct}.")
        try:
            self.service = None
            self._refresh_token_counter(use_server_exact=False)
        except Exception:
            pass
            try:
                self.refresh_token_inspector()  # patch496
            except Exception:
                pass

    def _context_opts(self):
        s = self.window.app_config.settings
        return {"agent_mode": s.get("agent_mode", "agent")}

    def _thinking_opts(self):  # 1073d: the 1064 send-predicate inputs, ONE builder
        s = self.window.app_config.settings
        return {
            "strip_thinking_from_history": s.get("strip_thinking_from_history", STRIP_THINKING_DEFAULT),
            "dropped_thinking_ids": set(getattr(self, "_dropped_thinking_ids", ()) or ()),
            "kept_thinking_ids": set(getattr(self, "_kept_thinking_ids", ()) or ()),
        }

    def _project_root(self):
        pr = getattr(self.window, "project_context", None)
        return getattr(pr, "project_root", None) if pr else None


    def context_inspector_data(self):
        """A2: read-only data for the Token Inspector. Wraps context_manifest
        (the store keystone) + the SAME system/skills baseline compute_context_tokens
        adds, via the SAME _context_opts/_project_root the counter uses — so the
        panel total reconciles to the chat counter by construction (one algorithm,
        not one call site). Never raises."""
        try:
            from agentkern.session_store import context_manifest
            from agentkern.compaction import system_skills_tokens
            manifest = context_manifest(
                self.chat_session_id,
                options={**self._context_opts(), **self._thinking_opts()}) or []  # 1073d
            baseline = int(system_skills_tokens(
                self._context_opts(), self._project_root()) or 0)
            chat = sum(int(i.get("tokens") or 0) for i in manifest
                       if i.get("in_assembler"))
            try:
                from agentkern.session_store import loaded_files_in_context
                files = loaded_files_in_context(self.chat_session_id) or []
            except Exception:
                files = []
            instructions = []
            try:
                from agentkern.ai_client import _build_system
                from agentkern.compaction import estimate_tokens
                from agentkern.agent_types import AssistantMessage as _AM
                segs = _build_system(self._context_opts(), self._project_root(),
                                     itemize=True) or []
                for _lbl, _txt, _pth in segs:
                    try:
                        _tk = int(estimate_tokens(_AM(content=_txt)))
                    except Exception:
                        _tk = len(_txt) // 4
                    instructions.append({"label": _lbl, "tokens": _tk, "path": _pth})
            except Exception:
                instructions = []
            return {"manifest": manifest, "baseline": baseline,
                    "files": files, "total": chat + baseline,
                    "instructions": instructions}
        except Exception:
            return None

    def _warm_tokenizer(self):
        """patch301: force the tokenizer model load (_ensure_resolved, 263ms)
        onto a worker thread ONCE at startup, so the first real count on the GUI
        thread doesn't pay it. Fire-and-forget; result discarded."""
        def _warm():
            try:
                from agentkern.tokenizer import get_counter
                from agentkern.agent_types import AssistantMessage
                get_counter("qwen3").count_message(AssistantMessage(content="warm"))
            except Exception:
                return None
        try:
            th = _StoreScanThread(_warm)
            self._warm_thread = th  # keep ref so it isn't GC'd mid-run
            th.start()
        except Exception:
            pass

    def _on_tool_end_refresh(self, name):
        """patch502: per-tool live updates. Skill span edges refresh the
        skill panels NOW (the stale [active] bug); other tools coalesce
        into ONE ctx-files+counter refresh via a 300ms debounce."""
        if name in ("use_skill", "end_skill"):
            from craftwerk.ui_qt.shared import global_logs
            try:
                self.refresh_skill_panel()
                sp = getattr(getattr(self, "window", None),
                             "skill_store_panel", None)
                if sp is not None:
                    sp.refresh()
                global_logs.append("System Log",
                    f"[PANELS] span edge '{name}' -> skill panels refreshed")
            except Exception:
                import traceback as _tb507b
                global_logs.append("System Log",
                    "[PANELS] span-edge refresh FAILED: " + _tb507b.format_exc(limit=3))
            return
        if not hasattr(self, "_panel_debounce"):
            from PySide6.QtCore import QTimer
            _t = QTimer(self)
            _t.setSingleShot(True)
            _t.setInterval(300)
            _t.timeout.connect(self._panel_debounce_fire)
            self._panel_debounce = _t
        self._panel_debounce.start()

    def _panel_debounce_fire(self):
        # patch516: persist completed mid-run turns FIRST so panel refreshes
        # see them (service.messages holds only completed turns; ai_client 812).
        try:
            if (getattr(self, "agent_thread", None) and self.agent_thread.isRunning()
                    and getattr(self, "service", None)
                    and getattr(self.service, "messages", None)):
                from agentkern import session_store as _store516
                _n = _store516.save_turns(self.service.messages, self.chat_session_id)
                if _n:
                    from agentkern.debug import log as _dbg516
                    _dbg516("store", f"midrun persist: {_n} turns")
        except Exception:
            import logging; logging.exception("midrun persist failed")
        try:
            self.refresh_active_files()
        except Exception:
            pass
        try:
            self._refresh_token_counter(use_server_exact=False)
        except Exception:
            pass

        # patch525: mid-span live detail - skill panels + inspector while a
        # span is OPEN (516 makes mid-run turns queryable; edges still hit
        # the immediate path in _on_tool_end_refresh).
        try:
            # patch556: spans query (155ms, GUI thread) only while a run is
            # live - the 525 block exists for OPEN spans mid-run only.
            _run556 = bool(getattr(self, "agent_thread", None)) and self.agent_thread.isRunning()
            _spans525 = (self.skill_spans_rows() or []) if _run556 else []
            if any(sp.get("active") for sp in _spans525):
                self.refresh_skill_panel()
                _sp525 = getattr(getattr(self, "window", None),
                                 "skill_store_panel", None)
                if _sp525 is not None:
                    _sp525.refresh()
                self.refresh_token_inspector()  # visibility-gated (280), cheap when closed
        except Exception:
            import logging; logging.exception("patch525 midspan refresh failed")

    def refresh_token_inspector(self):
        """patch301: compute the inspector data (manifest rebuild + per-message
        tokenize, the Workshop-open freeze) on a worker thread via the 300
        primitive; render on the queued callback. Latest-wins via _insp_seq so a
        slow rebuild can't clobber a newer one. The panel still visibility-gates
        (280) — refresh is a no-op cost when Workshop is closed."""
        panel = getattr(self, "token_inspector", None)
        if panel is None:
            return
        try:
            # respect the panel's own visibility gate without computing.
            if hasattr(panel, "isVisible") and not panel.isVisible():
                try:
                    panel._pending_refresh = True
                except Exception:
                    pass
                return
        except Exception:
            pass
        try:
            self._insp_seq = getattr(self, "_insp_seq", 0) + 1
            _my = self._insp_seq
            th = _StoreScanThread(self.context_inspector_data)
            th.scanned.connect(
                lambda data, _s=_my: self._apply_inspector_data(data, _s))
            self._hold_thread("_insp_threads", th)
            th.start()
        except Exception:
            try:
                panel.refresh()  # fall back to sync if threading fails
            except Exception:
                pass

    @Slot(object)
    def _apply_inspector_data(self, data, seq=None):
        """patch301 main-thread render of inspector data. Drops a stale worker
        result (seq < latest). Hands pre-computed data to the panel so the panel
        does NOT recompute on the GUI thread (the freeze)."""
        try:
            if seq is not None and seq < getattr(self, "_insp_seq", 0):
                return
            panel = getattr(self, "token_inspector", None)
            if panel is None:
                return
            if hasattr(panel, "render_data"):
                panel.render_data(data)
            else:
                panel.refresh()
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[INSPECTOR] apply failed: {_e}")

    def _debounced_counter_refresh(self):  # 1073b: N toggles -> ONE refresh
        from PySide6.QtCore import QTimer
        t = getattr(self, "_ctr_debounce", None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(300)
            t.timeout.connect(lambda: self._refresh_token_counter(use_server_exact=False))
            self._ctr_debounce = t
        t.start()
    def _refresh_token_counter(self, use_server_exact=True):
        """Single writer for the context-size counter. patch299: the compute
        (estimate_tokens over history, 163ms) runs on a worker thread; the GUI
        only renders on the queued _apply_token_total slot. Server-exact is a
        cheap int -> applied inline. Latest-wins: a newer request supersedes a
        stale in-flight result via a monotonic token."""
        try:
            msgs = None
            if getattr(self, "service", None) and getattr(self.service, "messages", None) is not None:
                msgs = self.service.messages
            elif getattr(self, "chat_history", None) is not None:
                msgs = self.chat_history
            se = self._server_exact_tokens if use_server_exact else None
            # server-exact short-circuit: no tokenize, apply inline (no thread).
            try:
                if se is not None and int(se) > 0:
                    self._apply_token_total(int(se))
                    return int(se)
            except Exception:
                pass
            # patch785: estimate path now sums manifest in_assembler
            # tokens + baseline — the SAME algorithm the inspector uses
            # (2082), so counter == inspector == assembler by construction.
            try:  # 1073b: manifest sum OFF-thread (s6 invariant; was 180ms GUI blocks)
                from craftwerk.ui_qt.shared.threads import _StoreScanThread
                self._tok_seq = getattr(self, "_tok_seq", 0) + 1
                _my1073 = self._tok_seq
                _sid1073 = self.chat_session_id
                _opts1073 = {**self._context_opts(), **self._thinking_opts()}  # 1073d
                _root1073 = self._project_root()
                def _sum1073(_seq=_my1073):  # 1073c: seq rides the payload
                    from agentkern.session_store import context_manifest
                    from agentkern.compaction import system_skills_tokens
                    _man = context_manifest(_sid1073, options=_opts1073) or []
                    _base = int(system_skills_tokens(_opts1073, _root1073) or 0)
                    return (_seq, _base + sum(int(i.get("tokens") or 0) for i in _man
                                              if i.get("in_assembler")))
                th = _StoreScanThread(_sum1073)
                th.scanned.connect(self._apply_manifest_total)  # 1073c: BOUND method -> queued to GUI thread
                self._hold_thread("_tok_threads", th)
                th.start()
                return None
            except Exception as _e:
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("System Log", f"[TOKENS] manifest sum failed: {_e}")
            # fallback: legacy tokenize over service.messages
            self._tok_seq = getattr(self, "_tok_seq", 0) + 1
            _my = self._tok_seq
            th = _TokenCountThread(
                list(msgs or []), self._context_opts(), self._project_root(), se)
            th.counted.connect(
                lambda tot, _s=_my: self._apply_token_total(tot, _s))
            self._hold_thread("_tok_threads", th)
            th.start()
            return None
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[TOKENS] counter refresh failed: {_e}")
            return 0

    @Slot(int)
    def _apply_manifest_total(self, payload):  # 1073c: queued GUI-thread landing
        try:
            if not payload:
                return
            _seq, _tot = payload
            self._apply_token_total(int(_tot), _seq)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[TOKENS] manifest apply failed: {_e}")
    def _apply_token_total(self, tot, seq=None):
        # 946b: refresh the input-counter hard limit here (fires constantly;
        # pp_progress-only hand-off left it 0 before the first LLM turn).
        try:
            mc = self._resolve_model_config()
            s = self.window.app_config.settings
            self.window.chat_panel._hard_limit_946 = int(
                mc.get("context_hard_limit") or s.get("context_window", 80000))
        except Exception:
            pass
        """patch299: main-thread render of a token total. Drops a stale worker
        result (seq < latest requested) so a slow estimate can't clobber a newer
        count. Never raises into the UI."""
        try:
            if seq is not None and seq < getattr(self, "_tok_seq", 0):
                return  # superseded by a newer request
            self.window.chat_panel.set_total_tokens(int(tot))
            self._push_idle_compaction_status(int(tot))
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[TOKENS] apply failed: {_e}")

    def _push_idle_compaction_status(self, total_tokens):
        try:
            s = self.window.app_config.settings
            mc = self._resolve_model_config()
            hard = mc.get("context_hard_limit") or s.get("context_window", 80000)
            hard = int(hard) if hard else 80000
            reserve = 16000
            soft = min(hard - reserve, int(hard * 0.85))
            soft = max(soft, 1000)
            ovr = s.get("compaction_trigger_tokens", 0) or 0
            threshold = int(ovr) if ovr and int(ovr) > 0 else soft
            info = {
                "current_tokens": int(total_tokens), "threshold": threshold,
                "hard": hard, "soft": soft,
                "suspended": bool(getattr(self, "_compaction_suspended", False)),
                "skip_next": bool(getattr(self, "_skip_next_compaction", False)),
                "over_soft": int(total_tokens) > threshold, "suppressed": False,
                # patch121: manual fold floor — the button enables
                # only when context exceeds this (else compaction_noop).
                "manual_keep_tail": int(
                    s.get("manual_compact_keep_tokens", 8000) or 8000),
            }
            self.window.chat_panel.set_compaction_status(info)
            import json as _j
            self.window.chat_panel.web_view.page().runJavaScript(
                f"if(window.setCompactionStatus) window.setCompactionStatus({_j.dumps(info)});")
        except Exception:
            pass

    @Slot(object)
    def handle_agent_event(self, event):
        """Route AgentLoop events into the chat HTML. The JS hooks in
        index.html turn these into structured DOM (thinking blocks, batch
        containers, tool rows with args/output). Each event type has one
        _ev_<type> handler taking the event data and the js sender; a type
        with no handler is ignored."""
        handler = getattr(self, "_ev_" + str(event.type), None)
        if handler is None:
            return
        page = self.window.chat_panel.web_view.page()

        def js(call):
            try: page.runJavaScript(call)
            except Exception as e:
                global_logs.append("System Log", f"[CHAT JS] {e}")

        handler(event.data or {}, js)

    def _ev_discipline_report(self, d, js):
        # 1130: discipline render leg (s5.7; mirrors 889 hygiene_report shape)
        try:
            _n = d.get("count") or 0
            _first = (d.get("notes") or [""])[0].split("\n")[1:2]
            _head = _first[0].lstrip("- ") if _first else ""
            global_logs.append("System Log",
                f"[DISCIPLINE] {_n} advisory gate batch on '{d.get('tool','?')}'"
                + (f" — {_head}" if _head else ""))
        except Exception as _e:
            global_logs.append("System Log", f"[DISCIPLINE] render failed: {_e}")

    def _ev_hygiene_report(self, d, js):
        # 889 A4.5: surface the metabolism decision in the System Log (was
        # silent - only container-greying happened). Feeds the activity feed.
        try:
            _act = d.get("action") or "hygiene"
            _cnt = d.get("count") or 0
            _det = (d.get("detail") or "").strip()
            if _act == "keep_result":
                global_logs.append("System Log",
                    f"[KEEP] pinned {_cnt} result(s) - exempt from auto-evict"
                    + (f" — {_det}" if _det else ""))
            elif _cnt:
                global_logs.append("System Log",
                    f"[HYGIENE] {_act}: {_cnt}" + (f" — {_det}" if _det else ""))
        except Exception:
            pass
        _line = _hygiene_chat_line(d)
        if _line:
            js(f"appendSystem({json.dumps(_line)});")
        # patch830: grey the containers hygiene evicted (id==tool_call_id); a keep_result id is the PINNED one
        _stub = HYGIENE_STUBS.get(d.get("action"))
        if _stub is None:
            return
        for _tcid in (d.get("evicted_tcids") or []):
            js("if(window.markToolEvicted) markToolEvicted(%s, %s);"
               % (json.dumps(str(_tcid)), json.dumps(_stub)))

    def _ev_message_start(self, d, js):
        # patch30a: pass the assistant message id so its bubble is
        # deletable. d is the AssistantMessage for message_start.
        _aid = getattr(d, "id", None)
        if _aid:
            js(f"window._pendingAssistantId = {json.dumps(_aid)};")
        js("startAssistant();")

    def _ev_message_update(self, d, js):
        sub = d.get("type")
        if sub == "thinking":
            delta = d.get("delta", "")
            self.window.chat_panel.on_stream_chunk(delta)
            js(f"appendThinkChunk({json.dumps(delta)});")
        elif sub == "text":
            delta = d.get("delta", "")
            self.window.chat_panel.on_stream_chunk(delta)
            # NOTE: finishThinking() lives in message_end now. Closing
            # the think container on every text chunk caused new
            # .think divs to spawn below the answer when models
            # interleave think/text/think/text. See hotfix48.
            js(f"appendChunk({json.dumps(delta)});")
        elif sub == "usage":
            _tok = d.get("tokens", 0)
            if _tok and int(_tok) > 0:
                self._server_exact_tokens = int(_tok)
            self._refresh_token_counter(use_server_exact=True)

    def _ev_pp_progress(self, d, js):
        self.window.chat_panel.update_pp(d)
        if getattr(self, "_distill_running", False):
            js(f"if(window.distillPP) window.distillPP({json.dumps(d)});")  # 951/954b
        # 946: hand the panel the resolved hard limit for input coloring
        try:
            self.window.chat_panel._hard_limit_946 = int(
                (getattr(self, "model_config", None) or {}).get("context_hard_limit") or 0)
        except Exception:
            pass

    def _ev_l2_suggestion(self, d, js):
        _n = d.get("l1_count", 0); _tok = d.get("tokens", 0)
        _idx = d.get("candidate_indices", [])
        global_logs.append("System Log",
            f"[AUTO-L2] {_n} standing L1 summaries (~{_tok} tok) - "
            f"roll-up suggested (indices {_idx}). Use the L2 button or "
            f"ask the agent to rollup_summaries.")

    def _ev_compaction_pp(self, d, js):
        js(f"if(window.compactionPP) window.compactionPP({json.dumps(d)});")

    def _ev_turn_end(self, d, js):
        # patch60: push the TRUE context size (estimate over the full
        # message list, tool results included) to the bottom counter,
        # so it stops under-counting tool-heavy turns. Server usage
        # events still reconcile to exact later.
        self._refresh_token_counter(use_server_exact=True)

    def _ev_message_end(self, d, js):
        # patch30a1: stamp the finished assistant bubble with its
        # turn id so its hover menu can hide/delete it.
        _aid = getattr(d, "id", None)
        if _aid:
            js(f"if(window.stampLastAssistant) window.stampLastAssistant({json.dumps(_aid)});")
        # Close any open think container at the end of the turn.
        # This is the ONLY place finishThinking() is called now.
        js("finishThinking();")

    def _ev_batch_start(self, d, js):
        count = d.get("count", 0)
        names = d.get("names", [])
        js(f"startBatch({int(count)}, {json.dumps(names)});")

    def _ev_batch_end(self, d, js):
        count = d.get("count", 0)
        js(f"endBatch({int(count)});")

    def _ev_skill_start(self, d, js):
        name = d.get("name", "?")
        wa = d.get("write_authority", "read")
        js(f"if(window.startSkill) startSkill({json.dumps(name)}, {json.dumps(wa)});")
        global_logs.append("System Log", f"[SKILL START] {name} (write_authority={wa})")

    def _ev_skill_end(self, d, js):
        js("if(window.endSkill) endSkill();")
        global_logs.append("System Log", "[SKILL END]")

    def _ev_tool_start(self, d, js):
        tid = d.get("id", "")
        name = d.get("name", "?")
        # Create the UI container instantly when the tool is called
        js(f"startTool({json.dumps(tid)}, {json.dumps(name)}, {{}});")
        global_logs.append("System Log", f"[TOOL START] {name}")

    def _ev_tool_arg(self, d, js):
        tid = d.get("id", "")
        raw_args = d.get("raw_args", "")
        chunk = d.get("chunk", "")
        if chunk:
            self.window.chat_panel.on_stream_chunk(chunk)
        # Stream the JSON arguments live into the UI container
        js(f"if(window.updateToolArgs) window.updateToolArgs({json.dumps(tid)}, {json.dumps(raw_args)});")

    def _ev_tool_execution_start(self, d, js):
        _tn = d.get("name") or d.get("tool")
        if _tn in ("read_file", "search_file_content"):
            _a = d.get("args") or {}
            self._set_reading(_a.get("path") or _a.get("directory"))
        tid  = d.get("tool_call_id", "")
        name = d.get("name", "?")
        args = d.get("args", {}) or {}
        # At execution, the args are fully parsed. Just update the final state.
        args_json = json.dumps(json.dumps(args, indent=2))
        js(f"if(window.updateToolArgs) window.updateToolArgs({json.dumps(tid)}, {args_json});")

    def _ev_tool_execution_end(self, d, js):
        # patch502: live panel feeds (debounced; keeps the 292 economy)
        try:
            self._on_tool_end_refresh(d.get("name", ""))
        except Exception as _he:
            import traceback as _tb507
            from craftwerk.ui_qt.shared import global_logs as _gl507
            _gl507.append("System Log",
                "[PANELS] hook FAILED: " + _tb507.format_exc(limit=3))
        if self._reading_path is not None:
            self._set_reading(None)
        # patch292: skill_panel moved to _on_finish (130ms SQL/tool)
        tid   = d.get("tool_call_id", "")
        is_err = bool(d.get("is_error", False))
        # Prefer the detail-rich version for UI; fall back to content
        output = d.get("details") or d.get("result") or ""
        # patch361: animate from the dedicated live_diff field; details is a
        # string (DB-safe). path comes from args (now emitted on the event).
        if not is_err:
            self._fire_live_diff(d.get("name", ""), d.get("args", {}),
                                 d.get("live_diff"))
        js(f"endTool({json.dumps(tid)}, {str(is_err).lower()}, {json.dumps(output)});")

    def _ev_compaction_start(self, d, js):
        # patch41b: open a real .compaction container with the fold
        # count; the instrumentation spinner runs during summarize.
        fc = int(d.get("folded_count", 0) or 0)
        lv = int(d.get("level", 1) or 1)
        js(f"if(window.startCompaction) window.startCompaction({fc}, {lv});")
        js(f"if(window.compactionJumpLine) window.compactionJumpLine({fc});")  # r-057: live folds only

    def _ev_thinking_state(self, d, js):  # 1064: assembler truth -> render
        try:
            js(f"if(window.applyThinkingStates) window.applyThinkingStates({json.dumps(d.get('states') or {})});")
        except Exception:
            import traceback; traceback.print_exc()
        self.refresh_thinking_label()

    def _ev_compaction_end(self, d, js):
        # patch945: server-exact predates the fold - stale until next
        # LLM turn; invalidate so the counter falls back to the 785
        # manifest path (store-truth) immediately.
        self._server_exact_tokens = None
        # patch41b: close the bar with the summary, seq range,
        # diagnostics, and accurate summary token count.
        payload = {
            "summary": d.get("summary", "") or "",
            "folded_count": int(d.get("folded_count", 0) or 0),
            "covers_from_seq": d.get("covers_from_seq"),
            "covers_to_seq": d.get("covers_to_seq"),
            "summary_tokens": d.get("summary_tokens"),
            "tokens_folded": d.get("tokens_folded"),  # 948b
            "active_total": d.get("active_total"),
            "in_context": d.get("in_context"),
            "folded": d.get("folded"),
            "level": int(d.get("level", 1) or 1),
        }
        js(f"if(window.endCompaction) window.endCompaction({json.dumps(payload)});")

    def _ev_compaction_noop(self, d, js):
        _err826 = (d or {}).get("error")
        if _err826:  # patch826: server-down abort -> visible in chat
            global_logs.append("System Log",
                f"[COMPACT] fold skipped: {_err826}")
            _h826 = (f'<div style="color:{theme.WARN};margin-top:6px;'
                     f'border-left:2px solid {theme.WARN};padding-left:8px">'
                     '<b>Compaction skipped:</b> LLM server unreachable. '
                     'Start the server, then Compact now again.</div>')
            js(f"appendSystem({json.dumps(_h826)});")
        else:
            keep = (d or {}).get("keep_recent_tokens", 0)
            global_logs.append("System Log",
                f"[COMPACT] nothing to fold \u2014 context is below the "
                f"{keep} tok keep-tail.")

    def _ev_compaction_progress(self, d, js):
        if getattr(self, "_distill_running", False):  # 954b fork
            _dd = d.get("delta", "") or ""
            if _dd:
                js(f"if(window.distillDelta) window.distillDelta({json.dumps(_dd)});")
            return
        try:
            chars = int(d.get("chars", 0) or 0)
            delta = d.get("delta", "") or ""
            # patch94: forward the streamed delta so the open bar shows the
            # summary building live (was dropped -> only an ellipsis showed).
            js(f"if(window.compactionProgress) window.compactionProgress({chars}, {json.dumps(delta)});")
        except Exception:
            pass

    def _ev_context_tokens(self, d, js):
        # patch97: the authoritative context size from the loop's pre-call
        # check (compute_context_tokens — same fn the UI uses). Mirror it to
        # the label + status bar directly so display == trigger, always.
        try:
            _tok = int(d.get("current_tokens") or 0)
            self.window.chat_panel.set_total_tokens(_tok)
        except Exception:
            pass
        try:
            import json as _j
            js(f"if(window.setCompactionStatus) window.setCompactionStatus({_j.dumps(d)});")
            self.window.chat_panel.set_compaction_status(d)
        except Exception:
            pass

    def _ev_compaction_status(self, d, js):
        try:
            import json as _j
            js(f"if(window.setCompactionStatus) window.setCompactionStatus({_j.dumps(d)});")
        except Exception:
            pass
        try:
            self.window.chat_panel.set_compaction_status(d)
        except Exception:
            pass
        # 881 A4.5: a DEFER is otherwise silent (the fold just does not
        # happen). Surface the agent's decision + reason in the System Log.
        try:
            if d.get("deferred"):
                _r = (d.get("defer_reason") or "").strip()
                global_logs.append("System Log",
                    "[DEFER] agent deferred compaction"
                    + (f" — {_r}" if _r else ""))
        except Exception:
            pass

    def _ev_agent_error(self, d, js):
        error_msg = d.get("error", "Unknown error")
        global_logs.append("System Log", f"[AGENT ERROR] {error_msg}")
        if "Connection refused" in error_msg:
            error_msg += ("<br><br><i>Tip: is the LLM server running? "
                          "Settings → LLM Server → Start Server.</i>")
        html = (f'<div style="color:{theme.BAD};margin-top:8px;'
                f'border-left:2px solid {theme.BAD};padding-left:8px">'
                '<b>Agent Error:</b><br>' + error_msg + '</div>')
        js(f"appendSystem({json.dumps(html)});")


# --- patch50: QWebChannel bridge object (the class patch41b forgot to add) ---
from PySide6.QtCore import QObject as _QObject41b, Slot as _Slot41b
from craftwerk.ui_qt.bridge import _CompactionBridge  # patch311/D2c


from PySide6.QtCore import QThread as _QThread78, Signal as _Signal78
from craftwerk.ui_qt.shared.threads import _StoreScanThread  # patch309/D2a


# --- patch327: thread classes moved to ui_qt/shared/threads.py ---
from craftwerk.ui_qt.shared.threads import (
    _IdleCompactionThread, _L2RollupThread, _TokenCountThread)

