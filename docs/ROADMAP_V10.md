<!-- The active roadmap. The picture + the build frontier. Edited mid-phase by
     merge-patch (READ_FIRST_CLAUDE §10), rewritten only at a version-bump (§10.3).
     grep "^## " for the section map. A roadmap is a CLAIM until verified on disk —
     every session opens by running §11 before trusting any line here.
     Companions: READ_FIRST_CLAUDE.md (workflow) · concepts/*.md (the deep model,
     grepped) · patches/README_patches.md (per-patch mechanics, grepped) ·
     legacy/*.md (frozen superseded roadmaps — decision archaeology only). -->

# Dev-Center — ROADMAP V10

**Schema `user_version` 31** (patch282, `chat_turns.path`). **Frontier = Phase B / live in-editor diff animation
Snapshots** — the recovery net that makes testing the L3 cleanup/delete path safe.
Phases A (context-curation), D (structural decomposition), and the store-decomposition
are COMPLETE and on disk. This file holds the picture and the frontier; built systems
compress to "what + key invariant + patch ref" and the detail lives one grep away.

---

## 0. THE CONSTITUTION (never superseded)

The law, in full. The elaboration (edge cases, mechanics, the full model) lives in
`concepts/`; what stays here is what a session must obey whether or not it greps.

**0.1 — One principle.** Append-only event log + overlays that change what is currently
active + assembly rules that respect active state. **System-initiated reduction never
mutates or destroys.** Every reduction the SYSTEM performs is an appended flag the
assembler honors: hide → `status='dropped'`; compact → a summary over a seq range, raw
turns `in_context=0`; evict → `in_context=2` + stub; roll up → an L2 supersedes L1s; fix
a KB note → a new note supersedes; restore → re-point to an earlier seq. Over-fold, the
coverage-map bug, eviction, and L2 roll-up all lost ZERO data — each recovers by flipping
a flag. **If a SYSTEM feature seems to need mutation or deletion, it is designed wrong.**
(Full model: `append-only-spine.md`.)

**0.2 — The deletion carve-out (the ONE sanctioned exception).** Append-only governs the
SYSTEM. It does NOT forbid a USER from deliberately destroying their own data. Two cleanly
separated classes: *system-initiated reduction* (fold/evict/dedup/compact/rollup) → always
the overlay way, never destroys, §0.1 protects it absolutely; *user-initiated deletion*
(L3 `delete_turns`) → MAY genuinely remove rows, explicit and user-owned. Not a violation
— the failure mode §0.1 guards is the *system* losing data behind the user's back, not a
human choosing to erase. **Eligibility (the spine's one hard constraint):** delete a WHOLE
turn only, and ONLY a `seq` not referenced by a surviving pointer (a summary's
`supersedes_json`, an `fs_commit.chat_seq`, a snapshot). Never half a turn; never a
referenced seq. **SSD honesty:** `DELETE`+`VACUUM` shrinks the DB and clears bloat (its
real job, and it works) but does NOT guarantee physical erasure on SSDs (wear-levelling);
do not market delete as secure-erase. (Full treatment: `context-management.md §6.2-6.3`.)

**0.3 — The memory model (the product's spine).** Knowledge is linked long-term memory
(`kb_notes`/`documents` — durable findings about file CONTENT, the L3 digest,
supersession). Context is curated short-term memory (the assembled
`[system][KB index][summaries][raw recent]` prompt — bounded, reconstructed each turn,
every reduction a reversible overlay). **Both are curatable by both parties** — the agent
already shapes knowledge (`save_finding`, supersede a note); the Phase-A cleanup work gave
agent and user the same deliberate curation power over short-term context. This is the
USP: other tools treat context as ephemeral (truncate / silently summarize / restart —
lossy, opaque); here it is an append-only log where every reduction is reversible and
inspectable. The Token Inspector is the visible PROOF — a competitor whose context isn't
structured this way cannot show "here is every token, reclaim any of it losslessly." (Full
model: `context-management.md`.)

---

## 1. THE THREE STREAMS (constitution)

Three independent streams share one `seq` clock; `events.stream` distinguishes them.
Unified timeline = `SELECT … FROM events ORDER BY seq`. "Revert code only" vs "restore
everything" is always an explicit UI choice, never one button.

| Stream | Records | Source of truth | Undo |
|---|---|---|---|
| `fs` | file changes | git (shadow branch `dev-center/session-<id>`); `fs_commits` = SHA↔spine index | git checkout/revert |
| `chat` | turns | `chat_turns` (SQLite), append-only, linear | drop / fold / evict / (L3) delete |
| `session` | snapshots, pending diffs/tasks, presets, KB notes, skill spans | side tables + spine event types | restore a labeled instant |

Skill spans ride the log as `skill_start`/`skill_end` TYPES on the session stream (no new
spine table; a `skill_spans` detail table holds attribution). (Full model:
`append-only-spine.md`.)

---

## 2. SETTLED DECISIONS (do not revisit — one line each + ref)

- **Persistence:** code branching = git, unlimited; chat branching = NONE
  (linear-with-checkpoints). Snapshots = pointers, not copies. Single
  `session_id="qt_session"` (B1 may revisit reuse-vs-new). The STORE is the source of
  truth for the counter, context-files table, and chat render — never the in-memory list.
- **Token counter = ONE function** (`compute_context_tokens`): server-exact when
  available, else `estimate_tokens + system_skills_tokens()`. Trigger AND UI label both
  call it. The ~6k system/skills baseline is real prompt cost. (patch81/97)
- **Compaction = SEGMENTED append-only** (patch99): each fold summarizes ONLY its new raw
  turns → one L1 over that range; summaries never re-summarized; non-overlapping,
  contiguous. KNOWN-BENIGN, do NOT "fix": a GAP after a manual keep-tail fold; ACCRETION
  until L2 roll-up; an OVERLAP from a non-contiguous L2's unioned range. (context-mgmt §5.6)
- **Eviction = OVERLAY** (`in_context=2` + stub), the third axis, not a delete (patch100).
- **KB stores FINDINGS (facts about file CONTENT), never VERDICTS (task-fitness).** The CAR
  rating is transient session state, never persisted. (context-mgmt §6.4)
- **L2 roll-up = SELECTIVE** (user checkbox OR agent tool, one shared core; patch145/146).
  Non-contiguous allowed (benign overlap). L2 bars not rollable (L2→L3 is the KB-homed
  digest, §8-E-B5).
- **Skill = a governed, bracketed span**, not a tool call. EXPLICIT `use_skill`/`end_skill`;
  the skill defines its own stop-condition; NO auto-close heuristics. **`write_authority`
  is a HARD gate** (a `read` skill blocks write/shell via the same gate that enforces
  agent-mode — one gate, two callers). Folder homes only (`<name>/SKILL.md`). Active state
  is spine-authoritative, injected each turn as `## ACTIVE SKILL`, never stored. (Full
  model: `skill-system.md`. NB: "WRITE_TOOLS" is a CONCEPT name — the disk mechanism is
  `file_tools._jail` + `agent_mode`/`write_authority`; no literal `WRITE_TOOLS` constant —
  `skill-system §4.2`.)
- **Render = thin JS projection behind the `window.*` contract** (patch116-118). PySide is
  correct; no TS port. The seam is SACRED — survived the Phase-D decomposition intact. DOM
  container id == `tool_call_id`. Live DOM stays bounded: after a fold, no `in_context=0`
  node in `#chat`, enforced via the store-driven blacklist (`folded_turn_dom_ids` →
  `pruneFoldedTurns`, patch234/235). Resolve removals from the store, never infer survivors
  from flat DOM.
- **Debug = a permanent toggleable CHANNEL system** (`core/debug.py`), not one-shot probes.
  Channels independently on/off from Settings; two crash-safe sinks; core stays
  headless-safe. Probes are the acute single-bug tool; promote a long-lived probe to a
  channel. (engineering-lessons §6.3)
- **Context curation (Phase-A constitution):** ONE manifest keystone (`context_manifest()`)
  feeds BOTH the Token Inspector and the agent cleanup skill — one algorithm, two faces.
  Three removal levels: L1 **drop** (`status='dropped'`, recoverable) · L2 **collect**
  (gather dropped stubs, recoverable) · L3 **delete** (hard, §0.2-gated). Dedup = ALGORITHM
  (exact length+hash), staleness = HEURISTIC (soft rank, never a trigger). Two cleanup
  modes: cheap (metadata only) / deep-evaluate (load + judge — the differentiator). (Full
  model: `context-management.md §2.4-2.6, §6.`)
- **Auto-evict policy DEFERRED** — agent-driven + deliberate only.

---

## 3. CONCEPT LEDGER (the staleness dashboard)

The deep model of each pillar lives in `concepts/`, greped on demand. This table is the
thin derived index: a concept whose **last-verified patch** lags HEAD AND whose code
anchors were touched in that gap is presumptively stale — grep + check it, then bump its
header-card stamp (READ_FIRST_CLAUDE §10.2). The concept header-card is authoritative; this
is the scan view.

| Concept doc | Covers | Last-verified | Drift risk |
|---|---|---|---|
| `append-only-spine.md` | event log, 3 streams, one seq clock, overlay-not-mutation, the carve-out, snapshots-as-pointers | patch356 | LOW — synced 356: snapshots BUILT (339-355), §7.3 resolved (single qt_session + view-truncate), schema 31. |
| `context-management.md` | context as curated memory, the manifest, fold/evict/drop, 3 removal levels, deletion ethics, dedup-vs-staleness | patch337 | **MED** — A2-A5 now built (was "not built"); patch refs need 329-337. `'hidden'`→`'dropped'` rename still pending (accurate). |
| `skill-system.md` | governed bracketed spans, write_authority, the one gate, span attribution, active-skill injection, thinking routing | patch217 | **MED** — 387/388 added `thinking:` frontmatter routing + path-conv dedup + text-edit skill; doc owes a thinking-router section. |
| `engineering-lessons.md` | probe-first, one-algorithm, assembled-view-lies, the named traps | patch338 | **MED** — owes two new lessons: verbatim-extraction breaks call-resolution (335/336) + two-write-paths-to-one-source (338) + greedy-sampling thinking loops & self-defeating smoke assert (383/384). |

---

## 4. DONE LEDGER (built & verified — do NOT rebuild; grep patchNN for mechanics)

Phase-level compression: what shipped + the patch range. Mechanics are in the patch log;
the model is in `concepts/`.

- **Compaction-bar UX + L2 rollup root-cause — COMPLETE (392-401).** THE live L2
  failure was a missing `import json as _json` in store_compaction (323 extraction
  leftover, NameError eaten by the fn's own except — the 335/336 class AGAIN; found
  by headless probe with stubbed LLM, 399). 394 = bar ALWAYS closes (error rides
  compaction_end). 397 = level styling/label at BIRTH + summary_tokens via
  count_text (count_message can't read .summary). 401 = L2 bar born IN PLACE
  (insertBefore first selected bar, focus, superseded L1 bars removed from live
  DOM on success; append-to-end stays the no-anchor fallback). Chrome: braille
  spinner + 0.1s timers incl. final value (392/393), live ticker accumulates
  (400), data-tokens sum on the rollup button (398), 'tokens'/'t/s' labels
  (395/396), skip-next checkbox removed (393). PRIORITY ZERO persistence
  CONFIRMED CLOSED this session (turns 2191->2197 survived relaunch; 383 echo-trust
  observed live: "ground truth - no re-read needed", zero re-reads).
- **Live-diff race fixed + cap (386).** The mangle root: per-signal (non-coalesced)
  watcher debounce -> a second _do ran load_script mid-typewriter, timer typed
  stale-offset fragments into the new text. Fixed: coalesced debounce, echo
  suppression (animate_edit updates _last_loaded_text; old==new -> skip),
  _cancel_live_typing before any plain reload, live_diff_cap setting + spinner.
- **Skill thinking router (387/388).** Skill frontmatter `thinking: on|off` ->
  per-request enable_thinking + Qwen non-thinking preset (0.7/0.8), restored via
  _skill_sampling flag; core.md edit-tool precedence (replace_text default,
  write_file = NEW files only, no drafting in reasoning); thinking: off on 6
  procedural skills; path-conventions boilerplate deduped into ONE core.md global
  section; new text-edit skill (fragment translate/rewrite recipe). Routing fires
  only on use_skill — bare edits still think.
- **Agent loop discipline (383/384).** core.md edit-state ground-truth contract +
  shell-sed-edit skill + replace_text changed-region echo (383); Qwen-spec request
  sampling replacing hardcoded temp 0.3 + dead thinking_budget_tokens removed, models
  YAML presence_penalty -> 1.0 (384). Root cause of the re-read/1min loop: near-greedy
  sampling in thinking mode + no after-edit ground truth. Retest pending (SS9).

- **Phase E / B1 — Snapshots — COMPLETE (339-355).** PANEL shipped (349-355): list/detail/create/restore tab, reuses WorkshopPanel add_section, routed through the suppressible confirm() helper (checkbox + Learn-more link). Plus the help/Library system (350-353: docs/help corpus + QTextBrowser viewer + popup->help loop) and the design+persistence pass (354/355: thin grey-blue handles, persisted split sizes + nav expand-state) + the ui-theming skill. BACKEND (339-348): create/list/get +
  restore (§0.1 append-only: a `restore:<snap_id>` session event; the assembler
  resolves the active chat ceiling from the latest restore, all read sites
  inherit it — one algorithm). git restore = stash-first checkout (341), never
  --hard. Controller create_snapshot_now/do_restore_snapshot (347). SnapshotListTool
  agent read, NOT a WRITE_TOOL (348). B1 COMPLETE — panel shipped 349-355.
- **Live in-editor diff animation — COMPLETE (357-361c, 374-381).** replace_text/replace_regex
  animate old→new in Monaco via the word-level per-region TYPEWRITER (379: token LCS -> changed
  regions, deleted + retyped char-by-char BACK-TO-FRONT so offsets never drift; reentrancy-guarded
  377). EXTERNAL changes (shell sed / agent edit / external editor) also animate: a QFileSystemWatcher
  (380) reloads the open buffer, and 381 diffs old-buffer vs new-disk through the same typewriter.
  Settings: 3-col UI, live speed label, auto-reload after Download Monaco (374/375). via the
  DB-safe `ToolResult.live_diff` field; ai_client emits args+live_diff on tool_execution_end;
  the GUI-thread router (agent_controller ~1968) fires `_fire_live_diff` -> workspace.animate_edit
  -> `window.animateEdit`. Settings has an agent-free "Test live-diff (5 edits)" button +
  persisted `live_diff_view` toggle. The animateEdit JS lives in monaco_editor.html.tpl and
  only reaches the page after "Download Offline Monaco" rebuilds the cached monaco.html.
  apply_patch/write_file do NOT animate (details=str / no diff) → §9. SCARS: tuple-in-details
  crashes save_turns (360 reverted); .tpl edits invisible until cache rebuild.
- **Phase A — context-curation pillar — COMPLETE (237-272, 329-337).** Manifest keystone
  (A1 237/237b, reconciles to assembler delta 0) · Token Inspector (A2 238-263, reconciles
  to chat counter delta 0; Python-side sort, restore column, persisted state) · cleanup
  primitives drop/collect/delete (A3 264/268, disk-verified; L3 UI-only) · skill-body
  whole-turn dedup (A4 270/271/270b, span-aware, lossless, idempotent) · `context-cleanup`
  agent skill + gated agent-delete (A5 329-333) · Token-Inspector render bug fixed (335/336,
  the verbatim-extraction call-resolution class) + §11 invoke-assert guard (337).
- **Phase D — structural decomposition — COMPLETE (308-321).** God-Classes decoupled (git
  isolated, replay unit-testable, FileTreeModel race killed) — a coupling goal, not a
  line-count goal; controller/store stay large by design. D3 git_tools (308) · D2a/b/c
  threads/replay/bridge (309-311) · D1a file_tree_state pure math (312) · D1b checked-set
  source of truth + modelLoaded restore, killed the 109-115 settle race (313-319) · 318
  re-cut + singleShot cleanup (320/321). D4 theming DEFERRED (cosmetic).
- **Store decomposition — COMPLETE (322-326).** `session_store` 2483→~570 by lifting 5
  family modules behind re-export shims (store_cleanup 322, store_compaction 323, store_skills
  325 (gathered by no-op reorder 324 first), store_files 326) + spine comment-diet. store_db
  base extracted (329) — killed the store_* bottom-import cycle.
- **agent_controller decomposition (327-328).** Threads → shared/threads.py (327, verbatim+
  shim); dead `_dedup_*_in_store` swept (328). 2179→~1975.
- **A.5 freezes — RESOLVED (290-307).** Tool-burst + Workshop-open GUI-thread blocks moved
  off-thread via `_StoreScanThread`. `watchdog` kept as a debug channel.
- **Spine & git:** schema + spine + chat persistence + replay (27-29b, 29-36a, 46);
  commit-on-edit repair (134/134b).
- **Counter & compaction:** token counter unified (81/97); segmented non-destructive
  compaction (35-99); eviction + knowledge loop (100-108); L2 roll-up manual+agent (145-148);
  read-stacking dedup + evict render (167-188).
- **Skill pillar — COMPLETE:** governance + enforcement (189-191); folder homes (192); spans
  + container + CSS (193/195); skill-log panel + LIFO pairing (194a-203); scripts + name
  hard-fail (215/216); column persist (217); active-skill spine-injection fix (212/213).
- **Debug channels (204-214) + watchdog (297).**
- **Hide/restore (B1 steps 1+2):** whole-turn drop + grey + live restore (218-224); chat-menu
  UX (225-230). OOM fix: store-driven bounded-DOM blacklist prune (234/235).
- **Store/replay perf (282/283/285):** `loaded_files_in_context` indexed (`chat_turns.path`,
  schema 30→31); bounded chat replay (21k→2.2k DOM nodes).
- **Preset-deselect checked-set bug — FIXED (338).** `shared/context.py _apply_selection`
  rebuilt `model.checked` authoritatively before the emit (the 3rd D1b writer).
- **Legacy/rename/identity (132-157); explorer/presets/UX (109-168).**

---

## 5. SCHEMA REFERENCE (user_version 31)

```
events(id PK, ts, seq INTEGER UNIQUE, stream, type, session_id)
   -- type includes skill_start / skill_end on the SESSION stream (no new table)
seq_counter(id=0, value)
sessions(id, started_at, summary)
fs_commits(event_id, sha, branch, file_path, original, patch, tool, reverted, chat_seq)
chat_turns(event_id, role, content, thinking, tool_calls_json, details,
           status DEFAULT 'active',      -- active | dropped (disk literal: 'hidden')  [user axis]
           pinned INT DEFAULT 0, token_count INT,   -- token_count NULL on disk; manifest computes live
           in_context INT DEFAULT 1,     -- 1 active | 0 folded | 2 evicted  [compaction axis]
           evict_stub TEXT,
           path TEXT)                    -- patch282 (schema 30->31): indexed loaded_files
summaries(event_id, stream, level, covers_from_seq, covers_to_seq, body,
          supersedes_json, in_context INT DEFAULT 1)   -- L1 home; L2 supersession substrate
kb_notes(event_id, title, body, source_from_seq, source_to_seq,
         relates_to_paths, tags, status DEFAULT 'active', supersedes, skill TEXT)
skill_spans(event_id PK, name, write_authority, relative_path)   -- detail; spans ride the
                   -- events spine via skill_start/skill_end types; paired LIFO
snapshots(event_id PK, name, created_by, chat_until_seq, fs_sha, manifest_json)   -- B1
pending_diffs(event_id, file_path, original, proposed, tool, status DEFAULT 'deferred') -- B2
pending_tasks(event_id, kind, payload_json, status DEFAULT 'pending')          -- continuations
documents(event_id, kind, path, body)                          -- B5 L3 digest + delete_log (332)
search_index USING fts5(event_id, kind, title, body)                           -- B3 (unwired)
-- tasks(...) : §8 Phase E-B6 (intent/goals; NOT pending_tasks):
--   event_id PK, title, body, kind(bug|feature|refactor|debt|chore),
--   milestone, preset_path, relates_to_paths, kb_refs,
--   status(open|active|blocked|done|dropped), source_from_seq, source_to_seq
```

**Two-lifetime rule:** `pending_tasks` = runtime CONTINUATIONS (deferred diff, confirmation;
~one session). `tasks` = INTENT/goals (milestone-linked, carry a preset + KB links, span
weeks). The Workshop board is a VIEW over `tasks`.

Config: `app_config['debug_channels']` = `{channel: bool}`; `.dev_center/agent.json` =
per-project agent name; debug logs `.dev_center/logs/debug/session_<ts>.log`; inspector state
`token_inspector_*`; `allow_agent_delete` (patch333).

---

## 6. ENGINEERING LESSONS (pointer)

The hard-won discipline — probe-first, one-algorithm-not-one-call-site, the assembled-view
lies, the named traps — is distilled in `concepts/engineering-lessons.md` and enforced as
workflow in `READ_FIRST_CLAUDE` (§4, §4a, §6, §7). Read the concept doc before touching
unfamiliar code; this roadmap does not restate it.

---

## 7. INVARIANTS — must not regress (read before any structural move)

- The **append-only event spine** (monotonic `seq`, overlays not mutation; §0.1). User
  deletion is the only carve-out (§0.2).
- The **strict JS/Python boundary** (`window.*` + `QWebChannel`; web view a dumb projection)
  — intact through the Phase-D decomposition.
- **Thread-safety** (`QThread` + queued Signals: `_StoreScanThread`, `_TokenCountThread`,
  `_L2RollupThread`, `_IdleCompactionThread`, `ReviewBridge`) — preserve cross-thread
  marshalling; validate with `test_agent_review.py` (pytest-qt) before AND after any move.
- The **single token-counter source of truth**; the `ui_qt/components/` + `shared/` package
  decomposition.
- The **one skill/agent gate** (one enforcement point — never a second gate).
- The **debug-channel chokepoint** (`debug.log`) — no raw `global_logs.append("[TAG]")` creep.
- The **bounded-DOM invariant** — after a fold, no `in_context=0` node in `#chat`; removals
  store-resolved.
- The **manifest reconciles** — Inspector total == chat counter (delta 0); manifest
  reconciles to the assembler (delta 0). Any new cleanup op preserves both.
- The **store_* base-module dependency** — siblings import spine primitives FROM `store_db`,
  never re-export-cycle back through `session_store` (329 killed the cycle; don't reintroduce).

---

## 8. BUILD ORDER — THE FRONTIER (detail grows here)

*Rule: build everything whose foundations are present; defer only what depends on absent
systems. Each patch anchor-validated, dry-run first, ONE heredoc (READ_FIRST_CLAUDE §1).
Confirm the mechanism on disk before trusting any claim. COMMIT between batches (§7).*

The structural pillar is CLEAN (Phase A/D/store-decomp complete, freezes gone). The
frontier is **Phase E persistence**, opening with B1.

### Phase E — Track B persistence (depends only on spine + git, both built)

**B1 — Snapshots: PANEL remaining (backend DONE 339-348).** Backend create/list/
restore + restore-ceiling + agent read-tool are on disk and smoke-verified. LEFT:
a Workshop panel (create / list / restore buttons) wired to the controller methods
`create_snapshot_now` / `do_restore_snapshot`. A NEW PANEL + render wiring — own a
fresh session, do NOT tail-splice (the 233 container-id lesson). Old build-spec is
in the 339-348 patch log + git; not restated here.

<!-- spent B1 backend spec removed at checkout 348 (§10.2); see patch log -->
- **What it is:** a snapshot copies nothing — it records `chat_until_seq` (the chat view
  ceiling) + `fs_sha` (the git checkout target) + `manifest_json`. Append-only: creating
  one is an appended `session`-stream event; restoring one is an appended restore intent,
  not a rewind (§0.1).
- **Decisions OWED before cutting (genuine scope calls — see baton):**
  1. *session-id on restore* → keep single `qt_session` + truncate the chat view to
     `chat_until_seq` (RECOMMENDED — append-only makes old seqs stable; restore is a view
     ceiling + an appended event), or spawn a new id? (append-only-spine §7.3 owes this.)
  2. *dirty working-tree on restore* → `stash`-first then `checkout fs_sha` (RECOMMENDED —
     restore is reversible everywhere else; a silent clobber of live edits is the one place
     B1 could lose untracked data), or hard checkout?
  3. *v1 scope* → create + list + **restore** (RESTORE MUST be in v1 — it's the whole point;
     it's the recovery net for the delete skill).
- **Restore composition (primitives confirmed on disk):** checkout `fs_sha` (git_tools has
  the checkout machinery) → reload → truncate the chat view to `chat_until_seq` (the
  assembler / `load_turns` are seq-aware). Captures undo-rollup state for free (it's just
  `in_context` flags on the spine). Manual create + auto-on-clean-close.
- **Wires:** a read tool shaped like `ContextManifestTool` (tool_registry); a Workshop panel
  (main_window `addTab`/`add_section`). NOT a WRITE_TOOL.
- **Concepts to sync after:** `append-only-spine.md` (§3.5/§4.4 snapshots, §7.3 session-id);
  likely a new snapshot section.

**B2** — Diff deferral + pending-task persistence (`pending_diffs`/`pending_tasks` exist).
**B3** — Project Hub / Activity panel (one `events` source; lenses = SQL WHERE; FTS5 search;
DB-backup slot).
**B4** — Undo stack + agent tools (git-native pickaxe).
**B5** — KB evolution + **L3 digest** data home + injection (a `documents` `kind='digest'`
or pinned `kb_note`, injected at session start into `[KB index]`; update = ONE LLM call over
current-L3 + L2s-since → new L3 SUPERSEDES old. TRAP: L3 is a FINDING about the PROJECT,
never a transcript digest). Session/project METRICS = manifest aggregations, ZERO new
per-eviction storage (context-mgmt §8.3). Record the finding-pointer link on the evicted
turn here (context-mgmt §7.2).
**B6** — Workflow engine + End Session + `tasks` table + todo board + L3 update + multi-level
assembly (greedy fill across levels at build time).
**B7** — Synthesis / roadmap generator (`core/corpus.py`; can regenerate this file).

### Phase C — Core backend & context tools (foundations present; opportunistic)
- **UNDO-ROLLUP** `undo_rollup(l2_event_id)`: flip the L2's `supersedes_json` L1s back
  `in_context=1`, set the L2 `in_context=0` (append-only, recoverable both ways). UI on the
  L2 bar. Pairs with A3-pin.
- **A3-pin — context-restore pinning.** Wire "restore to context" to `pinned` → assembly
  emits the range raw, summarizes recent that must yield. (`pinned` column + disabled stub
  exist.)
- **Compaction-bar tokens (REAL build — `tokens_folded` does NOT exist, only `summary_tokens`).**
  Sum `chat_turns.token_count` over the folded range AT FOLD TIME, persist into summary
  details, read in BOTH controller payload sites (replay must NOT query per-bar — the
  patch54a flood guard), render `Total: 26k → 543 tok`.
- **Agent roll-up automation POLICY** (tools exist, patch146): prompt guidance (disposable
  bugfix segments yes; precious early-roadmap segment no).
- **Semantic compaction V1.** LLM picks the cut from a cheap turn manifest — still ONE
  contiguous fold. SAME manifest shape — reconcile with `context_manifest()` (likely one
  parameterized manifest) BEFORE the second consumer (context-mgmt §6.7).
- **Guarded compaction-delete + backup LOAD** (backups exist; no load fn — pairs with
  UNDO-ROLLUP / A3-pin / the L3 delete machinery).
- Batch apply/discard diffs; recently-modified tab; Workshop `QSplitter`; settings soft/hard
  limits panel; editor `open_text_buffer`; per-file token export.

### Phase B — Chat-render & panel polish (renderer stable)
- **Copy feature (SPEC LOCKED).** Two `_msgTools` items: Copy (clicked message) / Copy turn.
  ONE remembered Visible/All switch (`copy_mode`). Visible → DOM walk honoring `.collapsed`,
  skip chrome. All → STORE via a `bridge.py` @Slot (reuse `serialize_conversation`). Anchors:
  `_msgTools` chat_render.js ~234, `.dots` router ~1034, `serialize_conversation`
  compaction.py ~184. (bridge moved to `ui_qt/bridge.py` in D2c.)
- **Per-container stable IDs (own session — blocks L2 collapsed-container, all-container
  menus, container copy).** `#chat` is FLAT; `.msg` carry `data-turn-id` but containers have
  no stable id (the 233 failure is direct evidence). A real render-router patch — own fresh
  session, do NOT tail-splice.
- **Naming debt: `hidden` → `dropped`.** Sweep JS + SQL + notes (§2.6 locks the word).
- Row-snap scrolling; editor-panel token counter; explorer token-export.

### Phase F — New product direction (DESIGN-LOCK LATER — stubs, not build-detail)
1. **Chat mode + personalities → TUTORIAL mode.** A new `chat` agent mode with selectable
   personalities, managed *like* skills (`.md` + frontmatter) but a SEPARATE registry, NO
   `write_authority` (voice shaping ≠ governance span). Sibling to the skill system
   (`skill-system §7.2`). Needs a design pass.
2. **Codebase interdependency made visible.** Leading approach: an `ast`-derived import/call
   GRAPH stored as a `documents` artifact, rendered + injected like the L3 digest —
   dependencies are a GRAPH (exact, symbolic), not a similarity problem; vectors are the
   WRONG tool until a fuzzy "what code is about X" need over a too-large corpus (later, with
   B7). Discuss symbolic-vs-vector first.
3. **Agent retrieval discipline — targeted read vs whole-file.** A grep/line-range skill
   (read only the matching span). Same read→extract→drop pattern as the cleanup skill +
   `evict_context`/`drop_turns`; build with A5's successors, they share the manifest + ops.
4. **Onboarding hard-reset.** A "reboot / restart project" button in the onboarding surface
   that re-runs ALL onboarding phases fresh on an existing project (a hard reset). Distinct
   from the half-built first-run wizard (§9). Design-light; depends on the onboarding-phase
   machinery already present.
5. **Scenario / demo engine (capstone — depends on B1 + F1).** Loadable "scenarios" (a
   faulty chat the cleanup skill restores; buggy code the agent debugs), each with a scripted
   agent start-message, a multiple-choice polling tool, and a dedicated start + end — an
   interactive playable session that demonstrates the agent's capability. A scenario IS a B1
   snapshot you load; it uses the polling UI; it rides tutorial-mode personalities (F1).
   Build after B1 (snapshots = the load mechanism) and F1 (personalities = the voice). F1's
   tutorial bullet is the voice; this is the engine.

### Verify-first (re-confirm if touched)
Token counter label==trigger; no auto-compact below ~49k; batch ceiling ~24k; render
markdown/bridge/replay/tool-calls; commit-on-edit lands SHAs (spot-check each session);
skill spans pair cleanly; debug channels toggle (all-off → near-silent startup);
active-skill line injects; **after `compact_now`, `#chat` holds no `in_context=0` node.**

---

## 9. LOOSE ENDS (track until cleared)

- **Token-counter / file-view desync on UNLOAD (regression).** [UNLOAD] folds the result but
  the context-files panel, Token Inspector, and chat counter do NOT refresh and disagree — a
  §7 manifest-reconcile regression. The unload path likely skips the refresh trio
  (refresh_active_files + _refresh_token_counter + refresh_token_inspector) the other mutators call.
- **Agent sandbox jail-root.** Confine the agent to a `test_agent/` folder — likely just a
  `file_tools._jail` root config (the gate exists, §2), NOT new machinery. Distinct from the
  PROMPT issue: the agent SEARCHED for `read_first.md` instead of opening the exact named path
  and edited the wrong file in docs/. The agent is currently UNSAFE to run on the real repo.
- **"New chat" button.** Home = chat panel (chat-lifecycle action), not snapshot panel.
  Depends on persistence fixed first.
- **apply_patch / write_file live-diff animation.** details=str (no (old,new) tuple) so they
  don't animate. Read pre-write bytes to build the diff, or have these tools set live_diff too.
- **Agent re-read/reasoning loop — FIXED 383/384, RETEST PENDING.** Root cause was
  TWO-fold, neither the hypothesized core.md-only fix: (1) stream_llama hardcoded
  temperature 0.3 — Qwen3 thinking mode loops under near-greedy sampling (the captured
  trace showed ~80% of the lost minute was "Done. Wait." reasoning churn, not re-reads);
  (2) no after-edit ground-truth contract. 384 sends Qwen-spec sampling (0.6/.95/20/
  min_p 0/presence 1.0, options-overridable) + drops the no-op thinking_budget_tokens;
  383 adds core.md "Edit-state discipline" + rules-1/2 scope note, a shell-sed-edit
  skill (escaping recipe, no per-call re-derivation), and a replace_text changed-region
  echo. models YAML presence_penalty 0->1.0. convert_to_llm was ALREADY thinking-clean
  (history feedback = false lead). REMAINS: real-session retest (rerun the sed-translation
  trace; expect short thinking + echo-trust); replace_regex/apply_patch get the 383 echo
  when next opened.
- **Auto-reload dirty-buffer guard.** 380/381 auto-reload the open buffer on external disk
  change with NO check for unsaved Monaco edits — an external change clobbers in-editor work.
  Acceptable for the agent-edits-disk workflow (the common case) but add a dirty check before
  reload if hand-editing + external writes ever coincide.

- **store_compaction <-> session_store import cycle — TWICE-DUE, decouple next open.**
  BIT AGAIN patch399 round: a probe importing store_compaction first exploded
  (`save_compaction_turn` partially-initialized), and the SAME extraction left
  `_json` unimported (the live L2 failure). Lift `_message_from_row` +
  `_serialize_tool_calls` to store_db (base); session_store re-exports.
  ALSO owed: §11 invoke-assert for rollup_summaries (stubbed LLM) — the keystone
  list missed this path.
- **(was) pre-existing latent cycle note:**
  store_compaction line-8 imports `_message_from_row` FROM session_store while
  session_store re-exports the compaction family back — a back-edge. Resolves only
  on session_store-FIRST import; `import store_compaction` first explodes. 329 killed
  the store_db cycle, not this one. Order-dependent; surfaced by a 339 smoke. Decouple
  by lifting `_message_from_row` to store_db (base) the next time the file is opened.

- **Token-Inspector polish cluster (user items, 2026-06-10; one patch-set + one bridge patch).**
  (a) role sub-groups inside Chat (user/assistant/tool_result) with token sums on
  each sub-header; (b) drop the "folded" text suffix — grey already means
  not-in-context; move WHICH state (folded/evicted/dropped) into the row tooltip
  (three states share grey — don't lose them); (c) active-row token numbers white
  like the row name; (d) folded rows render full_tokens muted/parenthesized
  "(312)" — stored-size vs context-cost made visually distinct (the number is
  deliberate: reclaimable insight, not counted in the reconcile); (e) double-click
  jump-to-seq: compaction rows -> bar via data-from + scrollIntoView (the existing
  §9 scroll-to-seq bridge item); active turns via data-turn-id; folded turns
  redirect to their covering bar (bounded-DOM: no node exists).
- **Compaction navigation + policy cluster (2026-06-10).** Inline chat line on fold
  start: "Compacting N turns -> jump"; an "auto-jump to compaction" setting (matters
  for AUTO-triggered folds); in-place birth for L1/agent rollups (401 covers only the
  button path — fallback still appends); AUTO-L2 trigger when the standing L1 stack
  exceeds a token threshold (ACCRETION hit 29 bars live) — gate via the §9
  curation-policy ladder, suggest-then-confirm first.
- **Server-log follow feature.** Toggle on the LLM-server log panel: tail the
  llama --log-file (byte-offset + 500ms QTimer read — no subprocess, dodges the
  infra-in-UI item), "Clear log" truncate button + auto-truncate above a size cap.
  USER adds `--log-file {log_file}` + parameter to the model YAML (one edit, needs
  one server restart; past output is unrecoverable — fds bind at launch).
- **Monaco: agent edits must be ONE undo step.** Agent writes hit disk -> buffer
  reload (setValue/new model) resets the undo stack -> Ctrl+Z dead. Fix: apply
  external changes via pushEditOperations on the EXISTING model wrapped in
  pushUndoStop boundaries (whole agent edit = one undo). Touches
  monaco_editor.html.tpl (Download-Monaco rebuild scar) + must coexist with the
  379 typewriter + 380 watcher echo suppression.
- **core.md post-tool confirmation rule (agreed, one-liner).** "When a tool result
  confirms the requested change succeeded and nothing remains, reply with a
  one-line confirmation — no re-verify/re-derive." Shaves the observed post-edit
  thinking churn; the deterministic no-think continuation stays parked behind the
  eval harness.
- **Dead skip-next plumbing sweep.** 393 removed the checkbox; _on_skip_next_toggled,
  bridge.set_skip_next_compaction, controller _skip_next_compaction remain dead.
- **suspend-button tooltip** (the 393 leftover; anchor in components/chat.py).
- **Hardcoded "qwen3" adapter ids** (397 + friends): resolve adapter_id from the
  active model config — prerequisite for Gemma/API models; counting calibration is
  the ONLY per-model piece, the spine/overlay machinery is model-agnostic.
- **Replayed compaction bars: data-tokens + DOM ids.** Replay feeds summary_tokens
  (line 158) but pre-398 bars lack data-tokens (sum silently partial); 401 in-place
  needs replayed bars to carry ids or the fallback fires after restart.
- **L1<->L1 summary overlaps observed live** (small bars inside 279-925 / 290-1066
  giants): NOT the documented benign L2-union class — likely manual keep-tail folds
  over folded ranges; "expand will be ambiguous" is real. Audit when compaction next
  opened.
- **Seq badges on chat messages** (dev aid): tiny per-turn seq labels behind a debug
  channel (toggle off, not a removal patch later).
- **Chat-panel expand arrow anchoring**: expand should grow downward so the arrow
  stays put (click-same-spot collapse).
- **Concept sync owed (this checkout's debt):** engineering-lessons.md +2 entries
  (error-paths-close-UI-state, 394; extraction-class repeat + invoke-the-keystone,
  399) on top of the already-owed 383/384/386 set; context-management.md owes the
  L2 mechanics delta (397-401).
Real debt only; cosmetic-forever and done items are pruned at checkout.

- **Preset selection not re-applied on restart.** The selected preset has no
  effect on the explorer checked-set after app restart (user report 2026-06-09).
  Likely the D1b restore path vs preset apply ordering.
- **Export.txt: "include selected files tree" missing.** The selected-files tree
  is not printed into the export; when multiple files are selected the tree must
  print ONCE, not per file (user report 2026-06-09).
- **Monaco redownload needs full app restart.** 377's setUrl+reload still serves
  the cached page; fix = cache-bust query (monaco.html?v=<mtime>) or show a
  "restart after re-download" message. Low priority.
- **387 retest — HALF DONE.** Bare-edit path VERIFIED live (echo-trust, no re-read,
  fast; thinking churn bounded). STILL PENDING: text-edit/shell-sed-edit skill run
  expecting NO thinking trace (the actual 387 target); live-diff external-sed single
  animation; > cap plain reload.
- **Agent-eval cluster (the "bulletproof" path — decided 2026-06-09, build after retest).**
  (a) REGRESSION HARNESS: 3-5 canned headless tasks against the live model
  (translate paragraph / rename function / grep-and-report), asserting TRACE SHAPE:
  thinking tokens < N, no whole-file re-read after own edit, correct tool chosen,
  no write_file for fragment edits. The retest trace IS the first test case.
  Behavior fixes without this regress silently.
  (b) NO-THINK HEURISTIC for skill-less turns: short user msg + edit verb + no
  analysis keywords -> enable_thinking=False. ONLY if the retest shows the agent
  does not self-enter skills; the 387 router covers skill spans already.
  (c) `trace` DEBUG CHANNEL: per-turn thinking-token count, tool sequence,
  re-read count — makes every future behavior bug a grep, not a screen recording.
  Fits core/debug.py channels as-is.
- **Harness-stability skill cluster (decided 2026-06-09 — the next goal after
  retest + PRIORITY ZERO).** Three skills make the agent self-verifying:
  (a) `verify-run` (thinking: on) — THE biggest gap vs codex/Claude Code: run the
  project's smoke/pytest via execute_bash, parse failures into a tight summary
  (test name + assert + 3-line traceback tail, never the full dump), feed it back,
  loop edit->run->read->fix. Stop condition: tests green or failure reported with
  the implicated file/function. Requires the sandbox jail decided FIRST.
  (b) `git-ops` (write_authority: shell, thinking: off) — diff review, staged
  commit, revert THROUGH the spine machinery (fs_commits/shadow branch), never
  raw destructive git (no --hard, no force). We have better infrastructure here
  than pi; it is just not exposed as a skill.
  (c) `code-debug` (thinking: on) — the probe-first escalation ladder as a
  code-side sibling of forensic-context-investigation (the template: descend
  rungs, confirm layer+artifact, deliverable = a FINDING, the fix happens outside
  the span). Encodes READ_FIRST §4a for the embedded agent.
  PRIORITY ORDER for "make the agent stable": 1. sandbox jail (§9 — agent still
  edits the real repo; codex sandboxes by default), 2. verify-run (the
  test-feedback loop is the quality edge, not smarter editing), 3. eval harness
  (above), 4. git-ops + code-debug.
- **Curation policy ladder (§8-C successor stub — mechanics built, policy absent).**
  WHEN does the agent curate unprompted? Trust ladder: token-threshold crossed ->
  agent SUGGESTS context-cleanup -> user confirms -> later: autonomous within
  bounds (exact is_duplicate_of drops only, never staleness). The auto-evict
  deferral (§2) stays; this is the deliberate path toward it. Mechanics refs:
  context-management §5/§7.
- **Restore+continue = a ONE-LEVEL fork (B1 design framing, decided 2026-06-09).**
  Tree-branching stays REJECTED (§2: linear-with-checkpoints; snapshots give the
  side-quest workflow). But the 362-367 stranded-turns loose end IS a de-facto
  fork: turns after a restore live above the ceiling. Resolve its semantics
  deliberately (auto-resume past-restore turns vs explicit restore_clear) as the
  bounded answer to branching — define the one level, build no tree.

- **Restore-then-continue has no auto-resume (362-367 root cause).** A restore freezes the chat-view ceiling at the snapshot's `chat_until_seq`; turns appended AFTER the restore stay above it and are invisible to context until a manual `restore_clear` (366). Two test restores stranded 103 live turns this way. B1 DESIGN CALL: should turns with seq > the restore-event seq stay live automatically (ceiling excludes only the truncated range), or is explicit un-restore the intended model? (append-only-spine §7.3.)
- **Counter reconcile residuals (362-367, benign — log don't fix).** (a) ~-7 tok: a tiny dup re-read counted by the inspector Files bucket but not the panel (read_first.md re-read). (b) ~-352 tok manifest/assembler delta: summary framing (`_summary_message_from_row` vs CompactionMessage), ~3% on summaries; loosen the reconcile test to <=500 or unify the summary tokenizer. (c) read_first.md GHOST: a failed read (file not found) still made a tool_result turn that counts ~13 tok — failed reads should cost 0 / not be turns.
- **Flag-contradiction rows (latent, separate bug).** ~300 rows carry `in_context=1` + `status='hidden'`/`'dropped'`, plus `in_context=2`+`active`. The two axes (compaction in_context / user status) desynced on real rows — a mutator wrote one axis without the other. Audit the mutators; not in the counter critical path.
- **Startup chat-save (unexplained, observed 2026-06-09).** Chats appear to save on startup; not touched by 362-367 (none went near save_turns). Possibly the appended `restore_clear` event triggering a save cascade, or pre-existing. Confirm before the PRIORITY-ZERO persistence work.

- **Phase-D residual.** ~208ms `_drive` glyph-repaint on fs-refresh (N proxy repaints,
  inherent — needs a deeper FileTreeModel data/view batch, low priority). `ReviewBridge`
  defined twice (main_window + agent_controller) — dedup if not already. GPU-read watchdog
  `_refresh_gpu_state` blocks ~152ms on the GUI thread at startup — move to a worker.
- **External-review harvest (verified, scheduled).** (a) infra-in-UI: `settings.py` runs
  docker/pkexec/systemctl via subprocess in Qt slots (778-874), 859 docker-build sync + no
  timeout (latent freeze) — extract `core/system_ops.py`, async via signals. (b) thread
  `deleteLater` leak: `_insp_threads`/`_tok_threads` manual `isRunning()` lists (1663/1721),
  no `deleteLater` — add `th.finished.connect(th.deleteLater)`, affinity-gated. (c)
  bare-except audit: route through `debug.log`, narrow specifically (NOT blanket — some are
  deliberate GUI-degrade guards).
- **agent_controller (~1975) further split** — opportunistic only. `_finish_tail`
  orchestrator DEFERRED (31-site callback surface = motion, not decoupling). Extract a
  concern the next time a panel touches the refresh path, not in a dedicated shrink session.
- **Skills ↔ Token-Inspector unification (the discrepancy cluster).** ONE span model, two
  lenses (the Skill-log panel + the Inspector's skill grouping) that disagree — the visible
  symptom is "N skills used vs 14 turns" not reconciling, and the inspector not itemizing
  per-span tokens. Owed: (a) group the Skill-log per NAME (collapsible containers, ACTIVE
  spans pinned above, past skills collapsed); (b) make the Inspector skill group expandable
  into spans sharing the Skill-log span model; (c) cross-panel click-to-highlight. Root: one
  model, two lenses — unify the model, keep the lenses. Framing also covers "Workshop = a
  persistent project-wide compaction browser." (USER_TODO #39/#43/#44.)
- **GPU-render toggle (diagnostic).** A Settings switch to force/disable GPU UI rendering, to
  test whether the bleeding/repaint artifact reappears under each path. A diagnostic feature,
  not a fix. (Distinct from the GPU-read-watchdog startup-block item above. USER_TODO #25.)
- **Restart double-open + lifecycle (own session).** ELEVATED: in-app Restart does NOT re-exec —
  it resets Qt state but `sys.modules` stays cached, so edited code never reloads (cost a round). Fix = `os.execv` re-exec + single-instance guard (the double-open). One focused session; touches main_window/lifecycle, NOT the store.
- **Help-system expansion.** Learn-more links wired only on the snapshot-restore dialog; extend confirm() to the other sites (context delete 154/197, explorer 159) + add help topics as features land. docs/help/ is the product corpus; concepts stay dev-process until Dev-Center is complete. Restart clicked twice spawns two
  instances (no single-instance guard); 3-4s startup dead span. Cluster: single-instance
  guard + shutdown/startup progress UI. Touches main_window/lifecycle, NOT the store — do
  NOT interleave with context work.
- **Naming debt** `hidden`→`dropped` (Phase-B; context-mgmt §7.4).
- **Test cruft** (`test2.txt`/`text2.txt`/`tmp_test.txt`) committed — gitignore + `git rm`.
- **`comment-diet` skill (B5-era).** Rubric skill: KEEP anchors/`# ---`/WHY/lesson-refs/public
  docstrings; SHRINK narration; REMOVE comments restating the next line, dead code, stale
  TODOs. TRAP: never touch patch-anchor lines.
- **Eviction-model refinements (decide in A5-successor / B5; do NOT hot-fix).** Staleness
  doesn't weight `in_context==2` (context-mgmt §7.1); eviction provenance finding-pointer
  link (§7.2); two-eviction-kinds optimization is record-don't-build (§7.3). Full discussion:
  `context-management.md §5, §7`.
- **Minor/cosmetic:** `_drive` glyph repaint (above); inactive-turn section routing (263
  routes all folded/evicted to Chat — acceptable); compaction-row jump-to-seq (needs a
  scroll-to-seq bridge); terminal multi-line paste mangling (widget `insertFromMimeData`,
  workaround: one cmd per line); stuck `read_file` spinner on the reread path (`instrStop`
  fix); `web channel attached` fires 4-5×/load (idempotent, collapse eventually).

---

## 10. USER INBOX (pointer)

The human's todos/ideas live in `docs/USER_TODO.md` — read every session, **agent-append-only**
(the agent acts and reports in the baton, never edits or deletes; the human removes items).
Contract: `READ_FIRST_CLAUDE §9`.

---

## 11. RECONCILE-FIRST GREP BLOCK (run before trusting any line)

`session_start.sh` runs this; it asserts the claims above against disk. A roadmap is a CLAIM
until verified.

- schema `user_version` **expect 31** (patch282; `store_db.py` `_set_user_version(...,31)`).
- **Phase-A on disk:** `context_manifest` (+ `full_tokens`, `is_duplicate_of`,
  `staleness_score`) in store_cleanup; `drop_turns`/`collect_dropped`/`delete_turns`/
  `_delete_eligible`; `ContextManifestTool`/`DropTurnsTool`/`CollectDroppedTool`/
  `DeleteTurnsTool` in tool_registry (delete IS an agent tool now, gated by
  `allow_agent_delete` 332/333 — NOT a WRITE_TOOL). Token Inspector: NO Qt sort engine
  (`grep -nE "setSortingEnabled|setSortRole" token_inspector.py` → NONE); Python-side sort.
- **INVOKE-assert (337 — import-resolves ≠ call-resolves):** `context_manifest('qt_session')`
  returns in_assembler turns with tokens>0; `loaded_files_in_context` not None. (The 335/336
  class: a shim re-exports the public fn but an internal helper call is unbound, a bare except
  eats the NameError.)
- **store_db base:** `connect`/`append_event`/`next_seq`/`_migrate` in `core/store_db.py`;
  ImportFrom-walk asserts NO `session_store` import inside store_db (the cycle stays dead).
- **Phase-D on disk (308-321):** `git_tools.py` (308) + shims; `shared/threads.py`
  `_StoreScanThread`/`_IdleCompactionThread`/`_L2RollupThread`/`_TokenCountThread`;
  `chat_replay_manager.py`; `bridge.py`; `file_tree_state.py`. FileTreeModel `self.checked`
  set + `modelLoaded.connect` restore; NO `singleShot(0/10)` settle in the rename/refresh
  paths; `_reapply_checks` REMOVED.
- **338:** `shared/context.py _apply_selection` rebuilds `model.checked` before the emit (3rd
  D1b writer); preset deselect → `get_selected_files()==[]`.
- skill folder homes (`*/SKILL.md`, no flat); `use_skill`/`end_skill` + the one gate;
  `skill_spans` LIFO; `## ACTIVE SKILL` injection (two hits in ai_client: active + NONE);
  **NO literal `WRITE_TOOLS` constant** (`grep -rn WRITE_TOOLS src/dev_center` → NONE).
- **bounded-DOM pair BOTH present:** `folded_turn_dom_ids` (session_store) AND
  `window.pruneFoldedTurns` (chat_render.js) — the 235 lesson: the store half can exist while
  the JS half is missing and the guarded call silently no-ops.
- `load_active_context` skips `in_context=0` (counter correct, don't "fix"); `include_hidden`
  is render-path-only.
- **NEGATIVE:** `tokens_folded` STILL absent (only `summary_tokens`) — §8-C is a real build.
- **B1 frontier:** `snapshots` table exists (§5); NO snapshot create/restore CODE yet (clean
  build). `_delete_eligible` already guards `chat_until_seq` (322) — snapshots constrain L3
  delete eligibility, confirm before building delete tests.
- kept probe: 236 leak-probe (`[leak-probe]` chat_render.js ~409 — decide keep/revert).
- HEAD branch durable (no orphaned shadow-only commits).
