## CHECKOUT 491-494 - 2026-06-11 - fs watchers + ctx-files sort
FOLLOWUP_ID: 018_refresh-button-audit   PREV: 017_ctxfiles-fs-watcher
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    491 ctx-files watcher + 493 skills watcher BUILT, live-verified.
           492 sort-key bug closed (displayed name), glyph off (code kept),
           per-type default sort dir, re-read col hideable, one-shot
           fit/stretch. PROBE494 in and OUT (finding: shipped skills
           unwatched by design - user edited one).
FRONTIER:  refresh-button removal AUDIT (ROADMAP s9): per panel verify the
           live feed BEFORE the button dies - ctx-files + skill panels are
           watcher-fed now; snapshots/token-inspector/pending-approvals are
           DB-backed -> need controller signals after mutating ops, NOT
           watchers. THEN theming core session (s9 items 1-7 + auto table
           layout mode + copy-on-write store button).
DECISIONS OWED: skill categories - single category vs tags list (F10 spec);
           which refresh buttons survive as manual fallback (maybe none).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -rn "btn_refresh\|\"refresh\"" src/dev_center/ui_qt/components/*.py | grep -i button
           grep -n "refresh_skill_panel\|refresh_active_files\|skill_store_panel" src/dev_center/ui_qt/agent_controller.py
           grep -n "def refresh" src/dev_center/ui_qt/components/snapshots_panel.py src/dev_center/ui_qt/components/token_inspector.py src/dev_center/ui_qt/components/skill_store.py
CONCEPTS TO GREP:
           engineering-lessons (owes 484-494 entries); skill-system (owes
           459+493 watcher/enable overlay notes).
PATCH-LOG RANGE:
           README_patches blocks 491..494
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/agent_controller.py,
           ui_qt/components/active_files.py, ui_qt/components/skill_store.py
DO-NOT:    - never kill a refresh button before proving its panel's live
             feed (audit-then-delete, per panel).
           - watcher double-fire: dedupe is sweep material, not a hotfix.
           - PROBE cleanup sweep is its OWN session (leak-probe 236, WHEEL2,
             FOCUSIN, dedupe) - don't drive-by strip during the audit.
ACTED ON USER_TODO: none (categories, copy-on-write, probe sweep, auto
           table layout -> ROADMAP s8/s9)
