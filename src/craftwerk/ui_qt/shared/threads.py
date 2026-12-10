"""Reusable Qt worker-thread primitives for ui_qt (extracted patch309/D2a).

Home of _StoreScanThread — the generic off-GUI-thread seam (patch300). Lives
here, not in agent_controller, so components (file_tree, panel_base) import it
without importing the controller (the latent circular import D2a removes)."""
from PySide6.QtCore import QThread as _QThread78, Signal as _Signal78


_live_scan_threads = []  # patch547: keep-alive (QThread destroyed-while-running)

class _StoreScanThread(_QThread78):
    def start(self, *a, **kw):  # patch547
        _live_scan_threads.append(self)
        self.finished.connect(self._unregister_1080)  # 1080/1091: bound slot
        super().start(*a, **kw)

    def _unregister_1080(self):
        if self in _live_scan_threads:
            _live_scan_threads.remove(self)

    """patch300: THE generic off-GUI-thread seam. Runs a pure-read scan_fn on a
    worker thread, emits its result to the main thread where apply_fn renders it.
    No business logic lives here — it is the marshalling boundary only, so every
    future module (Phase D2 replay/extraction) threads store work the SAME way:
    one primitive, not a new QThread subclass per operation (§6 one-algorithm).

    scan_fn(): pure read, returns any object (must not touch Qt).
    The caller connects .scanned to a main-thread slot/lambda that does the GUI
    mutation. Latest-wins is the caller's concern (pass a seq via the lambda)."""
    scanned = _Signal78(object)

    def __init__(self, scan_fn, parent=None):
        super().__init__(parent)
        self._scan_fn = scan_fn

    def run(self):
        try:
            result = self._scan_fn()
        except Exception:
            result = None
        try:
            self.scanned.emit(result)
        except Exception:
            pass


class _IdleCompactionThread(_QThread78):
    """Runs compact_messages off the GUI thread so the summarize HTTP call
    never freezes the UI. Marshals all UI events back via queued signals."""
    event_emitted = _Signal78(object)
    replaced = _Signal78(object)
    done = _Signal78(object)

    def __init__(self, messages, model_config, options, session_id, parent=None,
                 keep_recent_tokens=None):
        super().__init__(parent)
        self._messages = messages
        self._mc = model_config
        self._opts = options
        self._sid = session_id
        self._keep = keep_recent_tokens

    def run(self):
        from agentkern.ai_client import compact_messages
        result = {"folded_count": 0}

        def _emit(ev):
            try:
                if getattr(ev, "type", "") == "compaction_end":
                    result.update(ev.data or {})
                elif getattr(ev, "type", "") == "compaction_noop":  # patch827
                    if (ev.data or {}).get("error"):
                        result["error"] = ev.data["error"]
                self.event_emitted.emit(ev)
            except Exception:
                pass

        def _replaced(msgs):
            self.replaced.emit(msgs)

        try:
            new_msgs = compact_messages(
                self._messages, self._mc, self._opts, self._sid,
                emit=_emit, on_messages_replaced=_replaced,
                keep_recent_tokens=self._keep)
            self.replaced.emit(new_msgs)
        except Exception as _e:
            result["error"] = str(_e)
        self.done.emit(result)


class _L2RollupThread(_QThread78):
    """patch145: Level-2 selective roll-up off the GUI thread. Clones
    _IdleCompactionThread's signal shape but summarizes already-built level-1
    bodies and supersedes them (NOT compact_messages). Emits compaction_*
    events so it renders in a normal bar."""
    event_emitted = _Signal78(object)
    done = _Signal78(object)

    def __init__(self, event_ids, model_config, session_id, parent=None):
        super().__init__(parent)
        self._ids = list(event_ids or [])
        self._mc = model_config
        self._sid = session_id

    def run(self):
        from agentkern import session_store as _store
        from agentkern.agent_types import AgentEvent

        def _emit(ev):
            try:
                self.event_emitted.emit(ev)
            except Exception:
                pass

        # patch146: delegate to the shared synchronous core. The thread owns ONLY
        # the start/progress/end render events; the SQL+summarize+persist logic
        # lives once in session_store.rollup_summaries (one ALGORITHM, two callers).
        _emit(AgentEvent(type="compaction_start",
                         data={"folded_count": len(self._ids), "level": 2}))

        def _on_delta(piece):
            _emit(AgentEvent(type="compaction_progress",
                             data={"chars": len(piece), "delta": piece}))

        def _on_pp943(pp):
            _emit(AgentEvent(type="pp_progress", data=pp))
            _emit(AgentEvent(type="compaction_pp", data=pp))
        result = _store.rollup_summaries(self._ids, self._mc, self._sid,
                                         on_delta=_on_delta, on_pp=_on_pp943)
        # 394: ALWAYS close the bar — an error left the spinner running forever.
        _emit(AgentEvent(type="compaction_end", data=dict(result)))
        self.done.emit(result)


class _DistillThread(_QThread78):
    """949: distill selected summaries -> distillate off the GUI thread.
    Clone of _L2RollupThread; calls store_compaction.distill_span (947; renamed 1099)."""
    event_emitted = _Signal78(object)
    done = _Signal78(object)

    def __init__(self, event_ids, model_config, session_id, parent=None, thinking=False):
        super().__init__(parent)
        self._ids = list(event_ids or [])
        self._mc = model_config
        self._sid = session_id
        self._thinking = bool(thinking)

    def run(self):
        from agentkern import store_compaction as _sc
        from agentkern.agent_types import AgentEvent
        result = {"distilled_count": 0}

        def _on_pp(pp):  # 950: gauge during digest prefill
            try:
                self.event_emitted.emit(AgentEvent(type="pp_progress", data=pp))
            except Exception:
                pass
        def _on_delta(piece):  # 952: live token count on the bar
            try:
                self.event_emitted.emit(AgentEvent(
                    type="compaction_progress", data={"delta": piece}))
            except Exception:
                pass
        try:
            import inspect
            kw = {"on_pp": _on_pp, "on_delta": _on_delta}
            if "thinking" in inspect.signature(_sc.distill_span).parameters:  # agentkern 0.1.5 on
                kw["thinking"] = self._thinking
            result = _sc.distill_span(self._ids, self._mc, self._sid, **kw)
        except Exception as _e:
            result["error"] = str(_e)
        self.done.emit(result)


class _TokenCountThread(_QThread78):
    """patch299: compute_context_tokens off the GUI thread. Emits the final
    int back to the main thread; the controller renders it on the queued slot
    so estimate_tokens (per-message tokenize over history) never blocks the UI."""
    counted = _Signal78(int)

    def __init__(self, messages, opts, project_root, server_exact, parent=None):
        super().__init__(parent)
        self._messages = list(messages or [])
        self._opts = opts
        self._proot = project_root
        self._se = server_exact

    def run(self):
        try:
            from agentkern.compaction import compute_context_tokens
            tot = compute_context_tokens(
                self._messages, self._opts, self._proot, server_exact=self._se)
        except Exception:
            tot = 0
        try:
            self.counted.emit(int(tot))
        except Exception:
            pass


# _StoreScanThread moved to ui_qt/shared/threads.py (patch309/D2a)
