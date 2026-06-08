<!-- The baton. The TOP entry is the next session's handoff. Newest entry is
     PREPENDED to the top (the human reads it without scrolling). Format is locked in
     READ_FIRST_CLAUDE §12. Every baton is a CLAIM — ./session_start.sh §11 reconcile
     overrides it. grep "^## CHECKOUT" for every baton, newest first. -->

# FOLLOW_UPS — Session Baton

The top entry hands off to the next session. Read it, then run `./session_start.sh` and
let §11 confirm or contradict it. **§11 wins.**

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
