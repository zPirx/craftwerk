## CHECKOUT 477..483b - 2026-06-11 - skill-log grouping + sort convention DONE
FOLLOWUP_ID: 015_theming-refactor   PREV: 014_skill-log-grouping
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    477 log grouping; 479/481 header-click sort + glyph-arrow
           CONVENTION (native indicator dies under ::section QSS); 480/481
           store detail redesign (badges, grid, span usage); 482/483 store
           sort BAR (1 column kept, 3 text buttons); 483b inline: copy btn
           out, ctx border/left headers, session_start -type f .bak fix.
FRONTIER:  THEMING/LAYOUT REFACTOR core session (ROADMAP s9 spec):
           theme.py templates -> ctx-files QTreeWidget rebuild ->
           highlight color picker -> arrow convention in template.
DECISIONS OWED: user's unstated "better idea" for the skill store (ask);
           ctx-files: do rating/finding columns survive the tree rebuild?
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "setStyleSheet" src/dev_center/ui_qt/components/*.py | wc -l  (drift census)
           grep -n "class \|def \|_sec_meta\|cellWidget\|setItemWidget" src/dev_center/ui_qt/components/active_files.py
           grep -n "QTreeWidget\|setStyleSheet\|SectionSize" src/dev_center/ui_qt/components/token_inspector.py
CONCEPTS TO GREP:
           engineering-lessons (owes 477-483b: QSS-swallows-sort-indicator;
           QTableWidget cellWidget row floor; QFrame HLine = 2px);
           skill-system (STILL owes 387/388+405+459+store UI - third reminder).
PATCH-LOG RANGE:
           README_patches blocks 477..483b
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/components/active_files.py,
           ui_qt/components/token_inspector.py, ui_qt/components/settings.py
DO-NOT:    - ctx-files rebuild: Qt sort engine STAYS OFF (spans); column menu,
             fullpath toggle, per-column persistence must survive - re-verify
             each (470-473 machinery).
           - color picker: palette apply must follow QApplication(sys.argv)
             (main.py:256); s16 - persist + restore in the SAME patch.
           - settings.py path is ui_qt/components/settings.py (s15).
ACTED ON USER_TODO: none (session reqs logged to s9 + this baton)
