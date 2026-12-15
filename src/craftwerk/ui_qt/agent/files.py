"""Files in the agent's context: the re-read after a turn, the active-files list, the context file watcher, and
staging, unloading, reloading, evicting and restoring a file."""

from PySide6.QtCore import Slot

from craftwerk.ui_qt.shared import read_cap as _read_cap
from craftwerk.ui_qt.shared.threads import _StoreScanThread


class FileContextMixin:
    """The files part of AgentSessionController."""

    def _run_finish_tail(self):
        """Run the tail of a turn: each dedup scans the store on a worker and applies on the GUI thread, re-reads before
        skill bodies, and the panels refresh last, since each step reads what the one before it left. Never raises."""
        try:
            self._finish_reread_scan()
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log", f"[TAIL] start failed: {_e}")
            self._finish_tail_done()

    def _finish_reread_scan(self):
        """Scan for stale re-reads on a worker thread."""
        from agentkern import session_store as _store
        sid = self.chat_session_id
        th = _StoreScanThread(lambda: _store.loaded_files_in_context(sid))
        th.scanned.connect(self._finish_reread_apply)
        self._tail_thread = th
        th.start()

    @Slot(object)
    def _finish_reread_apply(self, rows):
        """On the GUI thread: evict the older live reads of each path, grey them, then start the skill-body scan."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:  # a bubble stamped before its turn was saved gets its data-seq now
            import json
            _pairs1068 = _store.recent_id_seq_pairs(self.chat_session_id, limit=30)
            if _pairs1068:
                self.window.chat_panel.web_view.page().runJavaScript(
                    "(function(m){window._seqMap807=Object.assign(window._seqMap807||{},m);"
                    "document.querySelectorAll('[data-turn-id]:not([data-seq])').forEach(function(el){"
                    "var s=window._seqMap807[el.getAttribute('data-turn-id')];"
                    "if(s!=null)el.setAttribute('data-seq',s);});})("
                    + json.dumps(dict(_pairs1068)) + ");")
        except Exception:
            import logging; logging.exception("seq backfill failed")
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
            # an eviction here changes the file view and the inspector too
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
        """Scan for stale skill-body spans on a worker thread; on the GUI thread the scan blocked 192 ms."""
        from agentkern import session_store as _store
        sid = self.chat_session_id
        th = _StoreScanThread(lambda: _store.stale_skill_body_spans(sid))
        th.scanned.connect(self._finish_skill_apply)
        self._tail_thread = th
        th.start()

    @Slot(object)
    def _finish_skill_apply(self, stale):
        """On the GUI thread: drop the stale skill-body spans, grey them, then run the final panel refreshes."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        if stale:
            try:
                _n, aff_all = _store.drop_skill_spans(stale, self.chat_session_id)
                if _n > 0:
                    global_logs.append("System Log",
                        "[SKILL-DEDUP] dropped %d stale skill-body span(s)" % len(stale))
                    try:
                        import json
                        panel = getattr(self.window, "chat_panel", None)
                        if panel is not None and aff_all:
                            page = panel.web_view.page()
                            _calls = ";".join(
                                "if(window._greyTurn) _greyTurn(%s)" % json.dumps(str(_e))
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
        """On the GUI thread: refresh the panels once, after both dedups settled; a hidden panel skips its refresh."""
        try:
            self.refresh_active_files()
        except Exception:
            pass
        try:
            self.refresh_skill_panel()  # once per turn, never per tool
        except Exception:
            pass
        try:
            self.refresh_token_inspector()  # once per turn, never per tool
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
        """Grey and close the evicted tool containers in place, by their tool_result ids; a full replay here would trip
        the _MAX_REPLAYS guard."""
        try:
            import json as _json
            panel = getattr(self.window, "chat_panel", None)
            if panel is None:
                return
            page = panel.web_view.page()
            _tc537 = self._tcids_for_turn_ids(turn_ids)
            from agentkern.debug import log
            log("evict", "push: %d turn_ids -> tcids=%s" % (len(turn_ids), _tc537))
            for tcid in _tc537:
                page.runJavaScript(
                    "if(window.markToolEvicted) markToolEvicted(%s, %s);"
                    % (_json.dumps(str(tcid)), _json.dumps(str(stub))))
        except Exception as _e:
            from craftwerk.ui_qt.shared import global_logs
            global_logs.append("System Log",
                "[REREAD] view repaint failed: %s" % _e)

    def _push_restored_to_view(self, turn_ids):
        """Un-grey restored containers in place with their bytes, the inverse of _push_evicted_to_view."""
        try:
            import json as _json
            from agentkern.store_db import connect
            panel = getattr(self.window, "chat_panel", None)
            if panel is None:
                return
            page = panel.web_view.page()
            c = connect()
            try:
                for tid in turn_ids:
                    row = c.execute(
                        "SELECT tool_calls_json, content FROM chat_turns "
                        "WHERE event_id=? AND COALESCE(in_context,1)=1",  # only a live row has a node to un-grey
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
        """'unchanged', 'stale' or 'missing': the newest in-context read of path against the disk, both cut at the read
        cap. The refresh skip and the stale marker read this one answer."""
        from agentkern import store_files as _sf
        s = self.window.app_config.settings
        max_chars = _read_cap.cap_chars(s)  # the dial, else half the window
        return _sf.disk_delta(str(path), self.chat_session_id, max_chars,
                              self._project_root())

    def reread_stale_files(self):
        """Re-read every file marked stale, and no other."""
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
            try:  # one bulk pass: a connection per row cost about 130 ms each
                from agentkern import store_files
                _s546 = self.window.app_config.settings
                _delta546 = store_files.disk_deltas(
                    _act546, self.chat_session_id,
                    _read_cap.cap_chars(_s546),
                    self._project_root())
            except Exception as _de:
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("System Log", "[ROWS] bulk delta failed: %s" % _de)
        for rec in rows:
            rec["car"] = car.get(rec.get("path"))
            if rec.get("status") == "active":
                rec["stale"] = (_delta546.get(str(rec.get("path"))) == "stale")
        return rows

    def refresh_active_files(self):
        # a click, a watch event and the debounce often land within 60 ms; only the last runs the pass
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
        """Compute the rows on a worker thread, since the GUI thread never reads the store; _af_seq drops a superseded
        result, and the rows compute in line when no thread starts."""
        panel = getattr(self, "active_files_panel", None)
        if panel is None:
            return
        try:
            self._af_seq = getattr(self, "_af_seq", 0) + 1
            _my = self._af_seq
            th = _StoreScanThread(self.active_files_rows)
            th._cw_seq = _my
            th.scanned.connect(self._on_af_scanned)
            th.start()
        except Exception:
            try:
                panel.refresh()
                self._rebuild_ctx_watch_set()
            except Exception:
                pass

    def _on_af_scanned(self, rows):
        # a bound slot, so Qt queues it to the GUI thread; the seq rides on the sender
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

    def refresh_file_manual(self, path):
        """Re-read path: fold its earlier reads out of the context and load fresh bytes, so the agent holds one current
        copy."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:
            if self._disk_delta(path) == "unchanged":
                global_logs.append("System Log",
                    f"[REFRESH] {path}: unchanged on disk - kept in-context copy (no fold/stage).")
                return
            # fold the current in-context result(s) for this path first so
            # the stale copy stops counting / being read.
            old = _store.tool_result_ids_for_path(
                path, self.chat_session_id)
            if old:
                from agentkern import store_files
                _pair539 = store_files.parent_call_ids_for_results(
                    old, self.chat_session_id)  # the call folds with its result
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
        """Put a file from the explorer or a preset into the context as a read: with load its bytes up to the read cap,
        without it a folded stage and a note that the file is available."""
        from agentkern import session_store as _store
        from agentkern.file_tools import read_file
        from craftwerk.ui_qt.shared import global_logs
        try:
            proot = self._project_root()
            s = self.window.app_config.settings
            max_chars = _read_cap.cap_chars(s)  # the dial, else half the window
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
        """Unload a file: its results are evicted to a stub, their containers grey, and the call-result pair stays
        whole, so a reload restores it."""
        from agentkern import session_store as _store
        from craftwerk.ui_qt.shared import global_logs
        try:
            tids = _store.tool_result_ids_for_path(
                path, self.chat_session_id)
            if not tids:
                global_logs.append("System Log",
                    f"[UNLOAD] nothing loaded for {path}.")
                return
            n = _store.evict_turns(tids, self.chat_session_id,
                stub="unloaded by user - bytes reclaimed, recoverable")
            self._push_evicted_to_view(tids, "unloaded - bytes reclaimed")
            # the service still holds the messages from before the unload; without it the counter reads chat_history
            self.service = None
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[UNLOAD] evicted {n} result(s) for {path} (recoverable).")
            self.refresh_active_files()
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()
            except Exception:
                pass
            try:
                _ssp569 = getattr(getattr(self, "window", None), "skill_store_panel", None)
                if _ssp569 is not None:
                    _ssp569.refresh()  # directly: the debounced refresh skips skills while no run is live
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[UNLOAD] failed for {path}: {_e}")

    def reload_file_manual(self, path):
        """Bring the newest read of a file back into the context, whether it was folded or evicted; a staged file
        reloads too."""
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
            newest = self._newest_result_for_path(path)  # only the newest copy of the file returns
            targets = [newest] if newest in targets else []
            if not targets:
                global_logs.append("System Log",
                    f"[RELOAD] the newest read of {path} is already in context, or there is none.")
                return
            _n544 = _store.restore_evicted(targets, self.chat_session_id)
            self._push_restored_to_view(targets)
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[RELOAD] restored {_n544} result(s) for {path}"
                + ("" if _n544 else " - its newest read is folded under a summary") + ".")
            self._on_tool_end_refresh("")  # a manual change takes the debounced refresh a tool takes
            self.refresh_active_files()
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()
            except Exception:
                pass
            try:
                _ssp569 = getattr(getattr(self, "window", None), "skill_store_panel", None)
                if _ssp569 is not None:
                    _ssp569.refresh()  # directly: the debounced refresh skips skills while no run is live
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[RELOAD] failed for {path}: {_e}")

    def _fire_live_diff(self, name, args, details):
        """Animate an edit in the diff view on tool_execution_end; replace_text and replace_regex carry (old, new), and
        apply_patch, whose details are a string, animates nothing."""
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
        """Open a context-files row in the workspace editor."""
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
            self._push_evicted_to_view(tids, stub)
            # mirror into the live history so the next turn assembly agrees
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[EVICT] manual: evicted {n} result(s) for {path}.")
            self._on_tool_end_refresh("")  # a manual change takes the debounced refresh a tool takes
            # the file view follows the eviction; without it an unload left the view out of step
            try:
                self.refresh_active_files()
            except Exception:
                pass
            # the context shrank: the counter estimates now, and the next turn's server count corrects it
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()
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
            newest = self._newest_result_for_path(path)  # only the newest copy of the file returns
            targets = [newest] if newest in targets else []
            if not targets:
                return
            _n544 = _store.restore_evicted(targets, self.chat_session_id)
            self._push_restored_to_view(targets)
            try:
                self.chat_history = _store.load_active_context(
                    self.chat_session_id)
            except Exception:
                pass
            global_logs.append("System Log",
                f"[EVICT] manual: restored {len(targets)} result(s) for {path}.")
            try:
                self._refresh_token_counter(use_server_exact=False)
            except Exception:
                pass
            try:
                self.refresh_token_inspector()
            except Exception:
                pass
        except Exception as _e:
            global_logs.append("System Log",
                f"[EVICT] manual restore failed for {path}: {_e}")
