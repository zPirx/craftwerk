"""Reusable Qt worker-thread primitives for ui_qt.

Home of _StoreScanThread, the generic off-GUI-thread seam. It lives here rather than in the controller, so
components (file_tree, panel_base) import it without importing the controller."""
from PySide6.QtCore import QThread, Signal


_live_scan_threads = []  # keeps each running thread referenced, since Qt aborts on a QThread destroyed mid-run

class _StoreScanThread(QThread):
    """The generic off-GUI-thread seam: scan_fn() runs a pure read on a worker thread and must not touch Qt; the
    caller connects .scanned to a main-thread slot that applies the result. Latest-wins is the caller's concern."""
    def start(self, *a, **kw):
        _live_scan_threads.append(self)
        self.finished.connect(self._unregister_1080)  # a bound slot, never a lambda
        super().start(*a, **kw)

    def _unregister_1080(self):
        if self in _live_scan_threads:
            _live_scan_threads.remove(self)

    scanned = Signal(object)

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


class _IdleCompactionThread(QThread):
    """Runs compact_messages off the GUI thread so the summarize HTTP call
    never freezes the UI. Marshals all UI events back via queued signals."""
    event_emitted = Signal(object)
    replaced = Signal(object)
    done = Signal(object)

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
                elif getattr(ev, "type", "") == "compaction_noop":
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


class _L2RollupThread(QThread):
    """Level-2 selective roll-up off the GUI thread: summarizes built level-1 bodies and supersedes them.
    It emits compaction_* events, so it renders in a normal bar."""
    event_emitted = Signal(object)
    done = Signal(object)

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

        # the thread owns only the start, progress and end events; session_store.rollup_summaries does the work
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
        # always close the bar, since an error would leave the spinner running
        _emit(AgentEvent(type="compaction_end", data=dict(result)))
        self.done.emit(result)


class _DistillThread(QThread):
    """Distill the selected summaries into a distillate off the GUI thread, through store_compaction.distill_span."""
    event_emitted = Signal(object)
    done = Signal(object)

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

        def _on_pp(pp):  # the gauge during the digest's prefill
            try:
                self.event_emitted.emit(AgentEvent(type="pp_progress", data=pp))
            except Exception:
                pass
        def _on_delta(piece):  # the live token count on the bar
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


class _TokenCountThread(QThread):
    """compute_context_tokens off the GUI thread: the controller renders the int on a queued slot, so the per-message
    tokenizing never blocks the UI."""
    counted = Signal(int)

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

