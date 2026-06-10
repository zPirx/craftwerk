## CHECKOUT 451..452 - 2026-06-11 - G2 COMPLETE; frontier = F10 approval UI
FOLLOWUP_ID: 012_f10-approval-ui   PREV: 011_g2-propose-skill
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    G2-6 propose_skill shipped (451: staging carve-out, pending_tasks
           primitives, WRITE_TOOL, HUMAN-ONLY install fn, 4 tests, 10/10
           green). Roadmap merged (452). Phase G2 COMPLETE.
FRONTIER:  F10 skill store panel v1 (s8 Phase F item 10): browse/activate
           local skills + approval UI over pending_tasks kind='skill_install'
           wiring a button to skills.install_pending_skill. Local-only.
DECISIONS OWED: F10 panel home (Workshop tab vs own panel)? license (G4,
           PARKED); G3 stage-2 design-lock later.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "WorkshopPanel\|class .*Panel" src/dev_center/ui_qt/components/*.py
           grep -n "pending_tasks" src/dev_center/core/store_db.py
           grep -n "install_pending_skill" src/dev_center/core/skills.py
CONCEPTS TO GREP:
           skill-system (spans, registry); READ_FIRST s16 (panel scars:
           wheel guard, LayoutRequest fence, closable-pane singletons)
PATCH-LOG RANGE:
           README_patches block 451 (+452 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, src/dev_center/core/skills.py,
           src/dev_center/ui_qt/main_window.py
DO-NOT:    - no agent install tool, ever (s2); discard = human rm, no tool.
           - session_start.sh still asserts "NO propose_skill" if not
             updated - flip that assert FIRST or s11 lies (logged s9).
           - panel = projection; install runs off the GUI thread if it
             ever grows beyond a file move.
CONCEPT-SYNC OWED (s10.2, do at THIS session's start if skipped below):
           context-management (G2 scrub mechanics), append-only-spine
           (same-event_id supersede), skill-system (author-vs-enact + 451).
ACTED ON USER_TODO: none (inbox empty)
