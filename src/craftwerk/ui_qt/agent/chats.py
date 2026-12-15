"""Chat sessions: snapshots, clear, new, switch and list, persisting, and replaying a chat into the view with its
turn actions."""

from PySide6.QtCore import Slot

from craftwerk.ui_qt.bridge import _CompactionBridge
from craftwerk.ui_qt.shared import theme


class ChatsMixin:
    """The chats part of AgentSessionController."""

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
        _fresh_bridge = getattr(self, "_web_bridge", None) is None
        if getattr(self, "_web_bridge", None) is None:
            self._web_bridge = _CompactionBridge(self)
        if getattr(self, "_web_channel", None) is None:
            self._web_channel = QWebChannel()
            self._web_channel.registerObject("craftwerk", self._web_bridge)
        page.setWebChannel(self._web_channel)
        from agentkern import debug as _dbg
        _dbg.log("bridge", f"web channel attached (fresh_bridge={_fresh_bridge}, page={id(page)}).")
