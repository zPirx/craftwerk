## CHECKOUT 403..409 - 2026-06-10 - V11 restructure; frontier = G1 sandbox jail
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    V10 frozen -> docs/legacy/; ROADMAP_V11 + READ_FIRST rewritten
           (artifacts). New: Phase G (security/openness), F6-F9 (MCP-first
           plugins, blind-DOM web, diagnostics, prompt diet), s0.2 redaction
           = supersede+delete, s0.4 privacy identity. Hygiene closed: 403/403b
           back-edge + docstring-import scar, 404 rollup invoke-assert at step
           zero, 405 core.md span/intent/one-reply, 406 agent_instructions
           rewrite + interim guardrail, 409 concept sync (all stamps 406).
           387/383 retest CLOSED live. USER_TODO reset (archive in legacy).
FRONTIER:  G1 sandbox jail - ONE pre-execution interceptor EXTENDING the
           existing gate (never a second): pure policy module first (default-
           deny writes outside project root; embedded default test_agent/ +
           .dev_center/), then wire into the gate, then adversarial poke.
DECISIONS OWED: license (G4, PARKED); G3 stage-2 encryption = design-lock later.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "_jail" src/dev_center/core/file_tools.py
           grep -n "agent_mode\|write_authority" src/dev_center/core/file_tools.py src/dev_center/core/tool_registry.py | head -20
           grep -n "workdir" src/dev_center/core/tool_registry.py
CONCEPTS TO GREP:
           skill-system.md s4.2 (the ONE gate - disk mechanism);
           engineering-lessons.md s5.13-5.18 (fresh); ROADMAP_V11 s8-G1 spec.
PATCH-LOG RANGE:
           README_patches block 403..409
PRESET (<=4 files):
           docs/ROADMAP_V11.md, src/dev_center/core/file_tools.py,
           src/dev_center/core/tool_registry.py, docs/USER_TODO.md
DO-NOT:    - G1 EXTENDS the one gate; a second gate is a s7 violation.
           - V11/READ_FIRST are ASCII-only; keep them that way.
           - session_start.sh self-asserts rollup; if its INVOKE-CHECK 403
             block fails, that IS the bug - do not patch around it.
           - In-app Restart does NOT reload Python (true relaunch only).
ACTED ON USER_TODO:
           inbox was reset by the human this checkout; all prior live items
           carried into V11 s8/s9 (tagged #N); parked #2/#42 archive-only.
## CHECKOUT 392..402 — 2026-06-10 — compaction-bar UX + L2 root-cause closed; PRIORITY ZERO CLOSED
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this -> §11 WINS; fix this baton before building.

STATUS:    PRIORITY ZERO persistence CONFIRMED (turns survived relaunch; 383
           echo-trust seen live). THE L2 failure root-caused: missing
           `import json as _json` in store_compaction (399, the 335/336 class
           again — found via headless probe, stubbed LLM). Bar closes on error
           (394), L2 styled at birth (397), real token counts (397/400), button
           sum (398), in-place birth + superseded-bar removal (401), braille/
           decimal chrome (392/393/395/396). session_start self-activates venv.
FRONTIER:  1. text-edit skill NO-THINK retest (the unpaid half of 387);
           2. store_compaction<->session_store decouple (TWICE-due) + §11
              rollup_summaries invoke-assert; 3. core.md post-tool one-liner;
           THEN Token-Inspector polish cluster (§9, 7 user items) / harness
           ladder (sandbox jail -> verify-run).
DECISIONS OWED: none (inspector grey-state -> tooltip AGREED; bar-tooltip-not-
           label for #10 AGREED).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "suspend" src/dev_center/ui_qt/components/chat.py
           sed -n '120,165p' src/dev_center/core/session_store.py   # _message_from_row + _serialize_tool_calls bodies (decouple)
           grep -n "_json\." src/dev_center/core/store_compaction.py
CONCEPTS TO GREP:
           engineering-lessons.md (owes 5 entries: 383/384/386 set + 394 error-
           paths-close-UI-state + 399 invoke-the-keystone);
           context-management.md (owes L2 mechanics 397-401).
PATCH-LOG RANGE:
           README_patches block 392..401 (+402 = roadmap checkout, no behavior).
PRESET (<=4 files):
           docs/ROADMAP_V10.md, src/dev_center/ui_qt/assets/chat_render.js,
           src/dev_center/core/store_compaction.py, docs/USER_TODO.md
DO-NOT:    - In-app Restart does NOT reload Python — true relaunch only.
           - .tpl/Monaco changes invisible until Download-Offline-Monaco rebuild.
           - Never import store_compaction before session_store until decoupled.
           - grep assets/ with --exclude="*.min.js" (vendor noise).
ACTED ON USER_TODO:
           live-diff + agent-discipline items verified live this session (bare-
           edit half); compaction UX items shipped 392-401; the human deletes.
## CHECKOUT 386..389 — 2026-06-09 — live-diff race fixed + thinking router; RETEST is the frontier
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this -> §11 WINS; fix this baton before building.

STATUS:    Live-diff mangle ROOT-CAUSED + fixed (386: non-coalesced watcher debounce
           -> load_script mid-typewriter; live-verified). Thinking router shipped
           (387: skill frontmatter thinking: off -> enable_thinking=False +
           0.7/0.8 preset; 388: 6 skills off, path-conv dedup, text-edit skill).
FRONTIER:  RETEST in a real session (true relaunch): (a) translate-paragraph via
           text-edit — expect NO thinking trace, one surgical replace_text,
           echo-trust, no write_file; (b) bare edit (no skill) still thinks —
           if the agent rarely self-enters skills, add a core.md routing hint;
           (c) live-diff: agent edit + external sed animate ONCE. THEN §9
           PRIORITY ZERO persistence confirm, then ROADMAP §8 order.
DECISIONS OWED: none.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "thinking" src/dev_center/core/skills.py
           grep -n "_skill_sampling" src/dev_center/core/ai_client.py
           grep -n "_reload_pending\|_cancel_live_typing\|live_diff_cap" src/dev_center/ui_qt/components/workspace.py
CONCEPTS TO GREP:
           skill-system.md (owes: thinking-routing section, 387/388) ;
           engineering-lessons.md (owes: per-signal debounce lesson, 386 + the
           383/384 entries still unpaid).
PATCH-LOG RANGE:
           README_patches blocks 386..388 (389 = checkout, no behavior).
PRESET (<=4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/ai_client.py,
           src/dev_center/ui_qt/components/workspace.py, docs/USER_TODO.md
DO-NOT:    - In-app Restart does NOT reload Python — true relaunch only.
           - Never lower temperature for thinking-mode runs (0.3 WAS the 384 bug);
             0.7/0.8 is the NON-thinking preset only.
           - Do not claim bare (skill-less) edits are non-thinking — they are not.
ACTED ON USER_TODO:
           none (two user-reported bugs logged to ROADMAP §9: preset-on-restart
           explorer selection; export.txt selected-files tree).
NEXT AFTER RETEST (logged ROADMAP §9 "Agent-eval cluster", patch390):
           (a) agent regression harness — canned tasks assert trace shape, retest
           trace = first case; (b) no-think heuristic for skill-less edit turns
           (only if agent doesn't self-enter skills); (c) `trace` debug channel
           (thinking tokens / tool seq / re-reads per turn).
NEXT GOAL (decided this session, ROADMAP §9 "Harness-stability skill cluster"):
           make the agent self-verifying. Order: 1. PRIORITY ZERO persistence +
           pip install pytest-qt (guard currently INERT) -> 2. retest 387 ->
           3. sandbox jail -> 4. verify-run skill (edit->test->fix loop) ->
           5. eval harness -> 6. git-ops + code-debug skills. Curation-policy
           ladder + restore-fork semantics logged as design stubs (§9).

## CHECKOUT 383..385 — 2026-06-09 — Agent loop discipline + Qwen sampling fix; RETEST pending
BATON IS A CLAIM. Run ./session_start.sh (SS11) FIRST.
SS11 contradicts this -> SS11 WINS; fix this baton before building.

STATUS:    Problem B CLOSED at code level. The captured thinking trace showed the ~1min
           loss was ~80% reasoning churn ("Done. Wait."), not re-reads. Roots: (1)
           stream_llama hardcoded temperature 0.3 — Qwen3 thinking mode loops under
           near-greedy sampling -> 384 sends Qwen-spec sampling (options-overridable),
           drops dead thinking_budget_tokens; models YAML presence_penalty -> 1.0. (2) no
           after-edit ground truth -> 383: core.md Edit-state discipline + rules-1/2
           scope note, shell-sed-edit skill, replace_text changed-region echo.
           convert_to_llm was ALREADY thinking-clean — history feedback was a false lead.
FRONTIER:  RETEST the loop fix in a real session: restart llama-server (picks up YAML),
           TRUE app relaunch (in-app Restart does not reload Python). Rerun the
           sed-translation test: expect short thinking, no "Done. Wait." spirals, agent
           citing the replace_text echo instead of re-reading. THEN back to ROADMAP SS8
           order — or SS9 PRIORITY ZERO persistence confirm if still open.
DECISIONS OWED: none (auto-reload dirty-buffer guard stays parked in SS9).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "Edit-state discipline" src/dev_center/core/prompts/core.md
           grep -n "presence_penalty" src/dev_center/core/ai_client.py
           ls src/dev_center/core/skills/shell-sed-edit/
CONCEPTS TO GREP:
           engineering-lessons.md — owes 3 entries: greedy-sampling thinking loops;
           smoke must not match its own comment; sampling-before-architecture.
PATCH-LOG RANGE:
           README_patches blocks 383..384 (385 = checkout/roadmap, no behavior).
PRESET (<=4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/ai_client.py,
           src/dev_center/core/prompts/core.md, docs/USER_TODO.md
DO-NOT:    - In-app Restart does NOT reload patched Python — true relaunch only.
           - Never lower temperature for "deterministic" agent runs — 0.3 WAS the bug.
           - replace_regex/apply_patch have no echo yet; do not claim they do.
ACTED ON USER_TODO:
           agent sed/grep re-read discipline — root-caused + fixed (383/384), retest
           pending. Item stays; the human deletes it (SS9).

## CHECKOUT 374..382 — 2026-06-09 — Live-diff typewriter + external-change animation COMPLETE; FRONTIER = agent re-read loop (Problem B)
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    Live-diff is now genuinely DONE. 379 = word-level per-region TYPEWRITER
           (token LCS -> changed regions, deleted + retyped char-by-char BACK-TO-FRONT
           so offsets never drift; the original 357-373 corruption was ALWAYS forward
           application). 377 reentrancy guard (_dcTypeTimer/_dcTypeFinal snap-to-final
           on interrupt) killed the "ive six seven" fragment bug. 380 QFileSystemWatcher
           reloads the open buffer on external disk change; 381 diffs old-buffer vs
           new-disk through the SAME typewriter so a shell sed / agent edit ANIMATES in
           place. Settings UI: 3-col checkboxes, live "N ms/char" label, Download Monaco
           green+bold text-only leftmost in the reset row, auto-reload after download
           (no more untick/tick), revert-sel toggle removed (restore now always-on).
           378 was REVERTED (set-final+glow-only regressed to 370's no-typing bug).
FRONTIER:  PROBLEM B — the agent re-reads the whole file after its OWN sed and re-runs
           the entire reasoning chain (~1min wasted). It's an INSTRUCTIONS fix in
           core/prompts/core.md, NOT code. The user will paste the agent's THINKING
           TRACE first thing next session — do NOT write the rule before seeing it; the
           loop-trigger (distrust of context vs missing edit-confirmation) decides the
           exact language. Hypothesis: core.md lacks a rule like "after an edit a narrow
           grep is authoritative; prior-read + the edit you made = current state; do not
           re-read whole files; only re-read on an unexpected grep."
DECISIONS OWED:
           - core.md grep/sed discipline wording — defer until the thinking trace is seen.
           - Auto-reload dirty-buffer guard: skip (agent-edits-disk is the common case,
             RECOMMENDED) vs add a dirty check before clobbering unsaved Monaco edits.
START:     ./session_start.sh → paste full output. Confirm schema STILL 31; live-diff
           patches 374-381 on disk; patch382 = roadmap checkout only.
GREPS TO PROPOSE:
           # the agent system prompt + where file/shell tool results return
           sed -n '1,80p' src/dev_center/core/prompts/core.md
           grep -nE "sed|grep|re-read|reread|verify|after.*edit|whole file" src/dev_center/core/prompts/core.md
           # how shell/edit tools report back to the agent (does it even get a confirm?)
           grep -nE "def run_shell|def replace_text|def apply_patch|return.*result|stdout" src/dev_center/core/tool_registry.py
CONCEPTS TO GREP:
           engineering-lessons.md §4 (probe-first / one-algorithm — the back-to-front
           lesson belongs here as a new entry: multi-edit animation safe IFF descending offset).
           skill-system.md (if the discipline becomes a skill rather than core.md prose).
PATCH-LOG RANGE:
           README_patches blocks 374..381 (382 = checkout/roadmap, no behavior).
PRESET (≤4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/prompts/core.md,
           src/dev_center/core/tool_registry.py, docs/USER_TODO.md
DO-NOT:    - Do NOT write the core.md rule before seeing the agent thinking trace — the
             user is bringing it; the loop-trigger dictates the wording.
           - Live-diff .tpl changes are invisible until "Download Offline Monaco" rebuilds
             the cached monaco.html (the standing scar).
           - Never "set authoritative then glow" — that path has NO typing (378 scar).
           - Multi-edit text animation MUST be back-to-front (descending offset).
ACTED ON USER_TODO:
           Live-diff "magic tool" fully landed incl. external-change animation (still in
           USER_TODO — human deletes it, §9). Settings-UI cleanup + Download-Monaco
           auto-reload shipped. New item raised: agent sed/grep re-read discipline (filed
           to FRONTIER above).

<!-- The baton. The TOP entry is the next session's handoff. Newest entry is
     PREPENDED to the top (the human reads it without scrolling). Format is locked in
     READ_FIRST_CLAUDE §12. Every baton is a CLAIM — ./session_start.sh §11 reconcile
     overrides it. grep "^## CHECKOUT" for every baton, newest first. -->

     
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
     
     
     
     
## CHECKOUT 349..355 — 2026-06-08 — B1 Snapshots COMPLETE; FRONTIER = live in-editor diff animation
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    B1 Snapshots fully COMPLETE (backend 339-348 + panel 349-355). Shipped this
           session: Snapshots tab (list/detail/create/restore), the suppressible confirm()
           helper (per-key 'don't ask again' + rich-text Learn-more links), the product
           help system (docs/help/ corpus + Library tab markdown viewer + popup→help loop),
           a design+persistence pass (thin grey-blue splitter handles, persisted split sizes
           + nav expand-state via app_config), and a ui-theming SKILL.md. Two corpora kept
           separate: docs/help/ = product help; docs/concepts/ = dev-process (deliberate).
FRONTIER:  Live in-editor diff animation (PULLED FORWARD from Phase B — the "magic tool").
           On an agent edit (ReplaceTextTool/ApplyPatchTool/ReplaceRegexTool), animate the
           change INSIDE the Monaco editor: highlight old_str span, morph to new_str in place,
           so the human WATCHES the edit — not only the static side-by-side Diff Panel (which
           already exists at central_tabs '⚖️ diff'). Foundations PRESENT: the edit engine
           (anchor-replace = same as the patch system) already computes {old_range,new_text};
           Monaco supplies createDiffEditor + decoration/inline-decoration APIs + CSS
           transition. DESIGN LOCK: Python tool pushes {old_range,new_text} via window.*; JS
           does ONLY the decoration animation — the §6 render-seam stays intact, NO logic in JS.
DECISIONS OWED: (1) animation style — highlight-and-swap in the live editor vs. a transient
           inline diff decoration; (2) does it fire in the editor tab, the diff tab, or both;
           (3) fallback when the edited file isn't the open buffer.
START:     ./session_start.sh → paste full output. Confirm B1 panel on disk (SnapshotsPanel
           in main_window central_tabs), help/Library present, schema STILL 31 (no bump).
GREPS TO PROPOSE:
           # the edit engine that already computes the range (reuse, don't rebuild)
           grep -nE "class (ReplaceTextTool|ApplyPatchTool|ReplaceRegexTool)" src/dev_center/core/tool_registry.py
           grep -nE "old_str|new_str|old_range|new_text" src/dev_center/core/tool_registry.py | head
           # the window.* seam + Monaco editor host
           grep -nE "createDiffEditor|monaco|decoration|deltaDecorations" src/dev_center/ui_qt/assets/*.js
           grep -nE "window\.|QWebChannel|bridge" src/dev_center/ui_qt/components/chat.py | head
           # the existing static Diff Panel (don't duplicate)
           grep -nE "diff_panel|DiffPanel|class .*Diff" src/dev_center/ui_qt/main_window.py src/dev_center/ui_qt/components/*.py
CONCEPTS TO GREP:
           engineering-lessons.md §5.3/§6.5 (extract-by-new-file, pure-layer) + the render-seam
           rule (READ_FIRST §6 JS/Python boundary). No spine change — this is render-only.
PATCH-LOG RANGE:
           README_patches blocks 349..355 (this session) + 356 (this checkout).
PRESET (≤4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/tool_registry.py (the edit tools),
           src/dev_center/ui_qt/assets/chat_render.js (the JS render seam),
           src/dev_center/ui_qt/components/chat.py (the Monaco/web host). Rest by grep.
DO-NOT:    - NO logic in JS — Python computes {old_range,new_text}, JS only animates. The
             render-seam is sacred (§6); a TS port is off the table.
           - Do NOT duplicate the existing static Diff Panel — this ANIMATES in the editor,
             a separate concern; reuse the edit engine's range, don't recompute.
           - Restart re-exec is now an ELEVATED §9 item — if you touch lifecycle, fix it
             properly (os.execv + single-instance), don't band-aid.
           - Stray docs/.READ_FIRST_CLAUDE.md.kate-swp in the tree — gitignore it; not ours.
ACTED ON USER_TODO:
           Acted on the "magic tool" live-diff idea by promoting it to the active frontier
           (still in USER_TODO — the human deletes it, §9).

# FOLLOW_UPS — Session Baton

The top entry hands off to the next session. Read it, then run `./session_start.sh` and
let §11 confirm or contradict it. **§11 wins.**

---

## CHECKOUT 339..348 — 2026-06-08 — B1 Snapshots BACKEND done; FRONTIER = B1 panel
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    B1 Snapshots BACKEND complete + smoke-verified (339-348). create/list/get,
           restore via a `restore:<snap_id>` session event, the assembler resolves the
           active chat ceiling from the latest restore (§0.1 — one algorithm, all 12
           read sites inherit, no per-call threading). git restore = stash-first checkout
           (341), never --hard. Controller create_snapshot_now / do_restore_snapshot (347).
           SnapshotListTool agent read, NOT a WRITE_TOOL (348). All committed (eadafb8,
           85b609c, 7cb6fa7, 6988f75 + roadmap/baton).

FRONTIER:  B1 the Workshop PANEL — the only piece left for v1. create / list / restore
           buttons in a new Workshop tab, wired to the controller methods that already
           exist. NO backend work left; this is pure UI + render wiring.

DECISIONS OWED: none for the backend (the 3 baton decisions were taken: single qt_session
           + view-truncate, stash-first restore, v1 = create+list+RESTORE). Panel-only UX
           calls (where the tab mounts, confirm-dialog on restore) decide at build.

START:     ./session_start.sh → paste full output. Confirm: the 9 new fns import via
           session_store (shim path), list_snapshots tool registered, schema STILL 31
           (no bump — the restore pointer rides the event `type` string, no new table).

GREPS TO PROPOSE:
           # backend keystones (expect all present)
           grep -nE "def (create_snapshot|list_snapshots|get_snapshot|restore_snapshot|active_restore_ceiling)" src/dev_center/core/store_compaction.py
           grep -nE "def (create_snapshot_now|do_restore_snapshot)" src/dev_center/ui_qt/agent_controller.py
           grep -n "restore_to_sha\|current_sha" src/dev_center/core/git_tools.py
           grep -n "SnapshotListTool" src/dev_center/core/tool_registry.py
           # panel mount points (mirror an existing dock/tab)
           grep -nE "addTab|QDockWidget|add_section" src/dev_center/ui_qt/main_window.py
           sed -n '/class ContextManifestTool/,/SnapshotListTool/p' src/dev_center/core/tool_registry.py
           # the ceiling resolver — confirm SUBSTR(e.type,9) join (345)
           sed -n '/def active_restore_ceiling/,/c.close/p' src/dev_center/core/store_compaction.py

CONCEPTS TO GREP:
           append-only-spine.md §3.5/§4.4 (snapshots = pointers, restore = re-point not
           rewind) — NOW BUILT; SYNC owed: add a snapshot section + resolve §7.3 (the
           single-session-id question — decided: keep qt_session + view-truncate). Ledger
           row already bumped to patch348 but still flagged HIGH until synced.

PATCH-LOG RANGE:
           README_patches blocks 339..348 (this session). Key gotchas: 342 (append_event
           is type_ + returns (eid,seq)), 345 (the SUBSTR join fix), 340 (the latent cycle).

PRESET (≤4 files):
           docs/ROADMAP_V10.md, src/dev_center/ui_qt/main_window.py (panel mount),
           src/dev_center/ui_qt/agent_controller.py (the wired methods),
           src/dev_center/core/store_compaction.py (the backend fns). Rest by grep.

DO-NOT:    - PANEL is a NEW render-wiring job — own a fresh session, do NOT tail-splice
             (the 233 container-id lesson; §8-B per-container-IDs warning).
           - Do NOT loosen _delete_eligible — it guards chat_until_seq (322); now that
             snapshots exist, deleting a turn a snapshot spans must stay blocked. Verify
             after any panel work touches the delete path.
           - Restore is git-destructive — the stash-first guard (341) is the only thing
             standing between a restore and clobbered untracked edits. Don't bypass it.
           - SYNC append-only-spine.md this checkout-cycle or next — it's a HIGH-drift lie
             until the snapshot sections move from "unbuilt" to built.
           - §10.2 cleanup: the roadmap §8 B1 still carries a commented `_legacy spec line`
             — delete it (spec is in the patch log + git), don't leave it.

ACTED ON USER_TODO:
           none this session (pure B1 backend build).

---

## CHECKOUT 338→V10 — 2026-06-08 — Doc restructure complete; FRONTIER = B1 Snapshots
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    Phase A/D/store-decomp COMPLETE; A.5 freezes resolved; preset-deselect fixed
           (338). This session did the V9→V10 DOC RESTRUCTURE (no source touched):
           ROADMAP_V10 (slim, concept-ledger), READ_FIRST_CLAUDE (terse working
           agreement), FOLLOW_UPS (this baton format), USER_TODO (human inbox), the doc
           move-script (docs/.bak/ + placeholders), and the concept-doc sync. Phase E
           opens.

FRONTIER:  B1 Snapshots (ROADMAP §8 Phase E). A labeled instant = pointers per stream +
           a manifest; the `snapshots` table already exists (§5). The recovery net that
           makes testing the L3 cleanup/delete path safe. NO snapshot create/restore code
           on disk yet — clean build, no minefield.

DECISIONS OWED (confirm with the human BEFORE cutting — roadmap proposes, human disposes):
           1. session-id on restore — keep single `qt_session` + truncate the chat view to
              `chat_until_seq` (RECOMMENDED; append-only makes old seqs stable), or new id?
           2. dirty working-tree on restore — `stash`-first then `checkout fs_sha`
              (RECOMMENDED; a silent clobber of live edits is the one place B1 could lose
              untracked data), or hard checkout?
           3. v1 scope — create + list + RESTORE (restore MUST be in v1; it's the whole
              point — the recovery net for the delete skill).

START:     ./session_start.sh → paste full output. Confirm: schema 31, B1 clean-build
           (snapshots table present, NO create/restore code), `_delete_eligible` already
           guards `chat_until_seq` (322).

GREPS TO PROPOSE:
           # snapshots table shape + any existing snapshot code (expect table only)
           grep -n "snapshots" src/dev_center/core/store_db.py
           grep -rniE "snapshot|chat_until_seq|fs_sha|manifest_json" \
             src/dev_center/core/ src/dev_center/ui_qt/ | grep -v ".pyc\|.bak"
           # restore primitives: git checkout-to-sha + dirty-tree handling
           sed -n '60,158p' src/dev_center/core/git_tools.py
           grep -niE "stash|status --porcelain|checkout|--hard" src/dev_center/core/git_tools.py
           # truncate-view: load chat UP TO a seq?
           sed -n '/def load_turns/,/finally/p' src/dev_center/core/session_store.py
           sed -n '/def load_active_context/,/Source 2/p' src/dev_center/core/store_compaction.py
           # session-id literal (decision 1 input)
           grep -rniE "qt_session|chat_session_id" src/dev_center/ui_qt/agent_controller.py
           # wire points: a read-tool template + Workshop panel mount
           sed -n '/class ContextManifestTool/,/UseSkillTool/p' src/dev_center/core/tool_registry.py
           grep -niE "addTab|add_section|QDockWidget" src/dev_center/ui_qt/main_window.py | head

CONCEPTS TO GREP:
           append-only-spine.md §3.5 (snapshots = pointers), §4.4 (session stream — restore
           = re-point, not rewind), §7.3 (the single session-id open question — decision 1
           resolves it). After B1: SYNC append-only-spine — its snapshot sections + §7.3
           become built; likely add a dedicated snapshot section.

PATCH-LOG RANGE:
           README_patches blocks for 322 (`_delete_eligible` guards chat_until_seq),
           329 (store_db base — where connect/append_event live), 308 (git_tools — the
           checkout machinery). Snapshots ride the session stream: 27-29b (spine basics).

PRESET (≤4 files):
           ROADMAP_V10.md, src/dev_center/core/store_db.py (snapshots table + spine),
           src/dev_center/core/git_tools.py (checkout target), src/dev_center/core/
           store_compaction.py (the seq-aware assembler for view-truncate).
           Everything else by the greps above.

DO-NOT:    - B1 is a NEW PANEL + a NEW write path. Own a fresh session; do NOT tail-splice
             onto another patch.
           - Restore is destructive to the working tree — confirm the dirty-tree decision
             (#2) before any checkout code. A wrong default loses untracked edits, the one
             data-loss path §0.1 doesn't cover.
           - Snapshots CONSTRAIN L3 delete eligibility (`_delete_eligible` checks
             `chat_until_seq`, 322). Once snapshots can be created, deleting a turn a
             snapshot spans must stay blocked — verify the eligibility gate still holds
             after B1, don't loosen it.
           - Append-only: creating/restoring a snapshot is an APPENDED event, never a
             mutation. Do not "rewind" the log.

ACTED ON USER_TODO:
           Filed 4 items into the roadmap this session (items stay in USER_TODO, tagged,
           until the human deletes): #6 onboarding hard-reset → §8-F4; #4/#48 scenario/demo
           engine → §8-F5; #39/#43/#44 Skills↔Token-Inspector unification → §9 cluster; #25
           GPU-render diagnostic toggle → §9. Plus the "magic tool" idea (live in-editor diff
           animation on patch apply) → §8-B. Everything else triaged DONE / ON-ROADMAP /
           PARKED in USER_TODO.
