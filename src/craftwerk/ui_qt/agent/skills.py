"""The agent's skills: the skill folder watcher, the skill panel, skill installs and folds."""

from pathlib import Path


class SkillsMixin:
    """The skills part of AgentSessionController."""

    # --- patch493: skills filesystem watcher ------------------------------
    def _ensure_skill_watcher(self):
        """Lazy init (s16 scar). Watches project skills + pending_skills:
        dirs (add/remove) AND each SKILL.md (edits)."""
        if getattr(self, "_skill_watcher", None) is not None:
            return
        try:
            from PySide6.QtCore import QFileSystemWatcher, QTimer
            self._skill_watcher = QFileSystemWatcher(self)
            self._skill_watch_timer = QTimer(self)
            self._skill_watch_timer.setSingleShot(True)
            self._skill_watch_timer.setInterval(300)
            self._skill_watch_timer.timeout.connect(self._skill_watch_fire)
            self._skill_changed = set()
            self._skill_watcher.fileChanged.connect(self._on_skill_fs_changed)
            self._skill_watcher.directoryChanged.connect(self._on_skill_fs_changed)
            self._rebuild_skill_watch_set()
        except Exception:
            import logging
            logging.exception("patch493: skill watcher init failed")

    def _skill_watch_roots(self):
        roots = []
        try:
            from agentkern.config import project_data_dir
            base = project_data_dir(Path(str(self._project_root())))
            for d in (base / "skills", base / "pending_skills"):
                if d.is_dir():
                    roots.append(d)
        except Exception:
            pass
        return roots

    def _rebuild_skill_watch_set(self):
        w = getattr(self, "_skill_watcher", None)
        if w is None:
            return
        try:
            want = set()
            for d in self._skill_watch_roots():
                want.add(str(d))
                for f in d.glob("*/SKILL.md"):
                    want.add(str(f))
                for sub in d.iterdir():
                    if sub.is_dir():
                        want.add(str(sub))  # catch SKILL.md create/delete
            have = set(w.files()) | set(w.directories())
            if have - want:
                w.removePaths(sorted(have - want))
            if want - have:
                w.addPaths(sorted(want - have))
        except Exception:
            import logging
            logging.exception("patch493: skill watch-set rebuild failed")

    def _on_skill_fs_changed(self, path):
        try:
            self._skill_changed.add(str(path))
        except Exception:
            pass
        try:
            import os
            w = self._skill_watcher
            if os.path.exists(path) and path not in (set(w.files()) | set(w.directories())):
                w.addPath(path)  # replace-on-save re-add
        except Exception:
            pass
        try:
            self._skill_watch_timer.start()
        except Exception:
            pass

    def _skill_watch_fire(self):
        try:
            from craftwerk.ui_qt.shared import global_logs
            changed = sorted(getattr(self, "_skill_changed", set()) or [])
            self._skill_changed = set()
            names = sorted({Path(p).parent.name if p.endswith("SKILL.md")
                            else Path(p).name for p in changed})
            if names:
                global_logs.append("System Log",
                    "[SKILLS] changed on disk: %s - store/panel refreshed. "
                    "Note: an ACTIVE span keeps its injected body; the next "
                    "use_skill picks up the new bytes." % ", ".join(names))
            self._rebuild_skill_watch_set()  # new/removed folders + re-adds
            self.refresh_skill_panel()
            sp = getattr(getattr(self, "window", None), "skill_store_panel", None)
            if sp is not None:
                sp.refresh()
        except Exception:
            import logging
            logging.exception("patch493: skill watch-fire failed")
    # --- end patch493 ------------------------------------------------------

    def refresh_skill_panel(self):
        panel = getattr(self, "skill_panel", None)
        if panel is not None:
            try:
                panel.refresh()
            except Exception:
                pass

    def skill_meta(self, name):
        """patch199b: resolve a skill by name -> {warnings, path, has_scripts,
        write_authority} for the panel's inspect/editor actions. {} on miss."""
        from agentkern.skills import discover_skills
        try:
            proot = getattr(self.window, "project_path", None)
            for s in discover_skills(Path(proot) if proot else None):
                if s.name == name:
                    return {"warnings": list(getattr(s, "warnings", []) or []),
                            "path": str(s.path),
                            "has_scripts": bool(getattr(s, "has_scripts", False)),
                            "write_authority": s.write_authority}
        except Exception:
            pass
        return {}

    def open_skill_in_editor(self, name):
        """patch199b: load a skill's SKILL.md into the Monaco editor tab."""
        meta = self.skill_meta(name)
        p = meta.get("path")
        if not p:
            return
        try:
            self.window.workspace.load_script(Path(p))
            self.window.central_tabs.setCurrentWidget(self.window.workspace)
        except Exception:
            pass

    def inspect_skill(self, name):
        """patch199b: ask the agent to inspect (and optionally repair) a skill.
        Injects a prompt into the chat input + sends via the one send path. The
        prompt names the skill, lists any soft-validation warnings, and REQUIRES
        a backup before any edit (the always-available repair affordance)."""
        meta = self.skill_meta(name)
        p = meta.get("path", "(unknown path)")
        warns = meta.get("warnings", [])
        lines = [f"Inspect the skill '{name}' (file: {p}).",
                 "Explain what it does and how it is meant to be used."]
        if warns:
            lines.append("It has these validation warnings: "
                         + "; ".join(warns) + ".")
            lines.append("If I ask you to fix them, FIRST copy the file to "
                         f"{p}.bak, then edit the original.")
        prompt = " ".join(lines)
        try:
            box = self.window.chat_panel.input_box
            box.setPlainText(prompt)
            self.send_message()
        except Exception:
            pass

    def pending_skill_installs(self):
        """patch456: pending_tasks kind='skill_install' for the Skill store."""
        from agentkern import store_db as _db
        import json as _j
        out = []
        try:
            c = _db.connect()
            for r in _db.list_pending_tasks(c, kind="skill_install"):
                try:
                    p = _j.loads(r["payload_json"]) or {}
                except Exception:
                    p = {}
                r["name"] = p.get("name") or p.get("skill") or "(unknown)"
                r["payload"] = p
                out.append(r)
        except Exception:
            pass
        return out

    def install_skill(self, name):
        """patch456: HUMAN approval path - the button IS the approval.
        install_pending_skill does its own task bookkeeping."""
        from agentkern.skills import install_pending_skill
        return install_pending_skill(self.window.project_path, name)

    def discard_skill_install(self, event_id):
        """patch456: status flip ONLY - staged folder stays (rm is human)."""
        from agentkern import store_db as _db
        c = _db.connect()
        _db.set_pending_task_status(c, event_id, "dismissed")
        c.commit()

    def skill_spans_rows(self):
        """patch194b: thin pass-through to session_store.skill_spans for the
        Workshop skill panel (panel never touches the store directly)."""
        from agentkern import session_store as _store
        try:
            return _store.skill_spans(self.chat_session_id)
        except Exception:
            return []

    def force_fold_skill(self):
        """patch194b: end the active skill from the UI. SAME effect as
        EndSkillTool (one algorithm): clear the live active_skill marker AND
        append a skill_end spine event so the span closes. Best-effort."""
        from agentkern import session_store as _store
        try:
            svc = getattr(getattr(self, "agent_thread", None), "service", None)
            loop = getattr(svc, "loop", None)
            ctx = getattr(loop, "ctx", None)
            if isinstance(ctx, dict):
                ctx["active_skill"] = None
        except Exception:
            pass
        try:
            spans = _store.skill_spans(self.chat_session_id)
            if not any(s.get("active") for s in (spans or [])):
                from craftwerk.ui_qt.shared import global_logs
                global_logs.append("System Log",
                    "[SKILL] force_fold: no active span; skip skill_end.")
                return
        except Exception:
            pass  # if the reader fails, fall through (old behavior)
        try:
            c = _store.connect()
            try:
                _store.append_event(c, "session", "skill_end",
                                    self.chat_session_id)
                c.commit()
            finally:
                c.close()
        except Exception:
            pass
