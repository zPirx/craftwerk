## CHECKOUT 516-523 - 2026-06-12 - mid-run persist landed; skill-store live detail next
FOLLOWUP_ID: 021_skillstore-live-detail   PREV: 020_midrun-persistence-2
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    Mid-run persistence BUILT (516, no exclusion needed - ast_msg
           joins messages post-stream). Unload desync FIXED (517 trio legs +
           519 panel fallback-only; 519 RESOLVED the 513 40x anomaly = the
           perceived click delay). read_file unchanged-skip BUILT (520,
           disk_delta lifted to store_files, force description hardened
           after the model grabbed it). Batch render: menu z-trap (521) +
           caret innerText stacking (522) fixed.
FRONTIER:  Skill-store detail MID-SPAN refresh: add skill-detail (+ maybe
           inspector) to the 502 debounce while a span is open, so files/
           tool-calls per span update live. Data is ready (516). Then:
           copy-menu All/Visible persistence (s16 violation, crosses seam).
DECISIONS OWED: theming refactor vs these two small fixes first (s9 marks
           theming FRONTIER); skill-store gap audit scope (carried).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "_on_tool_end_refresh\|_panel_debounce_fire" -A 8 src/dev_center/ui_qt/agent_controller.py
           grep -n "span\|detail" src/dev_center/ui_qt/components/skill_store.py | head -20
           grep -n "Mode:\|copyMode\|visible" src/dev_center/ui_qt/assets/chat_render.js | head
CONCEPTS TO GREP:
           skill-system (spans, detail pane); engineering-lessons (owes
           516-522: innerText/opacity scar, perceived-vs-measured lesson,
           tool-arg-description-as-UX - s3 ledger debt grows)
PATCH-LOG RANGE:
           README_patches blocks 516..522 (+523 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/agent_controller.py,
           ui_qt/components/skill_store.py, ui_qt/assets/chat_render.js
DO-NOT:    - REREAD orphan-id rows = OWN session (more visible since 520 stubs)
           - do not touch thinking-header innerText sites mid-task (logged s9)
           - 520 force-arg: watch, do not redesign unless it recurs
ACTED ON USER_TODO: none
