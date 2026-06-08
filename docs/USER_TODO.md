<!-- The HUMAN's inbox. Drop todos/ideas in INBOX (freeform, newest on top).
     The agent READS this every session and may ACT (file an item into the roadmap),
     but NEVER edits or deletes your text — it tags items in TRIAGED and reports in the
     baton; YOU delete once satisfied. Contract: READ_FIRST_CLAUDE §9. -->

# USER_TODO — Human Inbox

## INBOX (add new ideas at the top — freeform is fine, the agent triages them next session)

_(empty — drop new thoughts here)_

---

## TRIAGED (agent-annotated 2026-06-08; delete a line once you're satisfied with where it went)

Tags: `[DONE]` already built · `[ON ROADMAP §ref]` already tracked · `[FILED→§ref]` added
to the roadmap this checkout · `[PARKED]` kept as a raw idea, not filed.

- `[ON ROADMAP §9 + §4]`   **1. Aggressive file-tree-model refactor.** Mostly DONE — the
  Phase-D FileTreeModel work (tri-state math D1a 312, checked-set source-of-truth + killed
  settle race D1b 313-319). "What was meant earlier" = decoupling that math + the checked
  set, all built. RESIDUAL only: the ~208ms `_drive` glyph-repaint (§9 Phase-D residual,
  low priority — wants a deeper data/view batch).

- `[PARKED]`   **2. "Select all search results" button in explorer.** Confirmed there is NO
  select-all today (search only filters the view). Low priority per you; parked. Use-case
  was bulk `.bak` delete — note `.bak`s now live in `docs/.bak/` (gitignored), so the need
  is smaller.

- `[ON ROADMAP §8-C]`   **5. Discard diffs single-click / "apply to all".** Tracked as
  "Batch apply/discard-all diffs" (Phase-C).

- `[ON ROADMAP §8-E-B7/B6]`   **13. Agent generates todo list / roadmap.** Tracked: B7
  "Synthesis / roadmap generator (`core/corpus.py`, can regenerate the roadmap)" + B6 todo
  board over the `tasks` table.

- `[FILED→§9]`   **25. "Use GPU for UI rendering" toggle in Settings** (to test if the
  bleeding bug reappears). NEW — a diagnostic feature. Filed as a §9 loose end. (Distinct
  from the §9 GPU-read-watchdog startup-block item.)

- `[ON ROADMAP §8-C]`   **33. Explorer tab: 50 latest modified files.** Tracked as
  "recently-modified tab" (Phase-C). Your "50 latest" recorded as the spec.

- `[DONE]`   **35. Preset file-count badge left of the checkbox.** Already built (preset
  file-count badge, explorer/presets 109-168).

- `[ON ROADMAP §8-C]`   **36. Total tokens on the compaction bar** (`total: 26k → 543`).
  Tracked as "Compaction-bar tokens" — a REAL build (`tokens_folded` doesn't exist yet,
  only `summary_tokens`; sum `token_count` over the folded range at fold time).

- `[ON ROADMAP §8-C]`   **37. Remove whitespace in the compaction container header**
  (checkbox → "compacted x turns" + "454 tok"). Sub-task of #36; folded into the same item.

- `[ON ROADMAP §8-C]`   **38. max_read_char: show estimated tokens in Settings.** Folds into
  "settings soft/hard limits panel" + the editor token counter (both route through
  `compute_context_tokens`).

- `[ON ROADMAP §9]`   **39. Workshop = persistent project-wide compaction browser.** Part of
  the restored Skills/Token-Inspector unification cluster (§9). The Workshop already hosts
  the inspector + skill-log; "browser" framing tracked there.

- `[ON ROADMAP §8-B]`   **40. Chat scrolling shouldn't cut lines in half.** Tracked as
  "Row-snap scrolling" (`scroll-snap-type: y proximity`; verify vs autoscroll).

- `[ON ROADMAP §8-F3]`   **41. grep/sed skill for the agent.** Same item as #46 — F3 "Agent
  retrieval discipline: targeted read vs whole-file" (grep/line-range skill).

- `[PARKED]`   **42. Rename project to "local-dev".** Not important per you; parked. (If ever
  real: a coordinated sweep — identity strings, `~/.config/dev_center/`, shadow-branch name
  `dev-center/session-*`, docs, the embedded-agent onboarding file.)

- `[ON ROADMAP §9]`   **43. Container for past skills; only show active ones.** Part of the
  Skills/Token-Inspector unification cluster (§9) — group the Skill-log per name, active
  spans pinned above.

- `[ON ROADMAP §9]`   **44. More token info in the skill inspector; the inspector↔skill-log
  discrepancy (N skills vs 14 turns).** The driver of the restored §9 cluster. Root: one
  span model, two lenses — unify the model, keep the lenses; make the inspector skill-group
  expandable into spans + cross-panel click-to-highlight.

- `[ON ROADMAP §9]`   **45. Difference between "restart" and closing via X.** Answered by the
  §9 "Restart double-open + lifecycle" cluster (single-instance guard + shutdown/startup
  progress UI).

- `[ON ROADMAP §8-F3]`   **46. Skill: read file → extract info → drop file from context.**
  The CORE of F3 (same read→extract→drop pattern as the cleanup skill + `drop_turns`/
  `evict_context`). Same item as #41.

- `[ON ROADMAP §9]`   **47. Shutdown/restart prompt showing the actions** (saving database,
  layout, cleanup…). Part of the §9 lifecycle cluster (the shutdown/startup progress UI).

- `[FILED→§8-F5]`   **48. Tutorial scenarios** (a messed-up chat the cleanup skill restores;
  buggy code the agent fixes). Grew into its own item — see #4-expanded below. Filed as
  Phase F5 "Scenario / demo engine."

---

## DISCUSSED THIS SESSION (the larger ideas, where they landed)

- `[FILED→§8-F5]`   **Scenario / demo engine (the expanded #4/#48).** Loadable "scenarios"
  (a faulty chat to restore, buggy code to debug), each with a scripted agent start-message,
  a multiple-choice polling tool, a dedicated start and end — an interactive playable session
  that demonstrates what the agent can do. A capstone: a scenario IS a B1 snapshot you load,
  it uses the polling UI, and it rides tutorial-mode personalities (F1). Filed as F5 with the
  B1 + F1 dependency noted.

- `[FILED→§8-F4]`   **6. Onboarding hard-reset button.** A "reboot / restart project" button
  in the onboarding section to re-run ALL onboarding phases fresh on an existing project — a
  hard reset. NEW (distinct from the half-built first-run wizard). Filed as F4.

- `[ON ROADMAP §8-F1]`   **7. New `chat` agent mode + personalities structured like skills.**
  Already tracked — F1 (a separate registry, no `write_authority`; voice/teaching, sibling to
  the skill system).

- `[ON ROADMAP §8-C]`   **8. Token counter on the opened-file editor header.** Tracked as the
  "editor-panel token counter" (routes through `compute_context_tokens`); your placement spec
  = the file header.

- `[ON ROADMAP §8-F2]`   **9. Make the high-level project structure visible.** Tracked as F2 —
  an `ast`-derived import/call GRAPH stored as a `documents` artifact, rendered + injected like
  the L3 digest. It's a GRAPH (exact, symbolic), not a similarity/vector problem (vectors only
  earn their place for fuzzy "what code is about X" over a too-large corpus, later with B7).
  Needs the symbolic-vs-vector design pass first.
