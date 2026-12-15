"""The token counter and the context inspector, and the idle compaction status they show."""

from PySide6.QtCore import Slot

from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT
from craftwerk.ui_qt.shared.threads import _StoreScanThread, _TokenCountThread


class TokensMixin:
    """The tokens part of AgentSessionController."""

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
