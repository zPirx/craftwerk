"""Pure chat-replay rendering (extracted patch310/D2b).

chat_history_to_js(chat_history) -> list[str] of JS hook calls. No Qt, no
controller state — takes the message list explicitly so it is unit-testable
without a QApplication. Body is byte-identical to the old
AgentSessionController._chat_history_to_js, with self.chat_history threaded
in as the `chat_history` parameter (the only self ref in the original).
"""


def chat_history_to_js(chat_history):
    """patch36a/46: rebuild the conversation into the SAME structured JS
    hooks the live path uses, so a restored chat shows real thinking
    blocks, tool containers (args + output), PARALLEL BATCH wrappers, and
    COMPACTION bars instead of flat text.

    tool_result->tool_call pairing: collect every tool_call id on active
    assistant turns; a tool_result whose id is known closes its container
    via endTool(); an orphaned one (parent folded by compaction) falls
    back to appendSystem.

    patch46 additions:
      * compaction turns -> startCompaction()/endCompaction() (real bar,
        expand + export work via the global bridge in index.html).
      * an assistant turn whose tool_calls would have run as a parallel
        batch -> wrapped in startBatch()/endBatch(), re-deriving the live
        predicate from the registry (execution_mode is not persisted)."""
    import json as _json
    calls = []

    # Pre-pass: every tool_call id that has an open container on replay.
    known_tool_ids = set()
    for m in chat_history or []:
        if getattr(m, "role", "") == "assistant":
            for tc in getattr(m, "tool_calls", []) or []:
                tid = getattr(tc, "id", None)
                if tid:
                    known_tool_ids.add(tid)

    # patch46: re-derive the live batch predicate. force_sequential = any
    # tool in the group is execution_mode=='sequential'; a batch is a
    # non-sequential group of >=2. A tool missing from the registry is
    # treated as 'parallel' (the registry default) so a since-removed tool
    # can't silently suppress a batch. Never raises into replay.
    def _is_batch(tool_calls):
        try:
            if not tool_calls or len(tool_calls) < 2:
                return False
            from agentkern.tool_registry import registry as _reg
            for tc in tool_calls:
                tool = None
                try:
                    tool = _reg.get_tool(getattr(tc, "name", "") or "")
                except Exception:
                    tool = None
                mode = getattr(tool, "execution_mode", "parallel") if tool else "parallel"
                if mode == "sequential":
                    return False  # force_sequential -> not a batch
            return True
        except Exception:
            return False

    for m in chat_history or []:
        role = getattr(m, "role", "")
        _mid = getattr(m, "id", None)
        if role == "user":
            _thumbs = []
            if getattr(m, "images", None):  # r-131: Qt only where a turn carries images
                from craftwerk.ui_qt.shared.attachments import thumbnail_data_uri
                _thumbs = [t for t in (thumbnail_data_uri(r.get("path", "")) for r in m.images) if t]
            calls.append(
                f"appendUser({_json.dumps(getattr(m, 'content', '') or '')}, "
                f"{_json.dumps(_mid)}, {_json.dumps(_thumbs)});")
        elif role == "assistant":
            content = getattr(m, "content", "") or ""
            thinking = getattr(m, "thinking", None)
            tool_calls_pre = getattr(m, "tool_calls", []) or []
            # patch189: a tool-only turn (no content, no thinking) must NOT
            # open an assistant bubble — startAssistant() with no appendChunk
            # leaves an empty div that renders as a blank 'Read.' stub. The
            # tool containers render via startTool() below regardless. Only
            # open the bubble when there is something to show in it.
            _open_bubble = bool(content) or bool(thinking)
            if _open_bubble:
                if _mid:
                    calls.append(f"window._pendingAssistantId = {_json.dumps(_mid)};")
                calls.append("startAssistant();")
                if thinking:
                    calls.append(f"appendThinkChunk({_json.dumps(thinking)});")
                if content:
                    calls.append(f"appendChunk({_json.dumps(content)});")
                calls.append("finishThinking();")
            if _mid:
                calls.append(
                    f"if(window.stampLastAssistant) "
                    f"window.stampLastAssistant({_json.dumps(_mid)});")
            tool_calls = getattr(m, "tool_calls", []) or []
            for tc in tool_calls:
                tid = getattr(tc, "id", "") or ""
                name = getattr(tc, "name", "?")
                args = getattr(tc, "args", {}) or {}
                calls.append(
                    f"startTool({_json.dumps(tid)}, {_json.dumps(name)}, "
                    f"{_json.dumps(args)});")
            # patch46: if this group ran as a parallel batch, wrap the
            # just-appended .tool divs. startBatch scoops the LAST `count`
            # tool divs, so it must run AFTER the startTool()s above (the
            # live path emits batch_start first, but the JS contract is to
            # scoop already-present divs — see index.html startBatch).
            if _is_batch(tool_calls):
                names = [getattr(tc, "name", "?") for tc in tool_calls]
                calls.append(
                    f"if(window.startBatch) startBatch({len(tool_calls)}, "
                    f"{_json.dumps(names)});")
                calls.append(
                    f"if(window.endBatch) endBatch({len(tool_calls)});")
        elif role == "tool_result":
            tcid = getattr(m, "tool_call_id", "") or ""
            is_err = bool(getattr(m, "is_error", False))
            out = getattr(m, "details", None) or getattr(m, "content", "") or ""
            if tcid and tcid in known_tool_ids:
                calls.append(
                    f"endTool({_json.dumps(tcid)}, {str(is_err).lower()}, "
                    f"{_json.dumps(out)});")
            else:
                # Orphan: parent tool_call was folded into a summary.
                txt = out[:300]
                from craftwerk.ui_qt.shared import theme  # here, so the module itself stays Qt-free
                calls.append(
                    "appendSystem(" + _json.dumps(
                        f"<span style='color:{theme.FG_MUTE}'>\u27f5 (orphaned result) "
                        f"{txt}</span>") + ");")
        elif role == "compaction":
            # patch54a-fix-guarded: read range from the message FIELDS
            # (intrinsic now). CRITICAL: do NOT call load_folded_range here
            # during replay — that was the suspected startup flood. Replay
            # paints the BAR only; folds load lazily on click (patch 52).
            # folded_count is the cheap seq-span estimate; the exact count
            # is corrected when the user expands.
            summary = getattr(m, "summary", "") or ""
            cf = getattr(m, "covers_from_seq", None)
            ct = getattr(m, "covers_to_seq", None)
            fc = 0
            try:
                if cf is not None and ct is not None:
                    fc = max(0, int(ct) - int(cf) + 1)
            except Exception:
                fc = 0
            _stoks = None
            try:
                from agentkern.compaction import estimate_tokens as _est
                _stoks = _est(m)
            except Exception:
                _stoks = None
            calls.append(
                f"if(window.startCompaction) startCompaction({int(fc)});")
            _lvl = getattr(m, "level", 1) or 1
            _payload = {
                "summary": summary,
                "folded_count": int(fc),
                "covers_from_seq": cf,
                "covers_to_seq": ct,
                "summary_tokens": _stoks,
                "level": int(_lvl),
            }
            calls.append(
                f"if(window.endCompaction) endCompaction({_json.dumps(_payload)});")
    # patch807: id->seq map first; _stampId reads it at stamp time
    import json as _j807
    _map807 = {getattr(m, "id", None): getattr(m, "seq", None)
               for m in chat_history if getattr(m, "id", None)}
    calls.insert(0, "window._seqMap807 = " + _j807.dumps(_map807) + ";")
    try:  # 1072b: seed JS drop/keep sets from the store, scoped to THIS history's ids
        from agentkern.session_store import thinking_states as _ts1072
        _hist_ids = set(_map807.keys())
        _st = {k: v for k, v in _ts1072().items() if k in _hist_ids}
        _drop = [k for k, v in _st.items() if v == 0]
        _keep = [k for k, v in _st.items() if v == 1]
        calls.insert(1, "window._droppedThinking1060 = new Set(" + _j807.dumps(_drop) + ");"
                        "window._keptThinking1065 = new Set(" + _j807.dumps(_keep) + ");"
                        "window._pushDroppedThinking && window._pushDroppedThinking();"
                        "window.syncAllThinkStates && setTimeout(window.syncAllThinkStates, 0);")
    except Exception:
        try:
            from craftwerk.ui_qt.shared import global_logs
            import traceback
            global_logs.append("System Log", "[REPLAY] 1072b thinking-state seed FAILED: " + traceback.format_exc(limit=2))
        except Exception:
            import logging; logging.exception("1072b seed failed (log leg too)")
    return calls
