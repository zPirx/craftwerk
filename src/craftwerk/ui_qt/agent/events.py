"""The agent's events, each landed by its _ev_ handler on the main thread."""

import json

from PySide6.QtCore import Slot

from craftwerk.ui_qt.shared import global_logs, theme
from craftwerk.ui_qt.agent.common import HYGIENE_STUBS, _hygiene_chat_line


class EventsMixin:
    """The events part of AgentSessionController."""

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
