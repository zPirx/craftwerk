"""ContextHygiene - loop-independent context sweeps (extracted patch803 from
AgentLoop 582/583). Consumers: AgentLoop (craftwerk), rldeck SSE loop (H4),
harness. Pure: takes messages + session_id + options; emits via callback."""


EPHEMERAL_TOOLS = {"context_manifest", "list_summaries"}  # 1055: get_context_status EXEMPT - tiny result, sweep cost >> reclaim (prefix-economics)
RESULT_CAP_TOKENS = 8000  # 1056: LAST-RESORT default only - resolve_whale_cap() is the live source

def resolve_whale_cap(options=None, model_config=None):
    """1056: whale threshold as a window fraction (context-safeguards s7.1 debt).
    Never an absolute on a resolvable window; 8000 only when nothing resolves."""
    try:
        from agentkern.compaction import resolve_window, window_derived_defaults
        hard = resolve_window(options or {}, model_config or {})
        if hard and int(hard) > 0:
            return window_derived_defaults(int(hard))["whale_cap_tokens"]
    except Exception:
        pass
    return RESULT_CAP_TOKENS
CAP_PRESSURE = 0.60


class ContextHygiene:
    def __init__(self, session_id, options=None, emit=None):
        self.session_id = session_id
        self.options = options or {}
        self.emit = emit  # callable(AgentEvent) or None

    def _report(self, action, count, detail="", tcids=None):
        if not (self.emit and count):
            return
        try:
            from agentkern.agent_types import AgentEvent
            self.emit(AgentEvent(type="hygiene_report", data={
                "action": action, "count": count, "detail": detail,
                "evicted_tcids": list(tcids or [])}))
        except Exception:
            pass

    def _tool_names(self, messages):
        names = {}
        for m in messages:
            for tc in getattr(m, "tool_calls", None) or []:
                names[getattr(tc, "id", None)] = getattr(tc, "name", None)
        return names

    def _evict(self, cids, stub):
        from agentkern.store_files import live_tool_result_ids, evict_turns
        eids = live_tool_result_ids(self.session_id, cids)
        if not eids:
            return 0
        return evict_turns(eids, self.session_id, stub=stub)

    def _cap_tokens(self):
        # 842: explicit result_cap_tokens overrides the fraction (policy knob)
        _o = self.options
        _ov = _o.get("result_cap_tokens") if isinstance(_o, dict) else getattr(_o, "result_cap_tokens", None)
        if _ov and int(_ov) > 0:
            return int(_ov)
        # 841: window-relative cap; const fallback for small/unknown window
        try:
            from agentkern.compaction import window_derived_defaults as _wdd
            opts = self.options
            for k in ("context_hard_limit", "context_window", "n_ctx"):
                v = opts.get(k) if isinstance(opts, dict) else getattr(opts, k, None)
                if v and int(v) > 0:
                    return _wdd(int(v))["whale_frac"]
        except Exception:
            pass
        return RESULT_CAP_TOKENS

    def cap_oversized_results(self, messages):
        """583: evict non-ephemeral unpinned results > RESULT_CAP_TOKENS,
        gated on CAP_PRESSURE of window. Reversible (in_context=2)."""
        try:
            from agentkern.compaction import compute_context_tokens
            from agentkern.tokenizer import count_text
            opts = self.options
            # patch858: host may disable the reflex (A4.1 soft-limit direction).
            _off858 = opts.get("disable_size_cap") if isinstance(opts, dict) else getattr(opts, "disable_size_cap", None)
            if _off858:
                return 0
            window = None
            for k in ("context_hard_limit", "context_window", "n_ctx"):
                v = opts.get(k) if isinstance(opts, dict) else getattr(opts, k, None)
                if v and int(v) > 0:
                    window = int(v); break
            if window:
                used = compute_context_tokens(messages, options=opts)
                if used < window * CAP_PRESSURE:
                    return 0
            _cap = self._cap_tokens()
            names = self._tool_names(messages)
            cids = []
            for m in messages:
                cid = getattr(m, "tool_call_id", None)
                if not cid or names.get(cid) in EPHEMERAL_TOOLS:
                    continue
                if count_text(str(getattr(m, "content", "") or "")) > _cap:
                    cids.append(cid)
            if not cids:
                return 0
            n = self._evict(cids, "[auto-evicted: oversized result - restore_evicted to reload, or grep a span]")
            self._report("size_cap", n, f"{len(cids)} candidates")
            return n
        except Exception as _e:
            import logging as _lg
            _lg.warning("[size-cap] failed: %s", _e)
            return 0


    def cap_oversized_results_from_store(self):
        """828: STORE-TRUTH cap. The in-memory cap (cap_oversized_results) only
        sees self.messages; whales inherited via offline-fold/restart/restore are
        on the spine but not in that list. This reads the manifest and evicts
        in_assembler unpinned non-ephemeral tool_results > RESULT_CAP_TOKENS by
        event_id. Reversible (in_context=2). Never raises. Returns evicted count."""
        try:
            # patch860: same host knob as 858, second reach layer.
            _off860 = self.options.get("disable_size_cap") if isinstance(self.options, dict) else getattr(self.options, "disable_size_cap", None)
            if _off860:
                return 0
            from agentkern.session_store import context_manifest
            from agentkern.store_files import evict_turns
            _capS = self._cap_tokens()
            eids = []
            for r in context_manifest(self.session_id):
                if not r.get("in_assembler"):
                    continue
                if r.get("role") != "tool_result":
                    continue
                if r.get("pinned"):
                    continue
                if (r.get("full_tokens") or r.get("tokens") or 0) <= _capS:
                    continue
                eid = r.get("event_id")
                if eid:
                    eids.append(eid)
            if not eids:
                return 0
            _rows = context_manifest(self.session_id)
            _tc = [x.get("tool_call_id") for x in _rows
                   if x.get("event_id") in set(eids) and x.get("tool_call_id")]
            n = evict_turns(eids, self.session_id,
                            stub="[auto-evicted: oversized result - restore_evicted to reload, or grep a span]")
            self._report("size_cap_store", n, f"{len(eids)} candidates", tcids=_tc)
            return n
        except Exception as _e:
            import logging as _lg
            _lg.warning("[size-cap-store] failed: %s", _e)
            return 0

    def sweep_ephemeral_results(self, messages, keep_latest=False):
        """582: evict transient introspection results; keep_latest spares newest."""
        try:
            names = self._tool_names(messages)
            cids = [m.tool_call_id for m in messages
                    if getattr(m, "tool_call_id", None)
                    and names.get(m.tool_call_id) in EPHEMERAL_TOOLS]
            if keep_latest and cids:
                cids = cids[:-1]
            if not cids:
                return 0
            n = self._evict(cids, "[auto-collapsed: transient introspection result]")
            self._report("ephemeral_sweep", n)
            return n
        except Exception as _e:
            import logging as _lg
            _lg.warning("[ephemeral] sweep failed: %s", _e)
            return 0
