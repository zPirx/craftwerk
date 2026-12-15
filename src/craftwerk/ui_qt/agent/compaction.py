"""Compaction and folding: folded ranges, undo and export, the thinking toggles, compact now, distill and roll-up."""

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared.defaults import STRIP_THINKING_DEFAULT
from craftwerk.ui_qt.shared.threads import _IdleCompactionThread, _L2RollupThread
from craftwerk.ui_qt.agent.common import CH_THINKING


class CompactionMixin:
    """The compaction part of AgentSessionController."""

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
