## CHECKOUT 357..361c — 2026-06-08 — Live in-editor diff animation COMPLETE; FRONTIER = persistence/token-desync
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    STILL BROKEN (next session — 3 issues)
           NO TYPING EFFECT. Text spawns all at once; only the highlight sweeps. Grep from README_patches.md -> ## 2026-06-09 — patches 370..373 ADDENDUM
           Live-diff animation SHIPPED. On replace_text/replace_regex the (old,new)
           text rides a NEW ToolResult.live_diff field (NOT details — details stays a
           string; a tuple in details crashed save_turns with "type tuple not supported"
           + UNIQUE-constraint cascade, patch360 reverted). ai_client emits args+live_diff
           on tool_execution_end; the GUI-thread router (agent_controller ~1968) calls
           _fire_live_diff -> workspace.animate_edit -> window.animateEdit (char-diff,
           staggered applyEdits + blue glow). The animateEdit JS lives in
           monaco_editor.html.tpl; it only reaches the running page after "Download Offline
           Monaco" REBUILDS the cached ~/.config/dev_center/cache/monaco.html (the .tpl is
           rendered there via MONACO_EDITOR_TEMPLATE.format). Settings has a "Test live-diff
           (5 edits)" button (agent-free; finds workspace via QApplication.topLevelWidgets).
           Live-view checkbox persists live_diff_view. apply_patch/write_file do NOT animate
           (details=str / no diff) -> §9.
FRONTIER:  PRIORITY ZERO — confirm chat persistence. The 360 crash dropped turns
           ([save_turns] skipped: UNIQUE constraint events.id). 360 is reverted; FIRST
           action is to verify a normal replace_text edit now SAVES and survives reload.
           If turns still drop, that is the only task. THEN: token-counter/file-view desync
           on unload ([UNLOAD] folded but panel + Token Inspector + chat counter don't
           refresh and disagree — a §7 manifest-reconcile regression).
DECISIONS OWED:
           - "New chat" button home: chat panel (RECOMMENDED — chat-lifecycle action) vs
             snapshot panel. Depends on persistence being fixed first.
           - Agent sandbox: confirm whether file_tools._jail just needs a test_agent/ root
             set (RECOMMENDED — gate already exists, §2) vs new machinery. Separate from the
             "agent searches instead of opening the named path" issue, which is PROMPT, not jail.
START:     ./session_start.sh → paste full output. Confirm live_diff field on disk
           (tool_registry:21), _wire_live_diff ABSENT (dead hook gone), schema STILL 31.
GREPS TO PROPOSE:
           # the unload path that mutates but doesn't refresh (the desync)
           grep -nE "UNLOAD|unload|def .*unload|fold.*result" src/dev_center/ui_qt/agent_controller.py
           grep -nE "refresh_active_files|_refresh_token_counter|refresh_token_inspector" src/dev_center/ui_qt/agent_controller.py
           # does unload call the refresh trio the other mutators call?
           # persistence: where save_turns writes + the UNIQUE events.id path
           grep -nE "def save_turns|events.id|UNIQUE|append_event" src/dev_center/core/session_store.py src/dev_center/core/store_db.py
           # the jail root for the sandbox
           grep -nE "_jail|jail_root|project_root|write_authority" src/dev_center/core/file_tools.py
CONCEPTS TO GREP:
           context-management.md §7 (manifest reconcile, the desync invariant);
           append-only-spine.md §0.2 (the carve-out — relevant if persistence touches delete).
PATCH-LOG RANGE:
           README_patches blocks 357..361c (this session).
PRESET (≤4 files):
           docs/ROADMAP_V10.md, src/dev_center/ui_qt/agent_controller.py (unload + refresh trio),
           src/dev_center/core/session_store.py (save_turns), src/dev_center/core/file_tools.py (jail).
DO-NOT:    - NEVER put a tuple/non-str in ToolResult.details — it reaches save_turns and
             crashes the write (the 360 scar). Use a dedicated field.
           - Live-diff requires the cached monaco.html rebuilt after any .tpl change —
             "Download Offline Monaco" re-renders it; editing the .tpl alone is invisible.
           - Don't run the agent on the real repo until the sandbox jail-root is set — it
             searched/edited the wrong files in docs/ this session.
ACTED ON USER_TODO:
           Live-diff "magic tool" SHIPPED (still in USER_TODO — human deletes it, §9).
           New items raised by human: agent sandbox folder, "new chat" button, persistence
           bug — all filed to FRONTIER/DECISIONS above.     
     
     
     
     
