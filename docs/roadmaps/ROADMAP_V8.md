# Dev-Center — Roadmap V8 (Consolidated Source of Truth)

> **This is the single authoritative document.** It supersedes ROADMAP_V7 and all
> V7 handoffs (2026-06-04 … 04e, the COPY APPENDUM) and every prior roadmap/handoff.
> Those are retained as HISTORY only — if they disagree with V8, V8 wins.
> Companion living files (NOT superseded):
> `read_first_dev.md` — the working agreement (HARD RULES; pasted after this doc to
> reinforce these principles) and `patches/README_patches.md` — the per-patch deep
> archive (mechanics, anchors, gotchas; reference only).
>
> **A roadmap is a CLAIM until verified on disk.** Every session opens by running
> the §11 reconcile grep block before trusting any line here. The whole project
> history is handoffs asserting work that wasn't on disk; this document is no
> exception — check, don't trust. (V8's own motivating example: patch 234 claimed
> "OOM fixed, VERIFIED" but the JS half was never on disk; patch 235 found and
> completed it a session later.)
>
> **PATCH-LOG LINKING CONVENTION.** Built work is described here at HIGH LEVEL and
> tagged `patchNN`. For mechanics — anchors, exact functions, gotchas — `grep` that
> number in `README_patches.md` (e.g. `grep -n "234" patches/README_patches.md`).
> The roadmap holds the picture; the patch log holds the wiring. Detail is a
> GRADIENT: built systems compress to "what it is + key invariant + patch ref";
> unbuilt work expands to "enough to build it." Nothing is lost; built history just
> stops eating the space the frontier needs.
>
> **Last consolidated:** 2026-06-05, after the OOM-fix completion (235), branch
> hygiene + `.bak` sweep, and the context-as-curated-memory design. Schema
> `user_version` 30. HEAD on `main` at the 235/236 commit (durable).

---

## 0. THE ONE PRINCIPLE (constitution — never superseded)

**Append-only event log + overlays that change what is currently active + assembly
rules that respect active state. System-initiated reduction never mutates or
destroys.**

Every reduction the SYSTEM performs is an appended flag the assembler honors:
hide/drop a message → `status='dropped'`; compact → a summary over a seq range, raw
turns `in_context=0`; evict bytes → `in_context=2` + stub; roll up → a level-2
supersedes level-1s; fix a KB note → a new note supersedes; restore a snapshot →
re-point to an earlier seq. Over-fold, the coverage-map bug, eviction, and L2
roll-up all lost ZERO data — every one recovers by flipping a flag. A skill is a
bracketed span of spine events, never a mutated row. The active-skill prompt line
is recomputed from the spine, never stored. **If a SYSTEM feature seems to need
mutation or deletion, it is designed wrong.**

### 0.1 The deletion carve-out (V8 — the one sanctioned exception)
Append-only governs CONTEXT, where reversibility is the entire value. It does NOT
forbid a USER from deliberately destroying their own data. Two cleanly separated
operation classes:

- **System-initiated reduction** (fold, evict, dedup, compact, roll-up) → ALWAYS
  the append-only overlay way. Never destroys. §0 protects this absolutely.
- **User-initiated deletion** → MAY genuinely remove rows. Explicit, intentional,
  the user owns the consequence. A sanctioned exception, not a violation — because
  the failure mode §0 guards against is the *system* losing data behind the user's
  back, not a human choosing to erase.

**The eligibility rule (the spine's one hard constraint).** A hard-delete removes a
WHOLE turn as a unit (the user→assistant→tool_results group hide/restore already
resolves) and ONLY a turn whose `seq` is not referenced by a surviving pointer
(a standing summary's `supersedes_json`, an `fs_commit.chat_seq`, a snapshot). In
practice: a turn is hard-delete-eligible once it is out of every live compaction
range. Delete the raw turns a summary covers — the summary keeps the text, no
dangling reference. Never delete half a turn; never delete a referenced seq.

**SSD honesty.** Row `DELETE` + `VACUUM` shrinks the DB and clears bloat — that is
its real job and it works. It does NOT guarantee physical erasure on SSDs
(wear-levelling remaps blocks). True secret-scrubbing is encrypt-at-rest, a separate
future feature; do not market delete as secure-erase.

---

## 0.5 THE MEMORY MODEL (constitution — the product's spine)

**Knowledge is linked long-term memory. Context is curated short-term memory. Both
are shaped, over sessions, by the user AND the agent.**

This is the lens the whole product hangs off, and the root of the differentiator:

- **Long-term (knowledge):** `kb_notes` / `documents` — findings about file content,
  the L3 project digest, supersession. Durable, linked, survives every session.
- **Short-term (context):** the assembled `[system][KB index][summaries][raw recent]`
  prompt — bounded, reconstructed each turn, every reduction a reversible overlay.
- **Both are curatable by both parties.** The agent already shapes knowledge
  (`save_finding`, supersede a note). The Phase-A cleanup work gives it — and the
  user — the same deliberate curation power over short-term context: see what costs
  tokens, why, and reclaim it losslessly (or, with §0.1, permanently).

**Why this is plausibly a USP.** Other agent tools treat context as ephemeral:
truncate, silently summarize, or force a restart — lossy and opaque. Dev-Center's
context is an append-only event log where every reduction is a reversible,
inspectable overlay. Nothing is lost; cleanup is auditable and undoable; the agent
can be sent back into the dropped pile to re-evaluate WITHOUT restoring it all (the
deep-evaluate mode, §8 Phase A). The Token Inspector is the visible PROOF of this —
a competitor whose context isn't structured this way cannot show "here is every
token, and you can reclaim any of it losslessly." The architecture earns the claim;
the inspector makes it felt.

> **Deep reference:** the full context-management model (eviction semantics,
> the three removal levels, dedup-vs-staleness, deletion ethics, the two
> eviction kinds, the manifest→digest/metrics path) lives in
> `CONTEXT_MANAGEMENT.md`. The roadmap keeps what's needed to BUILD; pull that
> file for the full conceptual picture.

---

## 1. THE THREE STREAMS (constitution)

Three independent streams share one `seq` clock; `events.stream` distinguishes them.

| Stream | Records | Source of truth | Undo |
|---|---|---|---|
| `fs` | file changes | git (shadow branch `dev-center/session-<id>`); `fs_commits` = SHA↔spine index | git checkout/revert |
| `chat` | turns | `chat_turns` (SQLite), append-only, linear | drop / fold / evict / (L3) delete |
| `session` | snapshots, pending diffs/tasks, presets, KB notes, skill spans | SQLite side tables + spine event types | restore a labeled instant |

Unified timeline = `SELECT … FROM events ORDER BY seq`. "Revert code only" vs
"restore everything" is always an explicit UI choice, never one button. Skill spans
ride the events log as `skill_start`/`skill_end` TYPES on the session stream (no new
spine table; a `skill_spans` detail table holds file/tool attribution).

---

## 2. SETTLED DECISIONS (do not revisit)

### 2.1 Persistence & history
- Code branching = git, unlimited. Chat branching = NONE; linear-with-checkpoints.
- Snapshots = pointers, not copies (append-only makes `seq=N` stable forever).
- Single `session_id="qt_session"`. Before B1, decide reuse+truncate vs new id
  (recommend keep single-stream linear).
- The STORE is the source of truth for the token counter, the context-files table,
  and the chat render — NOT the in-memory message list.

### 2.2 Context & compaction
- **Token counter = ONE function** (`compute_context_tokens`): server-exact when
  available, else `estimate_tokens(messages) + system_skills_tokens()`. Trigger AND
  UI label both call it — no second algorithm. (patch 81/97) The system/skills
  baseline (~6k) is real prompt cost and correctly counts toward the limit.
- **Compaction = SEGMENTED append-only** (patch 99): each fold summarizes ONLY its
  new raw turns → one level-1 over that range; summaries never re-summarized;
  non-overlapping, contiguous. `coverage_diagnostics()` logs OVERLAP/GAP/ACCRETION.
  KNOWN-BENIGN (do NOT "fix" by re-summarizing): a GAP after a manual keep-tail fold;
  ACCRETION until L2 roll-up runs; an OVERLAP from a non-contiguous L2's unioned range.
- **Eviction = OVERLAY** (`in_context=2` + stub), not delete (patch 100). Third axis.
- **KB stores FINDINGS (facts about file CONTENT), never VERDICTS (task-fitness).**
  The CAR rating is transient session state, never persisted.
- **Level-2 roll-up = SELECTIVE** (patch 145/146): user checkbox OR agent tool, same
  core. Non-contiguous selection allowed (benign overlap). L2 bars are NOT rollable
  (rolling L2→L3 is the §3 KB-homed meta-summary).
- **Auto-evict policy DEFERRED** — agent-driven + deliberate only, until the manifest
  + a gate exist (Phase A delivers the manifest).

### 2.3 Render & UI
- **Render layer = thin JS projection behind a stable `window.*` contract**
  (patch 116–118). PySide is correct; do NOT port to TS. Web view is a dumb
  projection; all real logic stays Python-side. This seam is SACRED — it must
  survive the §6 controller decomposition intact.
- DOM container id == `tool_call_id`, NOT the store `event_id`. Grey/repaint by tcid.
- **Live DOM must stay bounded.** Compaction is a context op, not a DOM op — but
  folded nodes left in `#chat` forever caused a renderer OOM. After a fold the DOM
  holds NO `in_context=0` turn, enforced from the store via a BLACKLIST remover
  (`folded_turn_dom_ids` → `pruneFoldedTurns`, patch 234/235). Resolve removals from
  the store, never infer "survivors" from flat DOM structure (the 233 whitelist
  nuked the panel).

### 2.4 Skill system (a main pillar)
- A skill is a **governed, bracketed span**, not a tool call. EXPLICIT invocation:
  `use_skill(name)` opens, `end_skill` closes. A skill defines its OWN stop-condition
  in its body; the Workshop panel can force-fold; NO auto-close heuristics.
- **`write_authority` is a HARD guarantee**, not a prompt-promise: a `read` skill
  blocks all write/shell tools while active, via the SAME `WRITE_TOOLS` gate that
  enforces agent-mode (one gate, two callers). More than Cursor offers.
- **Folder homes only:** `<name>/SKILL.md` (no flat fallback). Name from the folder.
  `references/` is a read-only sibling, loaded on demand. `scripts/` is
  project-local-only (built-ins live outside the `/workspace` mount → get references
  but not runnable scripts; a built-in needing a script is copied into the project).
- **Active-skill state is authoritative from the spine, injected each turn** as a
  `## ACTIVE SKILL` line (patch 213). The model trusts the injected line, never its
  own prior narration (which can survive a fold). Recomputed per turn, never stored.
- REJECTED from Cursor: bundled runnable scripts as default, path globbing, GitHub
  install. The 338-skill alirezarezvani repo is a SUPPLEMENT; steal
  `skill-security-auditor` only if third-party skills are ever installed.

### 2.5 Debug instrumentation
- **A permanent, toggleable CHANNEL system**, not one-shot probes. One
  `core/debug.py`; named channels independently on/off from Settings → "Debug
  channels"; `debug.log(channel, msg)` at call sites. Channels registered at module
  load: `skill compaction render fs_commit bridge monaco selection`. Two crash-safe
  sinks (System Log + per-session file). Core stays headless-safe (lazy `global_logs`);
  on/off lives in `debug.py`'s own `_ENABLED` set, seeded by the UI.
- Probes (read_first §4a) remain the right tool for an ACUTE single-bug hunt;
  channels are for a subsystem debugged over weeks. The two coexist. Promote a probe
  to a channel when the seam needs watching repeatedly.

### 2.6 Context curation & deletion (NEW — the Phase-A constitution)
- **One manifest keystone.** `context_manifest()` is the single cheap, token-light
  listing of every context item with metadata (tokens, status, in_context, role,
  agent_mode, skill_span, seq, dup hash, staleness). BOTH the Token Inspector (UI)
  and the agent cleanup skill consume it — one algorithm, two faces (§6 rule;
  precedent: the `list_summaries` manifest). Build it ONCE before the second consumer.
- **Three removal levels, ascending intent:** L1 **drop** (`status='dropped'`,
  greyed in-place, one-click recoverable) · L2 **collect** (gather scattered dropped
  stubs into one collapsed container, recoverable; the mirror of L2 summary roll-up)
  · L3 **delete** (hard `DELETE` + `VACUUM`, unrecoverable, §0.1 eligibility-gated).
  "Drop" is the word — NOT "hide" (the B1 work drifted to "hidden"; that is naming
  debt to clean, §8 Phase B). No time-based trash bin — L1/L2 ARE the recoverable
  buffers; L3 is immediate-and-permanent by design.
- **Dedup = ALGORITHM (exact); staleness = HEURISTIC (approximate).** Identical
  content (length+hash) is a deterministic duplicate the manifest pre-flags
  (`is_duplicate_of`) and the agent can act on directly. "Probably stale/low-value"
  is a soft score that RANKS candidates for user/agent confirmation. The manifest
  carries both; never make the LLM eyeball what a hash decides exactly.
- **Two cleanup modes.** *Cheap:* agent reasons over the manifest (metadata only),
  drops obvious duplicates by seq, never loads bodies — routine. *Deep / evaluate:*
  agent deliberately loads dropped content into a scratch evaluation, judges, then
  drops/keeps — opt-in, for delicate/valuable context (e.g. reviewing a colleague's
  session without restoring it all). The differentiator mode.
- **Three cleanup TARGETS, one manifest.** Context flags (tokens) · DB delete+VACUUM
  (disk) · KB supersession (knowledge noise). They are distinct operations on shared
  candidates. Today, flag-flips do NOT shrink the DB — disk cleanup is its own L3 op.

---

## 3. ARCHITECTURE (built systems — high-level; grep the patch log for mechanics)

The store holds everything (append-only). Context is a bounded reconstruction:
`[system][KB index][summaries of old][raw recent]` — never summaries-only
(`_kept_raw` guard).

**Spine & streams (patch 27–29b, 134/134b).** One SQLite DB, `events` spine,
monotonic in-txn `seq`. fs→git commit-on-edit was silently dead (empty `fs_commits`,
no shadow branch); repaired in three layers — session bootstrap, `_store` scope, git
identity set unconditionally. Edits now land SHAs. Chat persists append-only by uuid,
round-trips dataclasses, replays with full structured rendering.

**Compaction pyramid (patch 35–99, 145–148).** Levels: 0 raw · 1 segment (BUILT) ·
2 selective roll-up (BUILT, manual checkbox + agent `list_summaries`/`rollup_summaries`
over one shared core; violet bars) · 3 project digest (KB-homed, UNBUILT — §8). One
assembler `load_active_context` honors both axes (skip `status≠active`, skip
`in_context=0` unless pinned) and emits summaries at their covered position. Visual
expand reads folded turns from SQLite at zero tokens; expand-during-stream works
(header-toggle live, fold-expand button waits for `endCompaction`). Context restore
(put raw turns back in-prompt, costs tokens) is the unbuilt A3 (`pinned` column +
disabled stub exist).

**Eviction + knowledge loop (patch 100–108).** `in_context=2` + stub reclaims bytes;
`save_finding`/`active_finding_for_path` with an fs-SHA staleness gate; `evict_context`
tool; inject-on-read; Workshop tab; Context-files panel (active/folded/evicted
classed, active-only token sum).

**Token counter unified (patch 81/97).** One function, server-exact wins, ~6k
system/skills baseline measured + cached, snaps at turn end. Explorer routes through
it too. (The recurring saga's ender: two independent algorithms for one quantity
always drift — cure is one function called from both decision and display sites.)

**Render layer extraction + bounded DOM (patch 116–119, 234/235).** ~1030 lines of
inline JS extracted to `chat_render.js` behind the `window.*` contract; fold/render
state is module-closure-local in one `S` object; one `_foldHost()` rule for every
append path; a `renderEvent()` dispatch seam with `_renderSelfCheck`/`_renderTrace`
diagnostics. Live DOM kept bounded by the store-driven blacklist prune (§2.3).

**Hide/restore — whole-turn drop (patch 218–224).** `set_turn_status_range` drops a
whole turn as a unit (clicked row → owning user prompt → `[user .. next-user)`,
strict bound; snaps OUTWARD around skill spans so a drop can't orphan an `end_skill`
result). `load_active_context(include_hidden=)` flips ONLY the status filter for the
render path and returns `(msgs, hidden_ids)`; every other caller gets the
byte-identical active-only list, so context/tokens/LLM never see dropped turns
(orthogonal axes). Live grey/restore iterates the affected-id list from the store
(a turn is multiple bubbles with different ids). Counter re-sums on drop/restore.
(Cost ~12 rounds of fix-on-theory once; the lesson is §6 / read_first §4a.)

**Skill pillar (patch 189–203, 213).** Discovery walks folder homes; `Skill` carries
`name description write_authority requires_confirmation has_references has_scripts
script_paths warnings`. Governance: `use_skill`/`end_skill` set/clear
`context['active_skill']` + append spine events; `write_authority` enforced in the
shared `WRITE_TOOLS` gate. Spans: `skill_start`/`skill_end` events paired LIFO
(`skill_spans()`), attribution free from `fs_commits`/`tool_calls` in range. Render:
governance-envelope container (read=slate, write=amber; 🧩 envelope, ⚙️ nested tools).
Workshop "Skill log" panel: per-span name/authority/files/tools, live active span,
force-fold, per-span inspect/open/end, soft validation, newest-first + persisted
column widths (patch 217). Active-state authority injected per turn (§2.4).

**Debug channel system (patch 204–214).** Per §2.5. First consumer was the
active-skill gamebreaker fix: the model trusted stale "already active" narration over
reality; root cause a compaction folding `skill_start` away mid-span; fixed by the
per-turn spine-sourced `## ACTIVE SKILL` injection.

**Legacy sweep / rename / identity (patch 132–157).** `RLDECK_*`→`DEV_CENTER_*`;
global config → `~/.config/dev_center/`; read-cap unified (`max_read_chars`);
codename rename `Autopilot/Architect`→`Tool/Agent` (one resolver + fallback);
per-project `.dev_center/agent.json` + `resolve_agent_name`, injected each turn;
mid-session rename notice (live-render only, by design).

**Explorer / presets / UX (patch 158–168, 109–131).** Delete + duplicate (pointer
scope vs bulk-toolbar scope, intentional); terminal write-race guard; preset
file-count badge; search/select-visible; explorer↔context-files staging; the
selection-paint fix (proxy `setData(CheckStateRole)` with the change handler LIVE,
not under `_is_updating` suppression).

---

## 4. DONE LEDGER (built & verified — do NOT rebuild; grep patchNN for mechanics)


- **PHASE D — D1b COMPLETE (313-319, patch313-319/D1b):** FileTreeModel holds a
  checked-PATH SET as source of truth; get_selected_files returns sorted(checked).
  fs-refresh selection restore moved off the singleShot(0) settle (the 109-115
  async-build race) onto a one-shot modelLoaded.connect → set_selected_by_paths.
  Glyph paint cost 5 patches: set_selected_by_paths writes the SOURCE under
  _is_updating (no paint) → the proxy must be re-driven UNGUARDED (315 guarded =
  blank; 317 blockSignals = blank — both block on_item_changed). 319 keeps model
  signals LIVE (paint) but disconnects ONLY the export consumer for the drive
  (kills the per-node export.update_token_count storm), reconnect+fire once.
  RESIDUAL: ~208ms _drive paint on fs-refresh (N glyph repaints) — needs the deep
  data/view split to batch. test_agent_review green throughout.
- **PHASE D — God-Class decomposition (308-312, COMPLETE except D1b/D4):** patch308-312/Phase-D.
  Off the stable post-freeze pillar. **D3** git layer -> `core/git_tools.py`
  (re-export shims in session_store; git failure now isolable from DB-txn).
  **D2a** `_StoreScanThread` -> `ui_qt/shared/threads.py` (killed the latent
  components->controller circular import). **D2b** `chat_history_to_js` ->
  `ui_qt/chat_replay_manager.py` as a PURE fn (replay now unit-testable without
  Qt; controller method = thin wrapper). **D2c** `_CompactionBridge` ->
  `ui_qt/bridge.py` (6 @Slots, pure delegation; test_agent_review green
  before+after). **D1a** pure tri-state/count math -> `core/file_tree_state.py`
  (additive, unit-tested; model rewire is D1b). DELTAS: agent_controller
  2407->2179, session_store 2483->2345 (366 lines into 5 focused modules).
  test_agent_review.py is the §7 guard — was INERT (pytest-qt missing) until this
  session; now installed + green.
- **Token Inspector (A2, COMPLETE):** Workshop panel, read-only `context_manifest`
  projection, reconciles to the chat counter at delta 0 (238/238e2/238f). Sections
  Instructions/Files/Skills/Chat/Compactions; tokens single-sourced from the manifest
  (loaded_files_in_context = file STATE only, never token math); openable file rows;
  expand-state preserved across refresh; live refresh on the token-counter event +
  tool_execution_end (main-thread, queued). New `session_store.tool_result_ids_in_span`.
  Skill-body eviction (239/241) was REVERTED (248, see §8-A4) — bloat still present.

- **Token Inspector polish (250–263, COMPLETE):** skill-span identity
  (`skill_span_id` = skill_start seq, `skill_span_active` from the LIFO open-stack)
  on manifest turns → Skills section regroups PER-SPAN (seq lo→hi + ACTIVE marker),
  killing the false aggregate-"active" label (§9 Skills↔Skill-log discrepancy:
  minimum-viable (a) DONE). Instructions itemized into 6 `_build_system` segments
  (`itemize=True` → `[(label,text,path)]`, BYTE-IDENTICAL join verified; file-backed
  rows double-clickable; parent = baseline authoritative, children informational).
  Maintenance-free Python-side column sorting — header click sorts cached data LISTS,
  NOT Qt's sort engine (three Qt-sort attempts segfaulted/errored; keeper abandons
  widget sort entirely; "view = dumb projection of sorted data"). 1.2s sort-freeze
  fixed by caching `context_inspector_data()` (`_resort_only` reuses `self._data`;
  the fetch rebuilt the manifest + re-tokenized the system prompt every click). Sort
  arrows + sort/expand/column-width state persisted across restart. 4th "restore"
  column + header full-restore total (B: baseline + Σ`full_tokens` over ALL manifest
  items; observed 662.7k full vs ~31.8k in-context). Reconcile invariant intact
  throughout — all display-layer, manifest token math untouched.

- **A.5 RESIDUAL FREEZES — FIXED (299-307, this session):** the 290-298 residual
  (`_on_finish` tail + estimate_tokens on the GUI counter) plus every other named
  GUI-thread block, moved off-thread via ONE reusable primitive `_StoreScanThread`
  (scan_fn[worker] -> .scanned -> apply_fn[main]; §6 one-algorithm; Phase-D2 reuses
  it). 299 token counter off-thread (_TokenCountThread, latest-wins _tok_seq). 300
  the primitive + the ordered _on_finish tail chain (reread-scan/apply ->
  skill-scan/apply -> refreshes). 301 Token Inspector off-thread (render_data/
  _prefetched) + warm tokenizer at init (the 263ms _ensure_resolved). 302 scan_files
  off-thread (scan_files(root=); load() splits to load+_build_tree; no os.chdir).
  303 watcher-path rglob off-thread. 305 narrow session_store.db* watcher skip (304
  blanket .dev_center skip REVERTED — wrong). 306 explorer flicker fixed (wipe moved
  load()->_build_tree, one turn). 307 Inspector row-fill batched into one
  repaint (setUpdatesEnabled) — the last residual after 301 threaded the compute. FREEZES GONE — only bare main.py:289 (Qt event-loop
  churn) remains. test_agent_review.py PASSED before+after.
- **TOOL-BURST FREEZE — ROOT-CAUSED + fixed (290-298):** the §9 freeze (chased
  wrong across 280-285) was named by a GUI-thread STALL WATCHDOG (bg sampler,
  live main-thread stack). Causes: (1) `_reapply_checks` -> per-node
  `selectionChanged` -> `export.update_token_count` disk-read storm; (2)
  `token_inspector` ~700ms (manifest+system re-tokenize) on `tool_execution_end`
  AND inside `_refresh_token_counter`; (3) `skill_panel` ~130ms (`skill_spans`
  2-SQL/span) per tool; (4) `_has_fts5` CREATE+DROP per connect(); (5) `_on_finish`
  synchronous ~900ms tail. FIXES: 290 (inspector off tool_end), 291 (off counter),
  292/293 (skill_panel/skill-events deferred to _on_finish), 294 (reapply guard),
  295 (fts5 cache), 296 (export mtime-cache), 297 (WATCHDOG as a kept debug
  channel), 298 (stderr mirror). Burst now clean. RESIDUAL (next session): the
  `_on_finish` tail + `estimate_tokens` on the GUI-thread counter path (163ms,
  watchdog-caught). KEY: the freeze reproduces with Workshop OPEN -> visibility
  gates necessary, NOT sufficient; work must move OFF the GUI thread.
- **282/283/285 (COMPLETE — store + replay perf; NOT the freeze):** loaded_files_in_context O(history)->indexed (new chat_turns.path column, schema 30->31, filled at write + backfilled, both via one _derive_path_for_result) 646ms->3ms; active_finding_for_path fan-out batched (_active_findings_for_paths, one kb_notes read on the open conn) 618ms->41ms; bounded chat replay (_N285=25 raw turns, keep all compaction entries, JS router unchanged) 21k->2.2k DOM nodes. 284 (logbuffer list) REVERTED (broke a buffer reader; not the freeze). Freeze REMAINS open — see §9.
- **A4 skill-body dedup (270/271/270b, COMPLETE):** `use_skill` re-injected the
  full SKILL.md body every call with NO supersession (unlike file reads) — identical
  bodies stacked (the confirmed ~98k bloat). FIX mirrors patch173 read-dedup at the
  SAME post-persist seam (agent_controller line 243): `stale_skill_body_spans()`
  (store, pure read) groups spans by name+body-hash, returns all-but-newest identical
  spans; `_dedup_skill_bodies_in_store()` (controller) whole-turn-drops each via
  `set_turn_status_range(status='dropped')` so the skill_start..skill_end span snaps
  out as a UNIT (218b outward-snap) — NEVER a bare result (the 239 orphan that froze
  the Workshop). Lossless (identical text), recoverable, §0. Active (unclosed) span is
  always the newest -> never dropped. 270b fixed the role filter ('tool'->'tool_result',
  the body query was inert); 270c imported hashlib (a NameError hit the bare
  except -> returned [] -> dedup STILL inert until 270c). PROBE-VERIFIED on
  qt_session: 12 body-bearing spans, 2 distinct hashes, 10 dropped, keepers are
  the newest of each hash; re-run returns [] (durable + idempotent). 272 batches
  the drops into one connection + one grey JS call (large-N polish). Old dropped
  spans are folded out of the live DOM so nothing greys in the chat scroll — the
  shrink shows in the Token Inspector Skills section, by design. NOTE the role filter ('tool'->'tool_result',
  the body query was inert). Grey-in-view reuses `_greyTurn` by event_id.
- **A3 cleanup primitives (264/268, COMPLETE + disk-verified):**
  `drop_turns`(L1 `status='dropped'`, wraps `set_turn_status_range` —
  whole-turn + skill-outward-snap, recoverable) · `collect_dropped`(L2
  enumeration; the collapsed-container UI is blocked on per-container IDs §8-B2)
  · `delete_turns`(L3, §0.1 carve-out: hard `DELETE`+`VACUUM`, eligibility-gated,
  aborts atomically if any group member is referenced — never half a turn;
  DELETEs `chat_turns` rows, KEEPS `events` spine rows so `seq` stays monotonic;
  VACUUM on a FRESH handle post-commit, the default-isolation_level can't VACUUM
  mid-txn). `_delete_eligible` checks 3 surviving-pointer classes
  (summaries.supersedes_json / fs_commits.chat_seq / snapshots.chat_until_seq).
  KEY (do NOT "fix"): supersedes_json lists SUMMARY event_ids, never chat_turn
  ids — that branch is intentional dead-code for `delete_turns` (guards summaries,
  unreachable); the real turn-guards are fs_commits + snapshots, both empty on
  qt_session → every turn genuinely eligible (real state, not a gate bug). Agent
  tools `drop_turns`/`collect_dropped` registered (NOT WRITE_TOOLS — context
  curation; `drop_turns` requires_confirmation); L3 has NO agent tool (UI-only,
  §2.6). VERIFIED: destructive round-trip on a /tmp copy — group deleted, spine
  intact, VACUUM shrank the file, reconcile delta 0; both tools resolve live.

- **Spine & git:** schema + spine + FTS5-created-unwired (27–29b); commit-on-edit
  repair (134/134b); chat persistence + replay (29–36a, 46).
- **Counter & compaction:** token counter unified (81/97); segmented non-destructive
  compaction (35–99); eviction + knowledge loop (100–108); compaction controls
  (75–81); bar UX + render extraction (41–98, 116–119); read-stacking dedup + evict
  render (167–188); L2 roll-up manual+agent (145–148).
- **Skill pillar (COMPLETE):** governance + enforcement (189–191); folder homes +
  migration (192); spans + container + CSS (193/195); housekeeping + git-add (196);
  Skill-log panel + validation + LIFO pairing (194a–203); scripts/ + name hard-fail
  (215/216); skill rewrites + debug-instrumentation skill authored (A2/A3);
  panel column persist (217).
- **Debug channels (205–211) + active-skill fix (212/213) + force_fold guard (204)
  + dots visibility (214).**
- **Hide/restore (B1 steps 1+2):** whole-turn drop + grey-in-place + live restore
  (218–224); chat-menu UX — fold-guard, flip-up, sticky dots (225–230).
- **OOM fix:** store-driven bounded-DOM blacklist prune (234 store/controller; 235
  JS half — the actual fix; VERIFIED live, fold drops nodes, stays bounded).
- **Infra (V8 session):** branch hygiene resolved (main fast-forwarded to durable
  HEAD); `.bak` sweep; token-counter "19k" phantom investigated and cleared.
- **Context manifest (A1 keystone, COMPLETE):** `context_manifest()` built +
  reconciled to the assembler at delta 0 (237/237b). On disk: 368 exact-duplicate
  turns + 4 evicted flagged; `full_tokens` (restore-cost) added to turn items. THE
  shared source for Token Inspector + cleanup skill + (later) L3 digest/metrics.
- **Legacy/rename/identity (132–157); explorer/presets/UX (109–168); central-tab
  persist (131).**

---

## 5. SCHEMA REFERENCE (user_version 30)

```
events(id PK, ts, seq INTEGER UNIQUE, stream, type, session_id)
   -- type includes skill_start / skill_end on the SESSION stream (no new table)
seq_counter(id=0, value)
sessions(id, started_at, summary)
fs_commits(event_id, sha, branch, file_path, original, patch, tool, reverted, chat_seq)
chat_turns(event_id, role, content, thinking, tool_calls_json, details,
           status DEFAULT 'active',      -- active | dropped  (user axis)
           pinned INT DEFAULT 0, token_count INT,
           in_context INT DEFAULT 1,     -- 0=folded 2=evicted (compaction axis)
           evict_stub TEXT)
summaries(event_id, stream, level, covers_from_seq, covers_to_seq, body,
          supersedes_json, in_context INT DEFAULT 1)   -- L1 home; L2 supersession substrate
kb_notes(event_id, title, body, source_from_seq, source_to_seq,
         relates_to_paths, tags, status DEFAULT 'active', supersedes, skill TEXT)
skill_spans(...)   -- file/tool attribution per span (detail; spans ride the events
                   --   spine via skill_start/skill_end types; paired LIFO)
snapshots(event_id, name, created_by, chat_until_seq, fs_sha, manifest_json)   -- B1
pending_diffs(event_id, file_path, original, proposed, tool, status DEFAULT 'deferred') -- B2
pending_tasks(event_id, kind, payload_json, status DEFAULT 'pending')          -- continuations
documents(event_id, kind, path, body)                                          -- B7 + L3 digest
search_index USING fts5(event_id, kind, title, body)                           -- B3 (unwired)
-- tasks(...) : NEW, §8 Phase E (intent/goals; NOT pending_tasks). Fields:
--   event_id PK, title, body, kind(bug|feature|refactor|debt|chore),
--   milestone(str ~ roadmap heading, loose), preset_path, relates_to_paths,
--   kb_refs, status(open|active|blocked|done|dropped), source_from_seq, source_to_seq
```

Config notes: `app_config['debug_channels']` = `{channel: bool}`, global-scoped
(RoutedDict). `.dev_center/agent.json` = per-project agent name. Debug logs:
`.dev_center/logs/debug/session_<ts>.log`.

**Two-lifetime rule (do not overload):** `pending_tasks` = runtime CONTINUATIONS
(deferred diff, confirmation, workflow phase; ~one session). `tasks` = INTENT/goals
(user/agent plans, milestone-linked, carry a preset + KB links, span weeks). The
Workshop board is a VIEW over `tasks` (the auto-generated todo list, §8 Phase E).

---

## 6. ENGINEERING LESSONS (apply every patch — constitution)

- **One source of truth = one ALGORITHM, not one call site.** (token counter; L2
  roll-up core shared by UI thread + agent tool; the `WRITE_TOOLS` gate; the manifest.)
- **Confirm the mechanism before blame OR before accepting a plausible story.**
  Handoff claims are not disk truth — grep/probe. (The §6-guard "fixed in 120" that
  wasn't; the 234 "VERIFIED" JS that wasn't on disk.)
- **The assembled view can lie; descend to raw rows.** The supersede-stub "poisoning"
  claim agreed with the assembled context but the RAW rows refuted it (blank turns
  had thinking + tool_calls — a render bug). The forensic skill's core.
- **Probe after ONE failed fix (read_first §4a).** One failed attempt means the model
  is wrong; a probe corrects it cheaply. Probes stay applied until PROVEN. Promote a
  long-lived probe to a debug channel.
- **Operate on the ACTUAL artifact, not the assumed one.** Read the named file before
  acting; never reconstruct `old_text` from memory; resolve ambiguity by CONFIRMING.
- **ast.parse validates SYNTAX, not NAME RESOLUTION.** A new import or a method that
  must exist on all subclasses passes ast.parse but breaks at construction. Grep the
  import block + subclass tree as dry-run reasoning. (The `re` NameError on every
  skill load; `QGroupBox` 208; `_select_visible_results` 165.)
- **`node --check` is the only honest JS validator** (stage the temp as `*.js` — the
  ESM loader rejects unknown extensions). A Python brace-counter mis-tokenizes regex.
- **`cat -A` before anchoring when a match fails** — pasted output normalizes
  whitespace/escapes; a hidden blank line breaks a two-line anchor.
- **Extract by writing a NEW file, not splicing the minefield. "Delete the block"
  can delete more than its PURPOSE** (Slice-1 took bridge+libs+scroll with the render
  layer). When a block mixes concerns, enumerate what leaves before deleting.
- **The `window.*` contract is the seam that keeps the harness untouched** — render is
  a pure projection behind stable names; the boundary, not the language, is what makes
  it swappable.
- **A diagnostic must not perturb what it measures** (the 96 counter crash; debug.py's
  crash-safe sinks).
- **A bare `except: pass` that swallows the real error is itself a bug** (hid the
  `service.messages=` setter crash that wiped compactions). Log the traceback.
- **Two tables for two lifetimes** (continuations vs intent). **Two unload lifetimes**
  (user gentle fold vs agent evict+stub+CAR) — don't conflate.
- **Stacked `.bak`s corrupt on middle-revert → git-stash to clean HEAD, rebuild in
  small verified commits.** Prefer git-clean recovery over chained reverts.
- **Resolve removals from the STORE, not inferred from flat DOM structure** (the 233
  whitelist nuked the panel; the 234/235 blacklist is safe).
- **Skills: explicit invocation beats heuristics; `write_authority` proportionality** —
  pushy for read-only-and-cheap, conservative for write-locking/expensive skills.
- **Data-correct + paint-wrong points at the change handler, not the data path**
  (the explorer selection-paint arc).
- **Keep CPU/IO off the GUI thread; anti-silence everywhere.**
- **NO store/compute on the GUI thread — panels are PROJECTIONS fed by queued
  signals (the §2.3 render rule, extended to COMPUTE).** The 290-298 freeze hunt:
  6 sessions of theory chasing the wrong subsystem; the fix was an INSTRUMENT —
  a bg-sampler watchdog dumping the live main-thread stack named the frame in one
  run. Build the instrument that measures the symptom BEFORE theorizing (§4a).
  The watchdog is now a kept debug channel — enable it during any GUI-perf work.
- **Refresh by ONE chokepoint, gated + debounced — never scattered per-event
  panel.refresh() calls.** Every mutation -> `invalidate(views)`; one coalescer
  refreshes each VISIBLE panel once per tick. Scattered manual refreshes caused
  BOTH the freeze (ungated per-tool) AND the stale-panel bug (a mutation refreshed
  some panels, not all). One algorithm, not one call site — at the REFRESH layer.

---

## 7. INVARIANTS THE REFACTORS MUST NOT REGRESS (read before any Phase-D move)

- The **append-only event spine** (monotonic `seq`, overlays not mutation) — keep
  every system reduction a flag (§0). User deletion is the only carve-out (§0.1).
- The **strict JS/Python boundary** (`window.*` + `QWebChannel`, web view a dumb
  projection) — intact through the controller decomposition.
- **Thread-safety** (`QThread` + queued Signals: `_L2RollupThread`,
  `_IdleCompactionThread`, `ReviewBridge`) — preserve cross-thread marshalling;
  validate with `test_agent_review.py` before AND after any controller move.
- The **single token-counter source of truth**; the `ui_qt/components/` + `shared/`
  package decomposition.
- The **shared `WRITE_TOOLS` gate** (one enforcement point) — never a second gate.
- The **debug channel chokepoint** (`debug.log`) — no raw `global_logs.append("[TAG]")`
  debug lines creep back.
- The **bounded-DOM invariant** — after a fold, no `in_context=0` node in `#chat`;
  removals store-resolved (§2.3).

---

## 8. BUILD ORDER — NEXT ACTIONS (the forward roadmap — detail grows here)

*Rule: build everything whose foundations are present; defer only what depends on
absent systems. Each patch anchor-validated, dry-run (`ast.parse` .py / `node --check`
.js), ONE heredoc + Apply/Revert (read_first §0). Confirm the mechanism on disk
before trusting any claim.*

The codebase is clean: debug infra built, gamebreaker fixed, OOM fixed and VERIFIED,
branch hygiene resolved, `.bak`s swept — the deliberate pre-condition for both the
context-curation feature and the Phase-D God-Class refactors.

### Phase A — CONTEXT AS CURATED MEMORY (the headline; §0.5 + §2.6 made real)

> **A2 (Token Inspector) COMPLETE (238/238e2/238f).** A1+A2 done; A3 is next.
> Items 4–7 below revised post-session:
> 4. **Skill-body lifecycle — DONE (270/271/270b).** Whole-turn dedup at the p173
>    seam; span-aware drop, no bare-result orphan. Was: UNBUILT/REDO. Bloat confirmed + visible
>    (Inspector Skills = re-injected onboard-preflight bodies, ~2.5–3.3k tok).
>    patch239 evicted BARE tool_results → orphaned them → Workshop freeze + black
>    chat; reverted (248). REDO with WHOLE-TURN machinery (218–224
>    set_turn_status_range, outward-snap around skill spans) so no result is
>    orphaned — fold/whole-turn-evict the body, never a bare tool_result.
>    `tool_result_ids_in_span` exists.
> 5. **`context-cleanup` skill (agent, LAST)** — after A3 + the redone lifecycle.
> 6. **Instructions itemization — DONE (252–255).** `_build_system(itemize=True)`
>    returns 6 segments `[(label,text,path|None)]` (Core+project / preset list /
>    sandbox / thinking / mode / skills), join byte-identical to the string return.
>    Panel itemizes with per-segment tokens (parent = baseline authoritative, so
>    reconcile holds; children informational), file-backed rows double-clickable.
>    GOTCHA: `estimate_tokens` needs an AgentMessage (AssistantMessage(content=…)),
>    NOT a bare string (→ heuristic constant 50). No SystemMessage in ai_client.
> 7. **Active-count green — STILL deferred cosmetic.** (243–247 reverted.)
> NEW owed (Inspector): restore COLUMN renders blank though the header full-restore
>    total works — folded/evicted rows aren't threading `full_tokens` to `_row`, OR
>    inactive turns carry `skill_span` and route to Skills not Chat (§9 probe). The
>    C-metric "lifetime tokens processed this session" → project-stats (B5; needs a
>    session-wide cumulative counter, not a manifest snapshot).

**PHASE A.5 — STRUCTURAL (DO THIS BEFORE ANY MORE A-FEATURES OR PANELS).**
The 290-298 freeze proved the context/token pillar leaks GUI-thread blocking and
stale-view bugs from scattered synchronous refreshes. EVERY new panel/feature
inherits the disease + adds a call site to untangle later. STOP adding features;
fix the foundation while it is small. Two rules, made mechanical:
  1. **Thread the store/compute layer.** All `connect()`/`skill_spans()`/
     `context_inspector_data()`/dedup/`estimate_tokens`-over-history work runs on a
     worker thread (the `_IdleCompactionThread` pattern). Panels receive DATA via
     queued signal and only RENDER. Any panel awaiting data shows a pending/progress
     indicator — NEVER blocks. (2026 standard: never freeze; show pending.)
  2. **One refresh chokepoint** — `invalidate(views)` + a per-tick coalescer that
     refreshes each VISIBLE panel once. No site calls a panel `.refresh()` directly.
  **DONE (299-306):** `_on_finish` threaded (300 ordered chain split store-scan
  from GUI-repaint via `_StoreScanThread`), `estimate_tokens`/counter off the GUI
  thread (299), Token Inspector + tokenizer warm-up (301), file-tree scan + watcher
  walk off-thread (302/303), explorer flicker fixed (306). The 290-298 residual is
  closed. NEXT in A.5/D1: sweep the dead `_dedup_*_in_store` methods (300 left them),
  relocate `_StoreScanThread` to `ui_qt/shared/` (D2), and the proper FileTreeModel
  data/view extraction (D1) which removes the `singleShot(0)` settle + SEL-TRACE noise.
  FIRST CONCRETE STEP: thread `_on_finish` (split each dedup into store-scan[thread]
  + GUI-repaint[main-thread callback]; `context_inspector_data` is a pure read ->
  runs in-thread, result rendered on callback) + move the `estimate_tokens` counter
  recompute off the GUI thread. VALIDATE `test_agent_review.py` BEFORE+AFTER (§7
  thread-affinity). Do this WITH the Phase-D2 controller decomposition — same seams,
  same thread-affinity risk; do not do them twice.

The largest new thread. Build bottom-up; the manifest is the keystone everything
else consumes. Do NOT build the agent cleanup skill before the primitives are solid.

1. **`context_manifest()` — the keystone (core) — BUILT (237/237b), reconciled
   to the assembler at delta 0.** One cheap read returning, per
   context item: `seq, role, agent_mode, status, in_context, tokens, preview(~60ch),
   skill_span(name|null), is_duplicate_of(seq|null via length+hash), staleness_score`.
   For a summary row also: turns folded, original tokens, compression ratio, how many
   folded turns were duplicates. Pure read, never raises. THE shared source for the
   inspector (UI) and the cleanup skill (agent) — build once, before either consumer
   (§6 one-algorithm; precedent `list_summaries`). NOTE: `agent_mode` is monochrome
   until Phase-F chat/tutorial mode exists; include the field now. ADDED in 237b:
   `full_tokens` per turn (full-body restore-cost; `tokens` is the in-context cost,
   = the stub for evicted turns — the fix that made the assembler reconcile to 0).
2. **Token Inspector panel (UI) + chat split-line.** Workshop panel, read-only
   projection of the manifest. Foldable sections per source: **Instructions** (the ~6k
   `_build_system` baseline — splittable: core / project / mode / skills-catalog),
   **Chat** (recent raw), **Compactions** (each summary; click → chat jumps to
   `covers_from_seq`), **Active files / evicted stubs**. Each row: label · tokens · %.
   Total at top == the chat counter (§6: panel and counter both call
   `compute_context_tokens`; the panel asks for parts). Chat-panel: a split line under
   the total — `sys 6.0k · chat 13.5k`. Refresh on EXISTING events (turn-done,
   fold-done, file add/remove) — NO polling timer, NO toggle (it's len//4 over an
   in-memory list already computed each turn; cheap). Name: **Token Inspector**.
   *Decision: dedicated panel, do NOT merge the context-files panel — different
   lifetimes (curatable working set vs read-only derived view). Link, don't merge.*
3. **Cleanup operations (core) — DONE (264/268).** `drop_turns(seqs)` (L1, `status='dropped'`,
   reuses `set_turn_status_range`), `collect_dropped()` (L2, gather scattered dropped
   stubs into one collapsed container — the mirror of L2 summary roll-up),
   `delete_turns(seqs)` (L3, hard `DELETE` + `VACUUM`, §0.1 eligibility-gated:
   whole-turn, not referenced by a surviving summary/commit/snapshot). L1/L2 are
   agent-exposable tools; L3 is UI-only at first (too sharp for autonomous use).
4. **Skill-body dedup (the confirmed gap).** `use_skill` re-injects the full body
   every call with NO supersession (unlike file reads, which supersede via `[REREAD]`).
   Confirmed: 32 identical onboard-preflight bodies (~98k tok) accumulated over one
   heavy-testing session. Fix: on `use_skill`, supersede the prior identical active
   body (`in_context=0`) — same dedup-at-persist pattern as patch 173. Lossless
   (identical text). Reuses the manifest's hash signal.
5. **`context-cleanup` skill (agent, LAST).** A governed skill over manifest +
   cleanup ops. Two modes (§2.6): cheap (metadata-only, drop duplicates by seq) and
   deep/evaluate (deliberately load dropped content, judge, drop/keep). Dogfoods the
   skill system. Only after 1–4 are on disk and verified.

### Phase B — Chat-render & panel polish

1. **Copy feature (SPEC LOCKED — build first; renderer now stable).** Two menu items
   in `_msgTools` (chat_render.js ~234): **Copy** (clicked message) · **Copy turn**
   (whole turn). ONE remembered Visible/All switch (`app_config.settings["copy_mode"]`,
   seeded via `cfg()`). **Visible → DOM** (structural walk honoring per-container
   `.collapsed`, skipping chrome — fixes the `done✓0s` mash; pure JS, navigator.clipboard
   with execCommand fallback). **All → STORE** via a new `_CompactionBridge` @Slot
   (pull AgentMessage(s) by turn-id, format Python-side, set clipboard — reuse
   `serialize_conversation`). Shared labelled markdown-ish format (per tool: `⚙️ name`,
   `arguments:`, `output:`). Container map: think `.think(.collapsed)/.think-body`;
   tool `.tool#tcid(.collapsed)/.tool-name/.tool-body pre code` skip `.tool-status/.instr`;
   batch `.batch-container`; skill `.skill/.skill-header/.skill-body`; compaction
   `.compaction/.summary[data-summary-md]`; bubbles `.msg-user/.msg-assistant`.
   Two verified steps: JS visible path, then the bridge all path. Absorbs the old
   193-OWED copy bugs. Anchors to re-verify: `_msgTools` ~234, `.dots` router ~1034+,
   `cfg()` defaults ~330, `_CompactionBridge` ~1901 / registerObject ~1255,
   `serialize_conversation` core/compaction.py ~184.
2. **Per-container stable IDs (own session — now blocks a lot).** `#chat` is FLAT;
   `.msg` bubbles carry `data-turn-id` but containers have no stable per-container
   identity (the 233 failure is direct evidence). BLOCKS: the L2 collapsed
   hidden/dropped-container, all-container context menus, container-as-unit copy. A
   real render-router patch — own fresh session, do NOT tail-splice.
3. **Naming debt: `hidden` → `dropped`.** The B1 work used "hidden" in JS/notes
   (`_greyTurn` note text, etc.); §2.6 locks the word as "drop". Sweep JS + notes to
   match. Small, but it's debt now the word is decided.
4. **Row-snap chat scrolling** (`scroll-snap-type: y proximity` on `#chat`,
   `scroll-snap-align` on rows; verify vs autoscroll/`forceScrollBottom`).
5. **Editor-panel token counter** (token size by filename in `workspace.py`, routes
   through `compute_context_tokens`).
6. **Explorer token-export options** (per-file tokens in tree + `export.txt`;
   total-only option). Both route through `compute_context_tokens`.

### Phase C — Core backend & context tools

1. **UNDO-ROLLUP.** `undo_rollup(l2_event_id, session_id)`: read the L2's
   `supersedes_json`, flip those L1s `in_context=1`, set the L2 `in_context=0`
   (append-only; recoverable both ways). UI control on the L2 bar. Pairs with C2.
2. **A3 — context-restore pinning.** Wire "restore to context" to `pinned` →
   assembly emits the range raw, summarizes recent that must yield. Reversible.
3. **Compaction-bar tokens (REAL build — V7's "already calculated" was FALSE;
   `tokens_folded` does NOT exist, only `summary_tokens`).** Sum
   `chat_turns.token_count` over the folded range AT FOLD TIME (compaction/store),
   persist into summary details, read in BOTH controller payload sites (replay +
   live — replay must NOT query per-bar, the patch54a flood guard), render
   `Total: 26k → 543 tok`.
4. **Agent roll-up automation POLICY** (tools exist, patch 146): add prompt guidance
   (disposable bugfix segments yes; precious early-roadmap segment no).
5. **Semantic compaction V1.** LLM picks the cut point from a cheap turn manifest —
   still ONE contiguous fold. SAME manifest the agent roll-up + auto-evict need: lift
   the shape into ONE place (`compaction.build_manifest(kind=…)`, and reconcile with
   the Phase-A `context_manifest()` — likely one manifest, parameterized) BEFORE the
   second consumer, so they can't drift.
6. **Batch apply/discard-all diffs; recently-modified tab (`fs_commits`-backed);
   Workshop resizable (`QSplitter`); settings soft/hard limits panel; editor
   `open_text_buffer`.**
7. **Three-section context panel** — MAY be subsumed by the Phase-A Token Inspector
   (the inspector itemizes the same baseline). Resolve overlap before building;
   likely the inspector IS this.
8. **Guarded compaction-delete + backup LOAD** (backups exist; no load fn — pairs
   with UNDO-ROLLUP / A3 / the L3 delete machinery).

### Phase D — Structural refactoring (debt removal — the reason for the cleanup)


> **Phase-D STATUS (patch313-319/D1b):** D3/D2(a/b/c)/D1a/D1b ALL DONE. D1b
> (313-319) made the checked-set authoritative + killed the 109-115 settle. **D4
> (theming) DEFERRED as cosmetic debt** — survey found 332 setStyleSheet sites,
> shallow duplication (top repeat 7×, long tail of 2× one-offs); a constants/.qss
> extraction is low-value + high-churn with no functional gain, and Phase D's
> structural goal (decouple God-Classes, isolate git, testable replay, kill the
> FileTreeModel race) is COMPLETE without it. Frontier moves to **A5**
> (context-cleanup skill) on the clean pillar; consolidate V8→V9 at this phase
> boundary (compress Phase D to a done-line per §0 detail-gradient). OWED before
> a future D4: re-cut the 318 dead-code sweep surgically; the file_tree:333
> singleShot(10) rename settle is the last old mechanism.
>
> **Phase-D STATUS (patch308-312/Phase-D):** D3 DONE (git_tools). D2 DONE
> (a threads / b chat_replay_manager pure / c bridge). D1a DONE (file_tree_state
> pure math). **FRONTIER = D1b** (rewire FileTreeModel to a checked-path set as
> source of truth, project tri-state/labels via file_tree_state, remove the
> QTimer.singleShot settle hack — the 109-115 race root). RISKY/behavioral: own
> session, test_agent_review before+after + LIVE smoke, probe after one failed
> fix. Then **D4** (theming: inline setStyleSheet -> dev_center.qss, trivial).
> After D1b+D4 -> Phase D complete; frontier returns to A5 (context-cleanup
> skill) on the clean pillar; AND consolidate V8->V9 (compress Phase D to a
> done-line — the §0 detail-gradient compression boundary).*Decouple the God-Classes. Write-new-file, not splice (§6). Preserve §7 invariants.*

1. **FileTreeModel refactor.** Separate filesystem *data* state from *view/proxy*
   state (the chat_render.js extraction pattern). Pure-Python tree + selection;
   tri-state math + fs-watching OUTSIDE Qt; `FileTreeModel` a dumb projection via a
   unified `sync_state()` — kills the `QTimer.singleShot(0,…)` settling hack (root of
   the 109–115 arc). The deferred two-color folder match-count delegate folds in.
2. **Controller decomposition (`AgentSessionController`, ~1500 lines).** Extract
   `_chat_history_to_js` + replay into `chat_replay_manager.py` as PURE functions
   (AgentMessage → JS, unit-testable without Qt). Move `_CompactionBridge` +
   `_register_web_channel` to a standalone class. **CRITICAL Qt thread-affinity
   danger** — validate `test_agent_review.py` before AND after. Dedicated session.
3. **Git/Store separation.** Extract git fns (`ensure_repo`, `commit_edit`,
   `is_git_repo`) from `session_store.py` into `core/git_tools.py` so a git failure is
   isolable from a DB-transaction failure.
4. **Unified theming engine.** Inline `setStyleSheet` (settings/chat/status/approval)
   → a `dev_center.qss` loaded at startup. Dogfoods the `theme-ui-color` skill.

### Phase E — Track B persistence (depends only on spine + git, both built)
- **B1 Snapshots** (pointer; manual + auto-on-clean-close; restore = checkout +
  reload + truncate view; captures undo-rollup state free; ALSO the recovery net for
  a messy test session — snapshot before abandoning. Resolve session-id + working-tree
  policy first).
- **B2** Diff deferral + pending-task persistence.
- **B3** Project Hub / Activity panel (one `events` source; lenses = SQL WHERE; FTS5
  search; DB-backup slot).
- **B4** Undo stack + agent tools (git-native pickaxe).
- **B5** KB evolution + **L3 digest** data home + injection (a `documents`
  `kind='digest'` or pinned `kb_note`, injected at session start into `[KB index]`;
  update = ONE LLM call over current-L3 + L2s-since → new L3 SUPERSEDES old. TRAP: L3
  is a FINDING about the PROJECT, never a transcript digest).
- **B6** Workflow engine + End Session + `tasks` table + todo board + L3 update +
  multi-level assembly (greedy fill across levels at build time).
- **B7** Synthesis / roadmap generator (`core/corpus.py`; can regenerate this file).

### Phase F — New product direction (DESIGN-LOCK LATER — stubs, not build-detail)
*Enough recorded to not lose the idea; each needs a design pass before building.*

1. **Chat mode + personalities → TUTORIAL mode.** A NEW agent mode (`chat`) with
   selectable personalities — managed *like* skills (`.md` + frontmatter) but a
   SEPARATE registry: personalities shape VOICE/teaching, carry NO `write_authority`
   (a different concern from the skill governance span). Target: an educational
   tutorial mode where the agent uses the LIVE codebase to teach the user. Sibling to,
   not part of, the skill system. (`agent_mode` already threads through the manifest,
   §8-A1, in anticipation.) Needs a design pass.
2. **Codebase interdependency / structure made visible** (to agent AND user). Leading
   approach: an `ast`-derived import/call GRAPH stored as a `documents` artifact,
   rendered for the human + injected like the L3 digest — dependencies are a GRAPH
   (exact, symbolic), not a similarity problem, so vectors are the WRONG tool. A
   vector/embedding layer earns its place ONLY for fuzzy "what code is about X" over a
   too-large-to-read corpus — later, paired with B7. Discuss symbolic-vs-vector first.
3. **Agent retrieval discipline — targeted read vs whole-file.** Whole-file reads
   bloat context and force compaction. A grep/line-range-discipline skill (read only
   the matching span) is a real token-efficiency win — partial reading as discipline,
   not a workaround. Dogfoods the skill system. LINK: this is the read->extract->drop discipline — same pattern as A5 context-cleanup + evict_context/drop_turns; graduate F3 from stub to a concrete skill once A5 lands (build them together, they share the manifest + cleanup ops).

### Verify-first (re-confirm if touched)
Token counter label==trigger; no auto-compact below ~49k; batch ceiling ~24k;
suspend/skip-next/computed-floor; render markdown/bridge/replay/tool-calls;
commit-on-edit lands SHAs (134 — spot-check each session); skill spans pair cleanly;
debug channels toggle (all-off → near-silent startup); active-skill line injects;
**bounded-DOM: after `compact_now`, `#chat` holds no `in_context=0` node (235).**

---

## 9. HOUSEKEEPING & LOOSE ENDS (track until cleared)


- **D1b loose ends (patch313-319/D1b).** (1) patch318 dead-code sweep
  (_reapply_checks removal + SEL-TRACE/patch114 trace-line strip) APPLIED then
  REVERTED — selection broke; the trace blocks wrap live statements in
  _do_fs_refresh. RE-CUT surgically: trace LINES only, leave try:/live intact;
  _reapply_checks removal is safe alone (zero live callers, confirmed). (2) ~208ms
  _drive glyph-repaint on fs-refresh — inherent to N proxy repaints with live
  signals; batch via the deep FileTreeModel data/view split (the full D1b form).
  (3) file_tree:333 singleShot(10, self.load) rename settle — last old mechanism,
  own small patch. (4) test cruft (test2.txt/text2.txt/tmp_test.txt) getting
  committed — gitignore + git rm.
- **Phase-D loose ends (patch308-312/Phase-D).** (1) `ReviewBridge` is DEFINED
  TWICE — `main_window.py:35` AND `agent_controller.py:38`. Dedup (likely keep one,
  import it). (2) `pytest-qt` was MISSING — the §7 test_agent_review guard was
  silently inert across all prior Phase-D claims; now installed (venv). Add it to
  the dev deps / session_start verify. (3) GPU-read watchdog hit:
  `_refresh_gpu_state` (settings.py:1017) -> `_read_current_gpu_state` (main.py:26)
  blocked 152ms on the GUI thread at startup — move to a worker (same disease A.5
  cured elsewhere; one-line _StoreScanThread fix). (4) dead `_dedup_reread_in_store`
  / `_dedup_skill_bodies_in_store` still in agent_controller (300 left them) — sweep.
  (5) relocate `_StoreScanThread` long-term home is `ui_qt/shared/` — DONE (309).
- **A.5 RESIDUAL FREEZES — RESOLVED (299-307).** All named GUI-thread blocks off-thread
  via `_StoreScanThread`. Explorer flicker fixed (306). NEW dead code to sweep:
  `_dedup_reread_in_store`/`_dedup_skill_bodies_in_store` (300 routes _on_finish through
  the threaded tail; the old methods are now unused). SEL-TRACE/patch114 lines in
  `_do_fs_refresh` are noise — strip with the D1 FileTreeModel refactor. `_StoreScanThread`
  is in `agent_controller`; file_tree/panel_base import it from there — relocate to
  `ui_qt/shared/` in D2 (avoid the latent circular-import).
- **A4 DONE (270/271/270b).** Skill-body whole-turn dedup at the p173 seam. A5 (`context-cleanup` skill) is the next A-item, BUT the §8 frontier is now the TOOL-BURST FREEZE (§9) — it blocks usable dogfooding and must be fixed first.
- **A3 DONE (264/268).** Primitives + agent tools built, disk-verified (destructive round-trip on a /tmp copy). NEXT A-item: A4 (skill-body lifecycle redo, whole-turn machinery — 239 bare-result eviction reverted 248) then A5 (`context-cleanup` skill over manifest + drop_turns/collect_dropped). NOTE: `_delete_eligible` supersedes_json check is intentional dead-code for turns (guards summaries, unreachable by delete_turns) — leave it; documented in README_patches 264.
- **Skills↔Skill-log UX DISCREPANCY (NEW — design + build).** The Inspector "Skills"
  section reads "onboard-preflight (18 turns)" which LOOKS like one active 18-turn
  span, but it is actually the SUM of turns across MANY closed spans (the Skill-log
  panel shows 37 separate onboard-preflight spans). Two panels, two incompatible
  mental models of the same data: the Inspector aggregates by skill NAME (token lens),
  the Skill-log lists every span (lifecycle lens), and neither links to the other.
  HOW WE MIGHT SOLVE IT: (a) relabel the Inspector group to kill the false "active"
  read — e.g. "onboard-preflight — 18 tok-bearing turns across 12 spans (none active)",
  with an explicit active/closed marker; (b) make the Inspector skill group EXPANDABLE
  into its spans, each span row carrying its seq range — the SAME span identity the
  Skill-log uses (skill_spans event_id), so the two panels share one span model
  (§6 one-algorithm: a shared `skill_spans()`-derived view both consume); (c) clicking
  a span in either panel highlights/scrolls the other (cross-panel link, like the
  deferred compaction jump-to-seq). UX REFINEMENT (NEW, agreed): group the Skill-log PER SKILL NAME — every onboard-preflight span lands inside ONE collapsible onboard-preflight container (a flat list of every span is unreadable). EXCEPTION: ACTIVE spans pinned ABOVE the containers, outside them, always visible — the active span is the one you act on, never bury it. Data exists: 250/251 expose skill_span_id + skill_span_active. Same one-span-model both panels share (option b). MINIMUM viable: (a) now (label honesty), (b) when
  the skill-body lifecycle is redone (the spans become actionable — fold/evict per
  span), (c) later. Root cause is conceptual: ONE span model, two lenses — unify the
  model, keep the lenses.
- **Restore-COLUMN blank (NEW — probe next session).** Header full-restore total
  (263) works (662.7k full). Per-row restore column stays blank: folded/evicted turns
  either don't carry `full_tokens` into `_row`, or inactive turns carry `skill_span`
  → route to Skills not Chat. Probe: count
  `[i for i in context_manifest('qt_session') if i.get('kind')=='turn' and not i.get('in_assembler')]`
  and check each for `skill_span`.
- **Restart double-open + lifecycle (NEW — own session).** Clicking restart TWICE
  spawns two app instances (no single-instance guard / debounce on the restart
  handler); general flaky restart behaviour reported. ADD progress UI: shutdown/restart
  actions shown in an info box / field next to the restart button (saving DB, layout,
  cleanup); startup has a 3–4s dead span before the window appears — show progress
  (terminal output acceptable, or a dedicated startup panel). One restart/lifecycle
  session for the cluster. SCHEDULED: its own session AFTER A4/A5 — orthogonal to the context work (touches main_window/lifecycle, NOT the store), so do NOT interleave with cleanup patches. Cluster = single-instance guard (double-open) + shutdown progress UI (saving DB/layout/cleanup) + startup dead-span progress.
- **C-metric: lifetime tokens processed (deferred to project-stats / B5).** "How many
  tokens computed so far this session" incl. superseded dups — a THROUGHPUT statistic,
  not a context snapshot; needs a session-wide cumulative counter. Pair with B5 metrics.
- **Inactive-turn section routing (minor).** 263 routes ALL folded/evicted turns to
  Chat (greyed); a folded skill-body/file shows in Chat not its origin section.
  Acceptable; per-section routing is a later refinement.
- - **Dead code:** `file_result_ids_in_context` (238d) orphaned — sweep next checkout.
- **240 green-probe** stripped (249); **236 leak-probe** still in tree.
- **Compaction-row jump-to-seq** (Inspector summary double-click) deferred — needs a
  chat_render.js scroll-to-seq bridge (same cross-panel-link mechanism as the
  Skills↔Skill-log fix above; build once, reuse).

- **TOOL-BURST FREEZE — ROOT-CAUSED + LARGELY FIXED (290-298, committed 68179df/315b1fd).** A GUI-thread stall WATCHDOG (bg sampler, live main-thread stack; now a kept debug channel) named every frame in one run after 6 sessions of wrong theory. Causes + fixes in README_patches 2026-06-07 and §4 ledger. RESIDUAL (next session, Phase A.5): the `_on_finish` ~900ms synchronous tail (thread it — split store-scan from GUI-repaint) + `estimate_tokens` on the GUI-thread counter path (163ms, watchdog-caught). Enable the `watchdog` channel to re-measure. The OLD open note (now resolved, kept for history):
- **TOOL-BURST FREEZE — STILL OPEN (282/283/285 did NOT fix it; the §9/§280 `refresh_active_files` attribution was WRONG).** Symptom (user, repeated): the UI locks DURING a running skill's tool-call burst (use_skill -> list_directory -> read_file... -> end_skill) and releases when tools stop; scroll-lock is the symptom, not the trigger. RULED OUT this session: Python GUI-thread timers (poll_logs/status._check_all probed SILENT), DOM size (bounded 21k->2.2k via 285, still stutters), the scroll handler, the #chat MutationObserver (286 coalesced it, no fix), the log buffer (284 reverted), loaded_files/refresh_active_files cost (282/283 fixed it, freeze persists). LIVE LEAD — START HERE NEXT SESSION: handle_agent_event (GUI thread) calls _refresh_token_counter on usage/turn_end and many events; _refresh_token_counter (line ~1698) runs compute_context_tokens AND refresh_token_inspector() (line ~1713) — a tool burst fires these rapidly -> repeated full token recompute + inspector rebuild ON THE GUI THREAD per event. SAME shape as the 280 bug (inspector riding inside the counter) but on the PER-EVENT path. PROBE _refresh_token_counter duration when called from handle_agent_event during a burst BEFORE patching (§4a); then gate the inspector to visibility (mirror 280) and/or debounce/move the recompute off the GUI thread. The OLD note (kept below for history, now superseded):
- _superseded_:**  — PARTIALLY FIXED (280/281); FINISH next session (README 280/281): freeze 2.85s->~1s via the inspector visibility gate (280) + the loaded_files per-turn memo (281). OWED, no compromise: (1) persist `path` on the tool_result row at write time (schema 30->31) so loaded_files is an indexed SELECT not an O(history) JSON re-parse (why the freeze grew over a session); (2) thread the _on_finish tail (§7, validate test_agent_review.py before+after). Do #1, re-measure, then #2.**
  The app stalls (then recovers) at the END of any turn that ran tools. Isolated to
  `_on_finish` AFTER the REREAD/skill-dedup steps (both proven NOT the cause: dedup
  returned [] = zero work and it still froze). Last call in `_on_finish` is
  `self.refresh_active_files()` — suspect it scans the store synchronously on the GUI
  thread (read_first §8: CPU/IO off the GUI thread). PROBE: time refresh_active_files;
  if it's the cost, move the store read to a QThread + queued signal like the L2/idle
  threads. Pre-existing (A4 just surfaced it via close log-watching); NOT an A4 bug.
- **A4 PROBE in tree:** `python patches/probe_a4_dedup.py [session]` — read-only, prints
  every skill span + body hash + what `stale_skill_body_spans` returns ([3] must match
  [2]). Keep until the freeze above is chased; `git rm` after.
- **Dev-Center input-terminal multi-line paste mangling (NEW — probe).** Pasting a
  multi-line command block into the in-app terminal collapses it to ONE line (newlines
  stripped), so `cmd1 \n cmd2` runs as `cmd1 cmd2` — args/filenames of later commands
  get swallowed by the first (observed: three sed/grep lines became one sed, every later
  token read as a filename -> spurious "No such file"). Works correctly from the OS
  terminal (Konsole) and survives an app restart -> it is the WIDGET's paste handler,
  not the shell. WORKAROUND: paste ONE command per line, or `;`-join. Sibling to the
  §0 stray-tag drop. Suspect the terminal input widget's paste/insertFromMimeData path
  not preserving `\n`. Probe next session.
- **§10 ANOMALY — idle DOM `tools` oscillation (NEW, probe next session).** With no
  user action for 20+ min, the leak-probe shows `tools` cycling ~106↔115 every ~60s
  (nodes stay bounded — 235 is fine; separate). Something adds ~9 tool nodes then
  removes them periodically. Suspects: skill-panel live refresh, the 194c
  reading-overlay synthetic row, a replay/self-check re-run. The kept leak-probe
  (patch 236, deliberately in tree) is the tool to chase it. Revert 236 once chased.
- **patch 236 leak-probe is IN TREE by intent** (`[leak-probe] nodes/tools/liveTimers`
  every 20s). Carried for the inspector work + the anomaly above. `--revert` when done.
- **Stuck `read_file`/reread timer (cosmetic).** `instrStart` without a matching
  `instrStop` on the superseded/reread path; 234/235 clears it for FOLDED tools, an
  ACTIVE stuck spinner can still occur. Small fix: `instrStop` on the supersede path.
- **`.tool leaked into #chat during fold` self-check** still fires on
  `expand_folded_range` (pre-existing render-router issue; separate from the OOM).
- **`web channel attached` fires 4–5×/load** — idempotent; now on the `bridge`
  channel (quiet by default); collapse to one eventually.
- **Duplicate `window.setAutoExpand`** (harmless last-wins) + `_syncMirror`/
  `currentCompactionDiv` (verify no external reader, delete) — fold into Phase-D.
- **`exports/` in git** — decide whether to gitignore. **`get_excludes` env
  round-trip** (tool_registry) — pass root explicitly.
- **Service launcher hardcoded to rldeck** (processes/status); `services.json` stubs
  the fields — a per-project service-launcher feature is half-built.
- **First-run onboarding wizard** (greet, walk features, ask agent name — half exists
  via picker + agent.json).
- **`comment-diet` skill (B5-era).** Rubric skill via the diff/review flow: KEEP
  anchors/`# ---` markers (LOAD-BEARING), WHY, lesson refs, public docstrings; SHRINK
  narration; REMOVE comments restating the next line, dead code, stale TODOs. Record
  "dieted at seq N" per file; skip already-dieted unless fs-SHA changed. TRAP: never
  touch patch-anchor lines.
- **TERMINAL quirk:** a stray `</parameter>` tag pasted into a command triggers
  `[TERMINAL] shell not ready — command not sent` and the command is silently dropped
  — re-issue clean. (read_first will codify "no trailing tags after EOF".)
- **Lost pre-57 conversations unrecoverable** — historical note.
- **Eviction model refinements (decide in A5 / B5; do NOT hot-fix) — full
  discussion in `CONTEXT_MANAGEMENT.md`.** (a) "Body leaves" = the DB row's
  recorded text via L3 DELETE+VACUUM; NEVER the disk file. (b) Two eviction kinds:
  reconstructible (file reads — DB body redundant with disk) vs irreplaceable
  (non-file output — DB body is the only record); the former rank high as L3
  candidates. (c) A deliberate "throwaway / loaded-for-testing" intent is a clean
  direct-to-L3 delete (the §0.1 carve-out working as designed, not a violation) —
  note the WHY as provenance (§2.2-legal), not a verdict. (d) Eviction records
  PROVENANCE not JUDGMENT (path/SHA/finding-pointer); judgment stays transient,
  recomputed by the manifest. (e) Session/project METRICS (files read/evicted/
  findings/dups) need ZERO new per-eviction storage — manifest aggregations
  consumed by B5 (L3 digest) + the session report. DEFERRED to B5: record the
  finding-pointer link on the evicted turn so the digest traverses
  evicted-body→finding without re-deriving.

---

## 10. SESSION CHECKOUT (read_first §11 — the ritual)

Three artifacts, in order: (1) the `README_patches.md` dated block (mechanics,
patch numbers); (2) an update to THIS file's §4 DONE ledger + §8 owed list (post-V8,
amend the file directly rather than spawning a new handoff doc — keep ONE source of
truth); (3) the narrow context preset(s) the next session opens (read_first §10 —
minimal, ~2–4 files, the rest by grep). Next session opens THIS file + the preset and
runs §11 first.

---

## 11. RECONCILE-FIRST GREP BLOCK (RUN BEFORE TRUSTING ANY LINE)

> **Post-A2 reconcile additions:**
> - `context_manifest` PRESENT + delta 0; **Token Inspector ON DISK** (panel +
>   `context_inspector_data` + `tool_result_ids_in_span`).
> - **skill-body eviction is REVERTED** — grep `tool_registry` `end_skill` for NO
>   `evict_turns` call (248 stripped it); if present, 248 didn't hold.
> - **250–263 ON DISK:** `skill_span_id`/`skill_span_active` in `context_manifest`;
>   `_build_system(itemize=)`; Inspector `_sorted`/`_on_header_clicked`/`_resort_only`
>   + `self._data` cache; `token_inspector_sort`/`token_inspector_expanded` in
>   app_config; col-4 "restore" + `self._restore_total` header label.
> - **NO Qt sort engine in token_inspector** —
>   `grep -nE "setSortingEnabled|setSortRole|_NumItem|__lt__" token_inspector.py`
>   → expect NONE (Python-side sort only; the three Qt-sort attempts all crashed).
> - Instructions itemization is now DONE (was listed not-on-disk; remove from the
>   not-yet list).
A3 ON DISK (264/268): drop_turns/collect_dropped/delete_turns in session_store + drop_turns/collect_dropped agent tools (NO delete_turns tool — L3 UI-only). STILL NOT on disk: the redone skill-body lifecycle (A4), cleanup skill (A5), per-container IDs, Copy feature.
- schema `user_version` (expect 31 — patch282 bumped 30->31 for chat_turns.path);
- **A.5 freezes (299-306) ON DISK:** `_StoreScanThread` + `_TokenCountThread` in
  agent_controller; `_run_finish_tail`/`_finish_*_scan`/`_finish_*_apply`;
  `_warm_tokenizer`; `render_data`/`_prefetched` in token_inspector; `scan_files(root=`
  in scanner; `_build_tree` in file_tree (the removeRows wipe is HERE, not in load);
  `session_store.db` skip in panel_base `_on_fs_change` (NOT a blanket .dev_center skip
  — 304 was reverted);
- skill folder homes (`*/SKILL.md`, no flat); `use_skill`/`end_skill` + the shared
  `WRITE_TOOLS` gate; `skill_spans` + LIFO pairing; `script_paths` on `Skill`;
- `core/debug.py` registered channels + `set_enabled`/`set_all_enabled`;
- the `## ACTIVE SKILL` injection in `ai_client`;
- **bounded-DOM: `folded_turn_dom_ids` (session_store) AND `window.pruneFoldedTurns`
  (chat_render.js) BOTH present** — the 235 lesson: store half can exist while the JS
  half is missing and the guarded call silently no-ops;
- `load_active_context` skips `in_context=0` (the counter is correct; don't "fix" it);
  `include_hidden` flag is render-path-only (grep no non-render caller passes it);
- `tokens_folded` STILL absent (only `summary_tokens`) — §8-C3 is a real build;
- `context_manifest` PRESENT + reconciled to the assembler (delta 0, 237b); turn
  items carry `full_tokens`. **STILL NOT on disk** (Phase A/B targets): Token
  Inspector, `drop_turns`/`collect_dropped`/`delete_turns`, skill-body dedup, the
  Copy feature, per-container IDs;
- patch 236 leak-probe presence (decide keep/revert);
- HEAD branch durable (no orphaned shadow-only commits).
