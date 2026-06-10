## CHECKOUT 349..355 — 2026-06-08 — B1 Snapshots COMPLETE; FRONTIER = live in-editor diff animation
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    B1 Snapshots fully COMPLETE (backend 339-348 + panel 349-355). Shipped this
           session: Snapshots tab (list/detail/create/restore), the suppressible confirm()
           helper (per-key 'don't ask again' + rich-text Learn-more links), the product
           help system (docs/help/ corpus + Library tab markdown viewer + popup→help loop),
           a design+persistence pass (thin grey-blue splitter handles, persisted split sizes
           + nav expand-state via app_config), and a ui-theming SKILL.md. Two corpora kept
           separate: docs/help/ = product help; docs/concepts/ = dev-process (deliberate).
FRONTIER:  Live in-editor diff animation (PULLED FORWARD from Phase B — the "magic tool").
           On an agent edit (ReplaceTextTool/ApplyPatchTool/ReplaceRegexTool), animate the
           change INSIDE the Monaco editor: highlight old_str span, morph to new_str in place,
           so the human WATCHES the edit — not only the static side-by-side Diff Panel (which
           already exists at central_tabs '⚖️ diff'). Foundations PRESENT: the edit engine
           (anchor-replace = same as the patch system) already computes {old_range,new_text};
           Monaco supplies createDiffEditor + decoration/inline-decoration APIs + CSS
           transition. DESIGN LOCK: Python tool pushes {old_range,new_text} via window.*; JS
           does ONLY the decoration animation — the §6 render-seam stays intact, NO logic in JS.
DECISIONS OWED: (1) animation style — highlight-and-swap in the live editor vs. a transient
           inline diff decoration; (2) does it fire in the editor tab, the diff tab, or both;
           (3) fallback when the edited file isn't the open buffer.
START:     ./session_start.sh → paste full output. Confirm B1 panel on disk (SnapshotsPanel
           in main_window central_tabs), help/Library present, schema STILL 31 (no bump).
GREPS TO PROPOSE:
           # the edit engine that already computes the range (reuse, don't rebuild)
           grep -nE "class (ReplaceTextTool|ApplyPatchTool|ReplaceRegexTool)" src/dev_center/core/tool_registry.py
           grep -nE "old_str|new_str|old_range|new_text" src/dev_center/core/tool_registry.py | head
           # the window.* seam + Monaco editor host
           grep -nE "createDiffEditor|monaco|decoration|deltaDecorations" src/dev_center/ui_qt/assets/*.js
           grep -nE "window\.|QWebChannel|bridge" src/dev_center/ui_qt/components/chat.py | head
           # the existing static Diff Panel (don't duplicate)
           grep -nE "diff_panel|DiffPanel|class .*Diff" src/dev_center/ui_qt/main_window.py src/dev_center/ui_qt/components/*.py
CONCEPTS TO GREP:
           engineering-lessons.md §5.3/§6.5 (extract-by-new-file, pure-layer) + the render-seam
           rule (READ_FIRST §6 JS/Python boundary). No spine change — this is render-only.
PATCH-LOG RANGE:
           README_patches blocks 349..355 (this session) + 356 (this checkout).
PRESET (≤4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/tool_registry.py (the edit tools),
           src/dev_center/ui_qt/assets/chat_render.js (the JS render seam),
           src/dev_center/ui_qt/components/chat.py (the Monaco/web host). Rest by grep.
DO-NOT:    - NO logic in JS — Python computes {old_range,new_text}, JS only animates. The
             render-seam is sacred (§6); a TS port is off the table.
           - Do NOT duplicate the existing static Diff Panel — this ANIMATES in the editor,
             a separate concern; reuse the edit engine's range, don't recompute.
           - Restart re-exec is now an ELEVATED §9 item — if you touch lifecycle, fix it
             properly (os.execv + single-instance), don't band-aid.
           - Stray docs/.READ_FIRST_CLAUDE.md.kate-swp in the tree — gitignore it; not ours.
ACTED ON USER_TODO:
           Acted on the "magic tool" live-diff idea by promoting it to the active frontier
           (still in USER_TODO — the human deletes it, §9).

# FOLLOW_UPS — Session Baton

The top entry hands off to the next session. Read it, then run `./session_start.sh` and
let §11 confirm or contradict it. **§11 wins.**

---

