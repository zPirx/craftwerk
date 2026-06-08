<!-- The baton. The TOP entry is the next session's handoff. Newest entry is
     PREPENDED to the top (the human reads it without scrolling). Format is locked in
     READ_FIRST_CLAUDE §12. Every baton is a CLAIM — ./session_start.sh §11 reconcile
     overrides it. grep "^## CHECKOUT" for every baton, newest first. -->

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
