## CHECKOUT 525-529 - 2026-06-12 - mid-span detail + pair-heal landed; copy-mode persist or theming next
FOLLOWUP_ID: 022_copymode-persist-theming   PREV: 021_skillstore-live-detail
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    Mid-span live detail BUILT (525). files_evicted annotation BUILT
           (526/527 - semantics: evicted = ic2 minus ic1, NOT newest-row) +
           tooltip (528). Assembler pair-heal BUILT (528): folds had split
           call/result pairs -> 25 dangling calls (malformed LLM context +
           forever-running replay containers); heal at load_active_context,
           all three views agree. Leak-probe 236 removed (s11 note flipped).
FRONTIER:  REREAD orphan-id fix (reuse ORIGINAL call id on supersede) - s9 diagnosis locked this session; theming refactor after.
           settled); the small alternative is copy-menu All/Visible
           persistence (s16 violation, crosses seam). Human chose neither
           explicitly - ASK FIRST.
DECISIONS OWED: detail-pane same-selection refresh fix (535 attempt REVERTED - anchor landed inside the refresh loop; fix needs the real widget attr + an out-of-loop anchor, verified); theming vs copy-mode persist; skill-store gap audit
           scope (carried).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "_res528" -A 5 src/dev_center/core/store_compaction.py
           grep -n "files_evicted" src/dev_center/core/store_skills.py src/dev_center/ui_qt/components/skill_store.py
           grep -c "leak-probe" src/dev_center/ui_qt/assets/chat_render.js   # expect 0
CONCEPTS TO GREP:
           context-management (assembler heal belongs in its model);
           engineering-lessons (owes: sed-on-multiline-JS scar, ic-set
           semantics lesson, incremental-DOM-vs-assembler lesson - s3 debt)
PATCH-LOG RANGE:
           README_patches blocks 525..528 (+529 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, core/store_compaction.py,
           ui_qt/components/skill_store.py, ui_qt/agent_controller.py
DO-NOT:    - 528 heal: do NOT 'fix' the in-flight-call edge unless observed live
           - fold-boundary prevention = s9, not a hotfix
           - REREAD orphan-id rows still OWN session
ACTED ON USER_TODO: none
