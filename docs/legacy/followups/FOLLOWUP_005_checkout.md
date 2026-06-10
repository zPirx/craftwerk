## CHECKOUT 374..382 — 2026-06-09 — Live-diff typewriter + external-change animation COMPLETE; FRONTIER = agent re-read loop (Problem B)
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    Live-diff is now genuinely DONE. 379 = word-level per-region TYPEWRITER
           (token LCS -> changed regions, deleted + retyped char-by-char BACK-TO-FRONT
           so offsets never drift; the original 357-373 corruption was ALWAYS forward
           application). 377 reentrancy guard (_dcTypeTimer/_dcTypeFinal snap-to-final
           on interrupt) killed the "ive six seven" fragment bug. 380 QFileSystemWatcher
           reloads the open buffer on external disk change; 381 diffs old-buffer vs
           new-disk through the SAME typewriter so a shell sed / agent edit ANIMATES in
           place. Settings UI: 3-col checkboxes, live "N ms/char" label, Download Monaco
           green+bold text-only leftmost in the reset row, auto-reload after download
           (no more untick/tick), revert-sel toggle removed (restore now always-on).
           378 was REVERTED (set-final+glow-only regressed to 370's no-typing bug).
FRONTIER:  PROBLEM B — the agent re-reads the whole file after its OWN sed and re-runs
           the entire reasoning chain (~1min wasted). It's an INSTRUCTIONS fix in
           core/prompts/core.md, NOT code. The user will paste the agent's THINKING
           TRACE first thing next session — do NOT write the rule before seeing it; the
           loop-trigger (distrust of context vs missing edit-confirmation) decides the
           exact language. Hypothesis: core.md lacks a rule like "after an edit a narrow
           grep is authoritative; prior-read + the edit you made = current state; do not
           re-read whole files; only re-read on an unexpected grep."
DECISIONS OWED:
           - core.md grep/sed discipline wording — defer until the thinking trace is seen.
           - Auto-reload dirty-buffer guard: skip (agent-edits-disk is the common case,
             RECOMMENDED) vs add a dirty check before clobbering unsaved Monaco edits.
START:     ./session_start.sh → paste full output. Confirm schema STILL 31; live-diff
           patches 374-381 on disk; patch382 = roadmap checkout only.
GREPS TO PROPOSE:
           # the agent system prompt + where file/shell tool results return
           sed -n '1,80p' src/dev_center/core/prompts/core.md
           grep -nE "sed|grep|re-read|reread|verify|after.*edit|whole file" src/dev_center/core/prompts/core.md
           # how shell/edit tools report back to the agent (does it even get a confirm?)
           grep -nE "def run_shell|def replace_text|def apply_patch|return.*result|stdout" src/dev_center/core/tool_registry.py
CONCEPTS TO GREP:
           engineering-lessons.md §4 (probe-first / one-algorithm — the back-to-front
           lesson belongs here as a new entry: multi-edit animation safe IFF descending offset).
           skill-system.md (if the discipline becomes a skill rather than core.md prose).
PATCH-LOG RANGE:
           README_patches blocks 374..381 (382 = checkout/roadmap, no behavior).
PRESET (≤4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/prompts/core.md,
           src/dev_center/core/tool_registry.py, docs/USER_TODO.md
DO-NOT:    - Do NOT write the core.md rule before seeing the agent thinking trace — the
             user is bringing it; the loop-trigger dictates the wording.
           - Live-diff .tpl changes are invisible until "Download Offline Monaco" rebuilds
             the cached monaco.html (the standing scar).
           - Never "set authoritative then glow" — that path has NO typing (378 scar).
           - Multi-edit text animation MUST be back-to-front (descending offset).
ACTED ON USER_TODO:
           Live-diff "magic tool" fully landed incl. external-change animation (still in
           USER_TODO — human deletes it, §9). Settings-UI cleanup + Download-Monaco
           auto-reload shipped. New item raised: agent sed/grep re-read discipline (filed
           to FRONTIER above).

<!-- The baton. The TOP entry is the next session's handoff. Newest entry is
     PREPENDED to the top (the human reads it without scrolling). Format is locked in
     READ_FIRST_CLAUDE §12. Every baton is a CLAIM — ./session_start.sh §11 reconcile
     overrides it. grep "^## CHECKOUT" for every baton, newest first. -->

     
