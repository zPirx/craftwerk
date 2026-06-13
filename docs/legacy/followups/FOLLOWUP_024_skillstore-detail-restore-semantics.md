## CHECKOUT 547-563b - 2026-06-13 - freeze hunt closed; skill-store detail + restore semantics next
FOLLOWUP_ID: 024_skillstore-detail-restore-semantics   PREV: 023_panel-rebuild-crash
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    023 frontier CLOSED: crash fixed (547 keepalive), panel rebuild
           fixed (549 in-place sync) - and the hunt went 5 layers deeper
           (551-562, see patch log). Click chain ~70ms. perf-debug skill
           authored (.dev_center/skills/perf-debug, human-installed).
FRONTIER:  skill-store detail pane fails to update files/evicted counts when
           the SAME skill stays selected (526-528 detail row; selection-change
           refreshes, same-selection does not). Then: restore semantics
           DECISION (reload_file_manual targets ALL historical copies - 147
           for one file - vs newest-only; check counter after wide restore).
DECISIONS OWED: restore semantics (above); evicted rows' SECTION (still under
           'Folded'); legend text; container 're-read' menu item; py-spy
           setcap as documented setup step?
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "files_evicted\|detail" src/dev_center/ui_qt/components/skill_store.py | head
           grep -n "def refresh" src/dev_center/ui_qt/components/skill_store.py
           grep -n "reload_file_manual" src/dev_center/ui_qt/agent_controller.py
CONCEPTS TO GREP:
           context-management s5/s7 (restore semantics); engineering-lessons
           (owes the 547-563 entries: chokepoint-memo, per-process setup,
           poller saturation, profile-after-2-guesses)
PATCH-LOG RANGE:
           README_patches blocks 547..563b
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/components/skill_store.py,
           ui_qt/agent_controller.py, core/store_files.py
DO-NOT:    - restore-semantics change touches LLM context size - own patch,
             check counter before/after
           - do NOT re-add probes permanently; perf questions go through the
             perf-debug ladder (py-spy needs setcap or human)
           - tokenizer/count memos (548/553/560/562) are load-bearing now -
             any new mutator must respect their invalidation keys
ACTED ON USER_TODO: none
