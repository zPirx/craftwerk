"""The token counter and the context inspector, and the idle compaction status they show."""

from PySide6.QtCore import Slot

from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT
from craftwerk.ui_qt.shared.threads import _StoreScanThread, _TokenCountThread


class TokensMixin:
    """The tokens part of AgentSessionController."""

    def _context_opts(self):
        s = self.window.app_config.settings
        return {"agent_mode": s.get("agent_mode", "agent")}

    def _thinking_opts(self):  # the one builder of the thinking inputs a send reads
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
        """The Token Inspector's data: context_manifest plus the system and skills baseline, built from the options the
        counter uses, so the panel total equals the chat counter. Never raises."""
        try:
            from agentkern.session_store import context_manifest
            from agentkern.compaction import system_skills_tokens
            manifest = context_manifest(
                self.chat_session_id,
                options={**self._context_opts(), **self._thinking_opts()}) or []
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
        """Load the tokenizer model on a worker thread at startup, so the first count on the GUI thread skips its
        263 ms load."""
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
        """Refresh the panels after a tool: a skill start or end refreshes the skill panels at once, so none shows a
        stale active skill; any other tool joins one debounced refresh of the files and the counter."""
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
        # the turns a run completed are saved first, so the panels below read them
        try:
            if (getattr(self, "agent_thread", None) and self.agent_thread.isRunning()
                    and getattr(self, "service", None)
                    and getattr(self.service, "messages", None)):
                from agentkern import session_store
                _n = session_store.save_turns(self.service.messages, self.chat_session_id)
                if _n:
                    from agentkern.debug import log
                    log("store", f"midrun persist: {_n} turns")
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

        # while a skill span is open the skill panels and the inspector follow it; the spans query costs 155 ms on the
        # GUI thread, so it runs only while a run is live
        try:
            _run556 = bool(getattr(self, "agent_thread", None)) and self.agent_thread.isRunning()
            _spans525 = (self.skill_spans_rows() or []) if _run556 else []
            if any(sp.get("active") for sp in _spans525):
                self.refresh_skill_panel()
                _sp525 = getattr(getattr(self, "window", None),
                                 "skill_store_panel", None)
                if _sp525 is not None:
                    _sp525.refresh()
                self.refresh_token_inspector()  # cheap while the panel is hidden
        except Exception:
            import logging; logging.exception("midspan refresh failed")

    def refresh_token_inspector(self):
        """Compute the inspector data on a worker thread and render it on the GUI thread; _insp_seq drops a slow
        result a newer one superseded. Computed on the GUI thread it froze the Workshop as it opened."""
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
        """Render worker-computed inspector data on the GUI thread, dropping a result older than the latest request."""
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

    def _debounced_counter_refresh(self):  # many toggles, one refresh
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
        """The one writer of the context-size counter: the server's exact count applies at once, an estimate is summed
        on a worker thread and applied on the GUI thread; a newer request supersedes an older one by _tok_seq."""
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
            # the estimate sums the manifest as the inspector does, so counter, inspector and assembler agree; on the
            # GUI thread the sum blocked 180 ms
            try:
                from craftwerk.ui_qt.shared.threads import _StoreScanThread
                self._tok_seq = getattr(self, "_tok_seq", 0) + 1
                _my1073 = self._tok_seq
                _sid1073 = self.chat_session_id
                _opts1073 = {**self._context_opts(), **self._thinking_opts()}
                _root1073 = self._project_root()
                def _sum1073(_seq=_my1073):  # the seq rides the payload
                    from agentkern.session_store import context_manifest
                    from agentkern.compaction import system_skills_tokens
                    _man = context_manifest(_sid1073, options=_opts1073) or []
                    _base = int(system_skills_tokens(_opts1073, _root1073) or 0)
                    return (_seq, _base + sum(int(i.get("tokens") or 0) for i in _man
                                              if i.get("in_assembler")))
                th = _StoreScanThread(_sum1073)
                th.scanned.connect(self._apply_manifest_total)  # a bound method, so Qt queues it to the GUI thread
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
    def _apply_manifest_total(self, payload):
        try:
            if not payload:
                return
            _seq, _tot = payload
            self._apply_token_total(int(_tot), _seq)
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[TOKENS] manifest apply failed: {_e}")
    def _apply_token_total(self, tot, seq=None):
        # the hard limit is set here too: set only on prompt progress it read 0 before the first turn
        try:
            mc = self._resolve_model_config()
            s = self.window.app_config.settings
            self.window.chat_panel._hard_limit_946 = int(
                mc.get("context_hard_limit") or s.get("context_window", 80000))
        except Exception:
            pass
        # a total older than the latest request is dropped, so a slow estimate never overwrites a newer count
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
                # Compact now enables only above this, else the fold is a compaction_noop
                "manual_keep_tail": int(
                    s.get("manual_compact_keep_tokens", 8000) or 8000),
            }
            self.window.chat_panel.set_compaction_status(info)
            import json as _j
            self.window.chat_panel.web_view.page().runJavaScript(
                f"if(window.setCompactionStatus) window.setCompactionStatus({_j.dumps(info)});")
        except Exception:
            pass
