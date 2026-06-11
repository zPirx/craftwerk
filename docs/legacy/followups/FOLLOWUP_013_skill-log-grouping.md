## CHECKOUT 454..457 - 2026-06-11 - F10 BUILT; frontier = 455 skill-log grouping
FOLLOWUP_ID: 013_skill-log-grouping   PREV: 012_f10-approval-ui
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    454 Workshop splitters (beside= nesting, persisted sizes, dock
           'pending approvals'); 456 F10 skill store (pending approvals UI +
           browse) beside Skill log; 457 test fix + 1px spacing experiment.
           Roadmap merged (453b folded into 454; 457b). G2+F10 DONE.
FRONTIER:  455 skill-log per-name grouping (s9: one container per skill
           name, active pinned, spans as children) + Workshop density pass.
DECISIONS OWED: generalize 1px spacing? context-files redesign scope (s9);
           splitter grab-dot mark (custom createHandle) wanted?
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "def refresh" src/dev_center/ui_qt/components/skill_panel.py
           grep -n "pending_skill_installs\|payload" src/dev_center/ui_qt/agent_controller.py
CONCEPTS TO GREP:
           skill-system (owes F10/456 author-vs-enact UI note - sync at
           checkout); engineering-lessons (owes 453b line-wrap-anchor +
           457 _migrate-is-ALTER-only entries).
PATCH-LOG RANGE:
           README_patches blocks 454..457
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/components/skill_panel.py,
           ui_qt/components/skill_store.py
DO-NOT:    - controller must NOT double-flip install status (install fn
             books itself); Discard stays status-flip-only, rm is human.
           - s11/session_start.sh STILL prints stale 'FRONTIER: G2' banner
             and lacks 451+456 asserts - fix FIRST next session (s9).
           - verify pending-row name key on first real propose_skill.
ACTED ON USER_TODO: none (items 1-3 from chat logged to s9/baton instead)
