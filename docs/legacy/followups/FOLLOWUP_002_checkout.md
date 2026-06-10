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

