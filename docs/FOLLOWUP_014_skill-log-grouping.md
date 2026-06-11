## CHECKOUT 458..474 - 2026-06-11 - skill-store UX + ctx-files redesign DONE
FOLLOWUP_ID: 014_skill-log-grouping   PREV: 013_skill-log-grouping
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    458 session_start asserts; 459-469 skill store (enable/disable
           overlay, authored_by, master-detail, painted icons, sort,
           persisted everything); 460/461 Workshop order CF-TI-Store-RA|SL;
           464 send via input_box + skill_store debug channel; 470-473
           ctx-files (gridless, Fixed rows, column menu, collapsible
           Active/Folded, Python-side sort). NEW HARD RULE READ_FIRST s16:
           UI state ships WITH persistence.
FRONTIER:  skill-log per-name grouping (s9: one container per skill name,
           active pinned, spans as children) - carried from baton 013,
           skill_panel.py internals NOT yet read.
DECISIONS OWED: theming refactor scope/timing (theme.py + density +
           color-blind + icon-vs-text settings - user wants it); sort
           direction convention app-wide (arrows flipped per user 467).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "def \|class \|addTopLevelItem\|span" src/dev_center/ui_qt/components/skill_panel.py
CONCEPTS TO GREP:
           skill-system (HIGH drift: owes 387/388 + 405 + 459 overlay/
           provenance + store UI - sync THIS coming checkout);
           engineering-lessons (owes: global-QSS-beats-silent-local;
           cellWidget sizeHint vs Fixed rows; Qt-sort-vs-span rows).
PATCH-LOG RANGE:
           README_patches blocks 458..474
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/components/skill_panel.py,
           ui_qt/components/skill_store.py
DO-NOT:    - skill store: controller must not double-flip install status;
             Discard stays status-flip-only.
           - active_files: Qt sorting must STAY off (spans); any new row
             logic goes through the _sec_meta machinery.
           - stale :9222 debug port = old instance alive - kill before
             run.sh --debug (s9 lifecycle item, elevated).
ACTED ON USER_TODO: none (session items logged to s9 + this baton)
