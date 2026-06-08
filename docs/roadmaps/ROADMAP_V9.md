# Dev-Center — Roadmap V9 (Consolidated Source of Truth)

> **This is the single authoritative document.** It supersedes ROADMAP_V8 and all
> V8 handoffs. Those are retained as HISTORY only — if they disagree with V9, V9 wins.
> Companion living files (NOT superseded):
> `read_first_dev.md` — the working agreement (HARD RULES) and
> `patches/README_patches.md` — the per-patch deep archive (mechanics, anchors,
> gotchas; reference only).
>
> **A roadmap is a CLAIM until verified on disk.** Every session opens by running
> the §11 reconcile grep block before trusting any line here. The whole project
> history is handoffs asserting work that wasn't on disk; this document is no
> exception — check, don't trust.
>
> **PATCH-LOG LINKING CONVENTION.** Built work is described here at HIGH LEVEL and
> tagged `patchNN`. For mechanics — anchors, exact functions, gotchas — `grep` that
> number in `README_patches.md`. The roadmap holds the picture; the patch log holds
> the wiring. Detail is a GRADIENT: built systems compress to "what it is + key
> invariant + patch ref"; unbuilt work expands to "enough to build it." Nothing is
> lost; built history just stops eating the space the frontier needs.
>
> **Last consolidated:** 2026-06-07, at the Phase-D phase boundary — Phase D
> structurally COMPLETE (D1a/D1b/D2a-c/D3 built patch308-319; D4 theming deferred
> as cosmetic debt), the 318 re-cut + singleShot-settle cleanup landed (320/321).
> Schema `user_version` **31** (patch282, `chat_turns.path`). Frontier = Phase A5
> (`context-cleanup` skill) on the now-clean structural pillar.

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

### 0.1 The deletion carve-out (the one sanctioned exception)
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

> **Deep reference:** the full context-management model (eviction semantics, the
> three removal levels, dedup-vs-staleness, deletion ethics, the two eviction kinds,
> the manifest→digest/metrics path) lives in `CONTEXT_MANAGEMENT.md`. The roadmap
> keeps what's needed to BUILD; pull that file for the full conceptual picture.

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
  + a gate exist (Phase A delivered the manifest).

### 2.3 Render & UI
- **Render layer = thin JS projection behind a stable `window.*` contract**
  (patch 116–118). PySide is correct; do NOT port to TS. Web view is a dumb
  projection; all real logic stays Python-side. This seam is SACRED — it survived the
  §6 controller decomposition (Phase D) intact, as required.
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
  load: `skill compaction render fs_commit bridge monaco selection watchdog`. Two
  crash-safe sinks (System Log + per-session file). Core stays headless-safe (lazy
  `global_logs`); on/off lives in `debug.py`'s own `_ENABLED` set, seeded by the UI.
- Probes (read_first §4a) remain the right tool for an ACUTE single-bug hunt;
  channels are for a subsystem debugged over weeks. The two coexist. Promote a probe
  to a channel when the seam needs watching repeatedly. (The `watchdog` GUI-stall
  sampler is the canonical promoted probe — enable it during any GUI-perf work.)

### 2.6 Context curation & deletion (the Phase-A constitution)
- **One manifest keystone.** `context_manifest()` is the single cheap, token-light
  listing of every context item with metadata (tokens, status, in_context, role,
  agent_mode, skill_span, seq, dup hash, staleness). BOTH the Token Inspector (UI)
  and the agent cleanup skill consume it — one algorithm, two faces (§6 rule;
  precedent: the `list_summaries` manifest). Built ONCE before the second consumer.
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
round-trips dataclasses, replays with full structured rendering. Git layer now lives
in `core/git_tools.py` (Phase-D D3, patch308) — a git failure is isolable from a
DB-txn failure; `session_store` keeps re-export shims.

**Compaction pyramid (patch 35–99, 145–148).** Levels: 0 raw · 1 segment (BUILT) ·
2 selective roll-up (BUILT, manual checkbox + agent `list_summaries`/`rollup_summaries`
over one shared core; violet bars) · 3 project digest (KB-homed, UNBUILT — §8). One
assembler `load_active_context` honors both axes (skip `status≠active`, skip
`in_context=0` unless pinned) and emits summaries at their covered position. Visual
expand reads folded turns from SQLite at zero tokens; expand-during-stream works.
Context restore (put raw turns back in-prompt, costs tokens) is the unbuilt A3-pin
(`pinned` column + disabled stub exist).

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
(orthogonal axes). Live grey/restore iterates the affected-id list from the store.
Counter re-sums on drop/restore.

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
per-turn spine-sourced `## ACTIVE SKILL` injection. The `watchdog` GUI-stall sampler
(patch297) is the kept channel that named the 290-298 tool-burst freeze frame.

**Context-curation pillar (Phase A — patch 237–272, the headline).** `context_manifest()`
keystone (A1, 237/237b) — one cheap pure read, per-item metadata (seq/role/status/
in_context/tokens/skill_span/is_duplicate_of/staleness_score/full_tokens), reconciled
to the assembler at delta 0; the SHARED source for the inspector + cleanup skill.
Token Inspector (A2, 238–263) — read-only Workshop projection of the manifest,
reconciles to the chat counter at delta 0; per-span skill grouping, itemized
Instructions (6 `_build_system` segments), Python-side column sort (NO Qt sort
engine — three attempts crashed), 4th restore column + full-restore header total,
all sort/expand/width state persisted. Cleanup primitives (A3, 264/268) —
`drop_turns`(L1)/`collect_dropped`(L2)/`delete_turns`(L3 §0.1-gated, UI-only no agent
tool); `drop_turns`/`collect_dropped` are agent tools (NOT WRITE_TOOLS; `drop_turns`
requires_confirmation); disk-verified destructive round-trip. Skill-body dedup (A4,
270/271/270b) — `use_skill` re-injected full SKILL.md bodies with no supersession
(~98k bloat); whole-turn dedup at the p173 seam, span-aware drop (no bare-result
orphan, the 239 mistake reverted 248), lossless + recoverable + idempotent.

**Structural refactor (Phase D 308-321 + store decomp 322-326).** Phase D
resolved structural COUPLING (git isolated, replay testable, FileTreeModel race
killed) — NOT raw line-count; agent_controller/session_store stayed large by
design after D. The 322-326 store decomposition then DID reduce session_store
(2483->~570) by lifting 4 families into sibling modules behind shims. God-Classes
decoupled by write-new-file extraction off the post-freeze pillar: D3 git_tools
(308); D2a `_StoreScanThread`→`ui_qt/shared/threads.py` (309, killed a latent circular
import); D2b `chat_history_to_js`→`chat_replay_manager.py` as a PURE unit-testable fn
(310); D2c `_CompactionBridge`→`ui_qt/bridge.py` (311); D1a pure tri-state math→
`core/file_tree_state.py` (312); D1b FileTreeModel checked-path-SET source of truth +
`modelLoaded`-driven restore, killing the 109-115 `singleShot` settle race (313-319,
the glyph-paint saga cost 5 patches — fix was disconnect only the export consumer
during the proxy re-drive, keep `itemChanged` live so glyphs paint). Cleanup (320/321):
318 re-cut (trace strip + dead `_reapply_checks` removal) + the last rename-path
`singleShot(10)` settle → direct `load()`. D4 theming DEFERRED as cosmetic debt (332
`setStyleSheet` sites, shallow dup, high-churn/no-gain). DELTAS: agent_controller
2407→2179, session_store 2483→2345 across 5 focused modules. `test_agent_review.py`
green before+after every thread-affinity move (it was silently INERT until pytest-qt
installed this Phase — now a real §7 guard).

**A.5 freeze elimination (patch290-307).** The §9 tool-burst freeze, chased wrong
across 6 sessions, was named in one run by a bg GUI-stall watchdog sampler. Root: the
context/token pillar leaked GUI-thread blocking from scattered synchronous refreshes
(inspector rebuild + token recompute + skill_spans + `_on_finish` tail, all on the GUI
thread per tool event). Cured by threading the store/compute layer via the reusable
`_StoreScanThread` primitive (panels receive DATA via queued signal, only RENDER) +
moving every named block off-thread (299-307). Freezes GONE (only bare Qt event-loop
churn remains).

**Legacy sweep / rename / identity (patch 132–157).** `RLDECK_*`→`DEV_CENTER_*`;
global config → `~/.config/dev_center/`; read-cap unified (`max_read_chars`);
codename rename `Autopilot/Architect`→`Tool/Agent`; per-project
`.dev_center/agent.json` + `resolve_agent_name`, injected each turn.

**Explorer / presets / UX (patch 109–168).** Delete + duplicate; terminal write-race
guard; preset file-count badge; search/select-visible; explorer↔context-files staging;
the selection-paint fix (proxy `setData(CheckStateRole)` with the change handler LIVE).

---

## 4. DONE LEDGER (built & verified — do NOT rebuild; grep patchNN for mechanics)

- **PHASE D — COMPLETE (308-321; D4 deferred cosmetic).** God-Class decomposition +
  FileTreeModel checked-set + cleanup. D3 git_tools (308) · D2a/b/c threads/replay/
  bridge (309-311) · D1a file_tree_state pure math (312) · D1b checked-set source of
  truth + modelLoaded restore, killed the 109-115 settle race (313-319) · 318 re-cut +
  singleShot-settle cleanup (320/321). D4 theming DEFERRED (332 setStyleSheet sites,
  shallow dup, high-churn/no-gain — structural goal complete without it). RESIDUAL:
  ~208ms `_drive` glyph repaint on fs-refresh (N proxy repaints, inherent — needs a
  deeper data/view batch, low priority). test_agent_review green throughout (now a
  real guard — pytest-qt installed this phase, was silently inert before).
- **STORE DECOMPOSITION — COMPLETE (322-326 + diet, this session).**
  session_store God-Class split into spine-core + 5 sibling family modules,
  each verbatim-move behind re-export shims (git_tools D3 pattern):
  store_cleanup (322, the §0.1 destructive carve-out; birthed the `cleanup`
  debug channel, instruments drop/delete/VACUUM incl. the formerly-silent
  VACUUM-fail), store_compaction (323), store_skills (325, gathered by a
  no-op reorder 324 first — scattered family), store_files (326, dropped the
  dead file_result_ids_in_context). Then a comment-diet on the spine core
  (859->~570, code-unchanged: def-set diff clean, drop_turns resolves, test
  green). session_store 2483->~570; what remains is the cohesive spine
  (connect/migrate/seq/append_event + chat-turn CRUD + coverage_diagnostics).
- **A.5 FREEZES — RESOLVED (290-307).** Tool-burst + Workshop-open + all named
  GUI-thread blocks off-thread via the `_StoreScanThread` primitive. `watchdog` kept
  as a debug channel. Only bare Qt event-loop churn remains.
- **Context-curation pillar A1-A4 — COMPLETE (237-272).** Manifest keystone (A1,
  237/237b, reconciles to assembler delta 0) · Token Inspector (A2, 238-263,
  reconciles to chat counter delta 0; Python-side sort, restore column, persisted
  state) · cleanup primitives drop/collect/delete (A3, 264/268, disk-verified
  destructive round-trip; L3 UI-only) · skill-body whole-turn dedup (A4, 270/271/270b,
  span-aware, lossless, idempotent — the 239 bare-result eviction reverted 248).
- **Spine & git:** schema + spine + FTS5-unwired (27–29b); commit-on-edit repair
  (134/134b); chat persistence + replay (29–36a, 46).
- **Counter & compaction:** token counter unified (81/97); segmented non-destructive
  compaction (35–99); eviction + knowledge loop (100–108); compaction controls
  (75–81); bar UX + render extraction (41–98, 116–119); read-stacking dedup + evict
  render (167–188); L2 roll-up manual+agent (145–148).
- **Skill pillar (COMPLETE):** governance + enforcement (189–191); folder homes +
  migration (192); spans + container + CSS (193/195); housekeeping + git-add (196);
  Skill-log panel + validation + LIFO pairing (194a–203); scripts/ + name hard-fail
  (215/216); panel column persist (217).
- **Debug channels (205–211) + active-skill fix (212/213) + force_fold guard (204)
  + dots visibility (214) + watchdog channel (297).**
- **Hide/restore (B1 steps 1+2):** whole-turn drop + grey-in-place + live restore
  (218–224); chat-menu UX — fold-guard, flip-up, sticky dots (225–230).
- **OOM fix:** store-driven bounded-DOM blacklist prune (234 store/controller; 235 JS
  half — the actual fix; VERIFIED live).
- **Store/replay perf (282/283/285):** loaded_files_in_context O(history)→indexed
  (`chat_turns.path`, schema 30→31); active_finding fan-out batched; bounded chat
  replay (21k→2.2k DOM nodes).
- **Legacy/rename/identity (132–157); explorer/presets/UX (109–168); central-tab
  persist (131).**

---

## 5. SCHEMA REFERENCE (user_version 31)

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
           evict_stub TEXT,
           path TEXT)                    -- patch282 (schema 30->31): indexed loaded_files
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
`.dev_center/logs/debug/session_<ts>.log`. Inspector state:
`token_inspector_sort`/`token_inspector_expanded`/`token_inspector_*_width`,
`copy_mode` (Phase-B B1).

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
  claim agreed with the assembled context but the RAW rows refuted it. The forensic
  skill's core.
- **Probe after ONE failed fix (read_first §4a).** One failed attempt means the model
  is wrong; a probe corrects it cheaply. Probes stay applied until PROVEN. Promote a
  long-lived probe to a debug channel. (The watchdog named the 290-298 freeze in one run
  after 6 sessions of wrong theory — build the instrument that measures the symptom
  BEFORE theorizing.)
- **Operate on the ACTUAL artifact, not the assumed one.** Read the named file before
  acting; never reconstruct `old_text` from memory; resolve ambiguity by CONFIRMING.
- **ast.parse validates SYNTAX, not NAME RESOLUTION.** A new import or a method that
  must exist on all subclasses passes ast.parse but breaks at construction. Grep the
  import block + subclass tree as dry-run reasoning. (The `re` NameError on every
  skill load; `QGroupBox` 208.)
- **`node --check` is the only honest JS validator** (stage the temp as `*.js`). A
  Python brace-counter mis-tokenizes regex.
- **`cat -A` before anchoring when a match fails** — pasted output normalizes
  whitespace/escapes; a hidden blank line breaks a two-line anchor. SHORT ASCII
  substrings only; long anchors drift (the 269 merge fight; the 318 over-cut).
- **Extract by writing a NEW file, not splicing the minefield.** "Delete the block"
  can delete more than its PURPOSE — enumerate what leaves before deleting. (The 318
  trace-block over-cut took live statements; the 320 re-cut excised whole try/except
  units only.)
- **The `window.*` contract is the seam that keeps the harness untouched** — the
  boundary, not the language, is what makes it swappable. (Survived Phase D.)
- **A diagnostic must not perturb what it measures** (the 96 counter crash; debug.py's
  crash-safe sinks).
- **A bare `except: pass` that swallows the real error is itself a bug** (hid the
  `service.messages=` setter crash; hid the 270c hashlib NameError that left dedup
  inert). Log the traceback.
- **Two tables for two lifetimes** (continuations vs intent). **Two unload lifetimes**
  (user gentle fold vs agent evict+stub+CAR) — don't conflate.
- **Stacked `.bak`s corrupt on middle-revert → git-stash to clean HEAD, rebuild in
  small verified commits.** COMMIT between batches before any further patch on the
  same file (the 290-293 clobber).
- **Resolve removals from the STORE, not inferred from flat DOM structure** (the 233
  whitelist nuked the panel; the 234/235 blacklist is safe).
- **Data-correct + paint-wrong points at the change handler, not the data path** (the
  explorer selection-paint arc; the D1b glyph saga — to kill an emit storm, disconnect
  the specific CONSUMER, never `blockSignals` the source, which also blocks the paint).
- **NO store/compute on the GUI thread — panels are PROJECTIONS fed by queued signals**
  (§2.3 extended to COMPUTE). The A.5 cure: thread the store layer via `_StoreScanThread`;
  any panel awaiting data shows pending, never blocks.
- **Refresh by ONE chokepoint, gated + debounced** — every mutation → `invalidate(views)`;
  one coalescer refreshes each VISIBLE panel once per tick. Scattered manual refreshes
  caused BOTH the freeze AND the stale-panel bug.
- **A missing test plugin = a silently inert guard** (pytest-qt — test_agent_review
  looked green but never ran across all prior Phase-D claims until installed).

---

## 7. INVARIANTS THE REFACTORS MUST NOT REGRESS (read before any structural move)

- The **append-only event spine** (monotonic `seq`, overlays not mutation) — keep
  every system reduction a flag (§0). User deletion is the only carve-out (§0.1).
- The **strict JS/Python boundary** (`window.*` + `QWebChannel`, web view a dumb
  projection) — intact through the controller decomposition (verified Phase D).
- **Thread-safety** (`QThread` + queued Signals: `_StoreScanThread`, `_TokenCountThread`,
  `_L2RollupThread`, `_IdleCompactionThread`, `ReviewBridge`) — preserve cross-thread
  marshalling; validate with `test_agent_review.py` (pytest-qt installed) before AND
  after any move.
- The **single token-counter source of truth**; the `ui_qt/components/` + `shared/`
  package decomposition.
- The **shared `WRITE_TOOLS` gate** (one enforcement point) — never a second gate.
- The **debug channel chokepoint** (`debug.log`) — no raw `global_logs.append("[TAG]")`
  debug lines creep back.
- The **bounded-DOM invariant** — after a fold, no `in_context=0` node in `#chat`;
  removals store-resolved (§2.3).
- The **manifest reconciles** — Inspector total == chat counter (delta 0); manifest
  reconciles to the assembler (delta 0). Any new cleanup op preserves both.

---

## 8. BUILD ORDER — NEXT ACTIONS (the forward roadmap — detail grows here)

*Rule: build everything whose foundations are present; defer only what depends on
absent systems. Each patch anchor-validated, dry-run (`ast.parse` .py / `node --check`
.js), ONE heredoc + Apply/Revert (read_first §0). Confirm the mechanism on disk before
trusting any claim. COMMIT between batches (§9).*

The structural pillar is now CLEAN: Phase D complete (God-Classes decoupled, git
isolated, replay unit-testable, FileTreeModel race killed), freezes eliminated, the
context-curation primitives (A1-A4) on disk and verified. The deliberate
pre-condition for the A5 cleanup skill is met.

### Phase A — CONTEXT AS CURATED MEMORY → A5 IS THE FRONTIER

**A1 (manifest), A2 (Token Inspector), A3 (cleanup primitives), A4 (skill-body dedup)
ALL COMPLETE.** The remaining A-item is the agent skill that orchestrates them.

**A5 — COMPLETE (329-333).** FRONTIER NOW: [inspector RESOLVED 335/336, preset-deselect RESOLVED 338] B1 snapshots; HISTORICAL: the Token Inspector render regression
(only Instructions show; manifest is healthy — panel-consume bug), THEN B1 snapshots
(the recovery net to safely test the cleanup/delete skill). HISTORICAL A5 spec below:

**A5 — `context-cleanup` skill (was THE FRONTIER, now built).** A governed agent skill over the A1
manifest + A3 ops + A4 dedup signal. It authors a `SKILL.md`, it does NOT add core
(the core is all on disk and verified).
- **Home:** `src/dev_center/core/skills/context-cleanup/SKILL.md` (folder home, §2.4).
- **`write_authority: read`** — it curates the chat log via `drop_turns`/
  `collect_dropped` (context ops, NOT WRITE_TOOLS), and a `read` skill BLOCKS the
  WRITE_TOOLS gate while active (§2.4), exactly the guarantee wanted while it reasons
  over the manifest. Mirrors the inspector being read-only over the same manifest.
- **`requires_confirmation: false`** at the skill level — but `drop_turns` itself
  carries `requires_confirmation=True` (patch268), so each drop is user-gated anyway.
- **Two modes (§2.6), both in the body:** *Cheap* — read `context_manifest()`,
  act on `is_duplicate_of` directly (drop the higher-seq exact duplicate by seq),
  never load bodies. *Deep / evaluate (the differentiator)* — deliberately load
  dropped/candidate content into a scratch evaluation, judge against
  `staleness_score` as a RANKING only (never a trigger — §2.6 algorithm-vs-heuristic),
  then `drop_turns`/keep. Opt-in, for delicate/valuable context.
- **Manifest contract the body relies on** (per-turn item): `seq, role, status,
  in_context, in_assembler, tokens, full_tokens, skill_span, is_duplicate_of,
  staleness_score, preview`. `is_duplicate_of` = exact (length, sha1) match to the
  LOWEST-seq identical body — deterministic, act directly. `staleness_score` ∈ [0,1]
  = soft RANK only.
- **Stop-condition in the body** (§2.4 — the skill defines its own; no auto-close).
- **L3 delete is NOT available to the skill** — UI-only, no agent tool (§2.6).
- **Authoring template:** `core/skills/update-knowledge-base/SKILL.md` (the sibling
  agent-curation skill; frontmatter `name`/`description`/`requires_confirmation`/
  `write_authority`, then `# Title` / `## When to use` / `## Procedure`).
- Dogfoods the skill system. Only authored now that A1-A4 are on disk and verified.

> **NEW owed (Inspector polish — not blocking A5):**
> - **Restore-COLUMN blank** — header full-restore total (263) works (662.7k full)
>   but the per-row restore column stays blank. Probe: folded/evicted turns either
>   don't thread `full_tokens` into `_row`, OR inactive turns carry `skill_span` and
>   route to Skills not Chat. `[i for i in context_manifest('qt_session') if
>   i.get('kind')=='turn' and not i.get('in_assembler')]` then check each for skill_span.
> - **Active-count green** — STILL deferred cosmetic (243-247 reverted).
> - **C-metric "lifetime tokens processed"** → project-stats (B5; needs a session-wide
>   cumulative counter, not a manifest snapshot).
> - **Skills↔Skill-log discrepancy** — minimum-viable (a) label honesty DONE (250-263
>   per-span grouping); (b) make the Inspector skill group expandable into spans
>   sharing the Skill-log span model, (c) cross-panel click-to-highlight — owed when
>   the skill-body spans become per-span actionable. Group the Skill-log PER NAME
>   (collapsible containers), ACTIVE spans pinned above. Root cause: one span model,
>   two lenses — unify the model, keep the lenses.

### Phase B — Chat-render & panel polish

1. **Copy feature (SPEC LOCKED — renderer now stable).** Two `_msgTools` items:
   **Copy** (clicked message) · **Copy turn** (whole turn). ONE remembered Visible/All
   switch (`app_config.settings["copy_mode"]`). **Visible → DOM** (structural walk
   honoring per-container `.collapsed`, skip chrome — fixes the `done✓0s` mash; pure
   JS, navigator.clipboard + execCommand fallback). **All → STORE** via a new
   `bridge.py` @Slot (pull AgentMessage(s) by turn-id, format Python-side, reuse
   `serialize_conversation`). Shared labelled markdown format (per tool: `⚙️ name`,
   `arguments:`, `output:`). Anchors: `_msgTools` chat_render.js ~234, `.dots` router
   ~1034+, `cfg()` ~330, `serialize_conversation` core/compaction.py ~184. NOTE the
   bridge moved to `ui_qt/bridge.py` in Phase-D D2c.
2. **Per-container stable IDs (own session — blocks a lot).** `#chat` is FLAT; `.msg`
   bubbles carry `data-turn-id` but containers have no stable per-container identity
   (the 233 failure is direct evidence). BLOCKS: the L2 collapsed dropped-container,
   all-container context menus, container-as-unit copy. A real render-router patch —
   own fresh session, do NOT tail-splice.
3. **Naming debt: `hidden` → `dropped`.** B1 work used "hidden" in JS/notes; §2.6
   locks the word as "drop". Sweep JS + notes.
4. **Row-snap chat scrolling** (`scroll-snap-type: y proximity`; verify vs autoscroll).
5. **Editor-panel token counter** (routes through `compute_context_tokens`).
6. **Explorer token-export options** (per-file tokens in tree + `export.txt`).

### Phase C — Core backend & context tools

1. **UNDO-ROLLUP.** `undo_rollup(l2_event_id, session_id)`: read the L2's
   `supersedes_json`, flip those L1s `in_context=1`, set the L2 `in_context=0`
   (append-only; recoverable both ways). UI control on the L2 bar. Pairs with C2.
2. **A3-pin — context-restore pinning.** Wire "restore to context" to `pinned` →
   assembly emits the range raw, summarizes recent that must yield. Reversible.
   (`pinned` column + disabled stub exist.)
3. **Compaction-bar tokens (REAL build — `tokens_folded` does NOT exist, only
   `summary_tokens`).** Sum `chat_turns.token_count` over the folded range AT FOLD
   TIME, persist into summary details, read in BOTH controller payload sites (replay
   must NOT query per-bar — the patch54a flood guard), render `Total: 26k → 543 tok`.
4. **Agent roll-up automation POLICY** (tools exist, patch 146): prompt guidance
   (disposable bugfix segments yes; precious early-roadmap segment no).
5. **Semantic compaction V1.** LLM picks the cut from a cheap turn manifest — still
   ONE contiguous fold. SAME manifest shape — reconcile with `context_manifest()`
   (likely one parameterized manifest) BEFORE the second consumer.
6. **Batch apply/discard-all diffs; recently-modified tab; Workshop resizable
   (`QSplitter`); settings soft/hard limits panel; editor `open_text_buffer`.**
7. **Three-section context panel** — likely SUBSUMED by the Token Inspector (it
   itemizes the same baseline). Resolve overlap before building.
8. **Guarded compaction-delete + backup LOAD** (backups exist; no load fn — pairs
   with UNDO-ROLLUP / A3-pin / the L3 delete machinery).

### Phase D — Structural refactoring (308-321) + store decomp (322-326)

> D1a/D1b/D2a-c/D3 BUILT; store split 322-326 lifted session_store's 4 families
> (cleanup/compaction/skills/files) into siblings + dieted the spine. D4 theming
> DEFERRED. **session_store is DONE decomposing.** **agent_controller (~1975,
> 327/328 done) — _finish_tail + inspector orchestrators remain (opportunistic)**;
> the remaining structural work (the file where size correlates with real pain:
> the 290-298 freeze hunt). DONE: agent_controller threads cut (327, verbatim+
> shim) + dead _dedup sweep (328); 2179->~1975, test green. FRONTIER (next):
> **`store_db.py` base-module extraction** — external review verified the
> bottom-import cycle is REAL (store_* siblings import connect/append_event FROM
> session_store, which re-imports them at EOF; ast.parse can't catch it, §6).
> Lift connect/_now/append_event/next_seq/migrate -> core/store_db.py; both
> session_store AND the 5 store_* import from the base. Kills the cycle. The
> D3/322 shim pattern, LOW-risk-HIGH-reward — better than the deferred
> orchestrator. THEN opportunistically: thread `.finished.connect(deleteLater)`
> (verified leak, _insp/_tok_threads 1663/1721 manual-GC, affinity-gated);
> infra extraction core/system_ops.py (settings.py runs docker/pkexec/systemctl
> synchronously in Qt slots 778-874 — SRP + a latent sync-subprocess freeze at
> 859, no timeout); _finish_tail orchestrator DEFERRED (31-site callback surface
> = motion not decoupling). D4 theming
> DEFERRED as cosmetic debt. See §4 + §3. OWED
> (low priority, not blocking): re-cut nothing (320 landed the surgical 318); the
> ~208ms `_drive` glyph repaint on fs-refresh wants the deeper FileTreeModel data/view
> batch eventually; D4 (332 setStyleSheet → `dev_center.qss`) only if ever revived,
> as option-3 dedup-repeats-only (~2 patches), not the full extraction.

### Phase E — Track B persistence (depends only on spine + git, both built)
- **B1 Snapshots** (pointer; manual + auto-on-clean-close; restore = checkout +
  reload + truncate view; captures undo-rollup state free; the recovery net for a
  messy test session. Resolve session-id + working-tree policy first).
- **B2** Diff deferral + pending-task persistence.
- **B3** Project Hub / Activity panel (one `events` source; lenses = SQL WHERE; FTS5
  search; DB-backup slot).
- **B4** Undo stack + agent tools (git-native pickaxe).
- **B5** KB evolution + **L3 digest** data home + injection (a `documents`
  `kind='digest'` or pinned `kb_note`, injected at session start into `[KB index]`;
  update = ONE LLM call over current-L3 + L2s-since → new L3 SUPERSEDES old. TRAP: L3
  is a FINDING about the PROJECT, never a transcript digest). Also: session/project
  METRICS (files read/evicted/findings/dups) need ZERO new per-eviction storage —
  manifest aggregations. Record the finding-pointer link on the evicted turn here.
- **B6** Workflow engine + End Session + `tasks` table + todo board + L3 update +
  multi-level assembly (greedy fill across levels at build time).
- **B7** Synthesis / roadmap generator (`core/corpus.py`; can regenerate this file).

### Phase F — New product direction (DESIGN-LOCK LATER — stubs, not build-detail)
*Enough recorded to not lose the idea; each needs a design pass before building.*

1. **Chat mode + personalities → TUTORIAL mode.** A NEW agent mode (`chat`) with
   selectable personalities — managed *like* skills (`.md` + frontmatter) but a
   SEPARATE registry: personalities shape VOICE/teaching, carry NO `write_authority`.
   Target: an educational tutorial mode where the agent uses the LIVE codebase to
   teach. Sibling to, not part of, the skill system. (`agent_mode` already threads
   through the manifest in anticipation.) Needs a design pass.
2. **Codebase interdependency / structure made visible.** Leading approach: an
   `ast`-derived import/call GRAPH stored as a `documents` artifact, rendered for the
   human + injected like the L3 digest — dependencies are a GRAPH (exact, symbolic),
   not a similarity problem, so vectors are the WRONG tool. A vector/embedding layer
   earns its place ONLY for fuzzy "what code is about X" over a too-large corpus —
   later, paired with B7. Discuss symbolic-vs-vector first.
3. **Agent retrieval discipline — targeted read vs whole-file.** A grep/line-range
   discipline skill (read only the matching span). LINK: same read→extract→drop
   pattern as A5 + `evict_context`/`drop_turns`; graduate F3 from stub to a concrete
   skill once A5 lands (build them together, they share the manifest + cleanup ops).

### Verify-first (re-confirm if touched)
Token counter label==trigger; no auto-compact below ~49k; batch ceiling ~24k;
suspend/skip-next/computed-floor; render markdown/bridge/replay/tool-calls;
commit-on-edit lands SHAs (134 — spot-check each session); skill spans pair cleanly;
debug channels toggle (all-off → near-silent startup); active-skill line injects;
**bounded-DOM: after `compact_now`, `#chat` holds no `in_context=0` node (235).**

---

## 9. HOUSEKEEPING & LOOSE ENDS (track until cleared)

- **Phase-D residual.** (1) ~208ms `_drive` glyph-repaint on fs-refresh — inherent to
  N proxy repaints with live signals; batch via the deeper FileTreeModel data/view
  split. (2) `ReviewBridge` was DEFINED TWICE (main_window.py + agent_controller.py) —
  dedup if not already. (3) GPU-read watchdog: `_refresh_gpu_state`→`_read_current_gpu_state`
  blocked 152ms on the GUI thread at startup — move to a worker (one-line
  `_StoreScanThread` fix). (4) dead `_dedup_*_in_store` — SWEPT patch328 (zero
  callers confirmed). (5) test cruft
  (test2.txt/text2.txt/tmp_test.txt) getting committed — gitignore + git rm.

- **External-review harvest (2026-06-07, two passes — VERIFIED items only).**
  (a) **store_db.py cycle** — store_* bottom-import re-export cycle is real; base-
  module extraction is the §8-D frontier (above). (b) **infra-in-UI** — settings.py
  runs docker/pkexec/systemctl via subprocess in Qt slots (778-874), 859 docker
  build sync + no timeout (latent freeze); extract core/system_ops.py, async via
  signals. NEW debt (was untracked). (c) **thread deleteLater leak** — `_insp_threads`
  /`_tok_threads` manual isRunning()-filter lists (1663/1721), NO deleteLater anywhere
  in controller; finished QThreads linger. Fix `th.finished.connect(th.deleteLater)`,
  affinity-gated. (d) **bare-except audit** — review flags rampant `except: pass`;
  constitution already names it (read_first §11) — standing sweep, route through
  debug.log, narrow specifically; NOT blanket (some are deliberate GUI-degrade guards).
  (e) **handle_agent_event dispatcher** — proposed if/elif->dict dispatch (mirrors the
  JS DISPATCH); premise UNVERIFIED on disk, opportunistic, event-routing core = risky.
  REJECTED: yaml.safe_load in skills.py `_parse_frontmatter` (deliberate constrained
  key:value parser per §2.4, degrades not throws — design choice, not debt);
  picker/settings subprocess "duplication" (grep found infra only in settings — claim
  unproven). DESIGN-INPUT (not debt): `_build_system` provider-chain — a Phase-F
  prerequisite (per-role prompt segments for personalities/tutorial), not now.
- **Restart double-open + lifecycle (own session, AFTER A5).** Clicking restart TWICE
  spawns two app instances (no single-instance guard/debounce). Startup has a 3-4s
  dead span before the window appears — show progress. Cluster = single-instance guard
  + shutdown progress UI (saving DB/layout/cleanup) + startup dead-span progress.
  Orthogonal to context work (touches main_window/lifecycle, NOT the store) — do NOT
  interleave with cleanup patches.
- **Inactive-turn section routing (minor).** 263 routes ALL folded/evicted turns to
  Chat (greyed); a folded skill-body/file shows in Chat not its origin section.
  Acceptable; per-section routing is a later refinement.
- **Dead code:** `file_result_ids_in_context` (238d) orphaned; the two `_dedup_*_in_store`
  methods (above) — sweep together next checkout.
- **236 leak-probe still in tree** (`[leak-probe] nodes/tools/liveTimers`, chat_render.js
  ~409) — carried for the idle-DOM `tools` oscillation anomaly; `git rm`/`--revert` once
  chased.
- **§10 ANOMALY — idle DOM `tools` oscillation (probe).** With no user action for 20+ min,
  the leak-probe shows `tools` cycling ~106↔115 every ~60s (nodes bounded — 235 fine;
  separate). Suspects: skill-panel live refresh, the 194c reading-overlay synthetic row,
  a replay self-check re-run. The 236 leak-probe is the tool to chase it.
- **Compaction-row jump-to-seq** (Inspector summary double-click) deferred — needs a
  chat_render.js scroll-to-seq bridge (same cross-panel-link mechanism as the
  Skills↔Skill-log fix; build once, reuse).
- **Dev-Center input-terminal multi-line paste mangling (probe).** Pasting a multi-line
  command block into the in-app terminal collapses it to ONE line (newlines stripped).
  Works from Konsole + survives restart → it's the WIDGET's paste handler
  (`insertFromMimeData`), not the shell. WORKAROUND: one command per line, or `;`-join.
- **Stuck `read_file`/reread timer (cosmetic).** `instrStart` without a matching
  `instrStop` on the superseded/reread path; 234/235 clears it for FOLDED tools, an
  ACTIVE stuck spinner can still occur. Small fix: `instrStop` on the supersede path.
- **`.tool leaked into #chat during fold` self-check** still fires on
  `expand_folded_range` (pre-existing render-router issue; separate from the OOM).
- **`web channel attached` fires 4–5×/load** — idempotent; on the `bridge` channel
  (quiet by default); collapse to one eventually.
- **Duplicate `window.setAutoExpand`** (harmless last-wins) + `_syncMirror`/
  `currentCompactionDiv` (verify no external reader, delete).
- **`exports/` in git** — decide whether to gitignore. **`get_excludes` env round-trip**
  (tool_registry) — pass root explicitly.
- **Service launcher hardcoded to rldeck** (processes/status); `services.json` stubs the
  fields — a per-project service-launcher feature is half-built.
- **First-run onboarding wizard** (greet, walk features, ask agent name — half exists
  via picker + agent.json).
- **`comment-diet` skill (B5-era).** Rubric skill via the diff/review flow: KEEP
  anchors/`# ---` markers (LOAD-BEARING), WHY, lesson refs, public docstrings; SHRINK
  narration; REMOVE comments restating the next line, dead code, stale TODOs. Record
  "dieted at seq N" per file. TRAP: never touch patch-anchor lines.
- **TERMINAL quirk:** a stray `</parameter>` tag pasted into a command triggers
  `[TERMINAL] shell not ready — command not sent` and the command is silently dropped
  — re-issue clean. (read_first codifies "no trailing tags after EOF".)
- **Lost pre-57 conversations unrecoverable** — historical note.
- **`_delete_eligible` supersedes_json branch** is intentional dead-code for turns
  (guards summaries, unreachable by `delete_turns`) — leave it; documented in
  README_patches 264.
- **Eviction model refinements (decide in A5 / B5; do NOT hot-fix) — full discussion in
  `CONTEXT_MANAGEMENT.md`.** (a) "Body leaves" = the DB row's recorded text via L3
  DELETE+VACUUM; NEVER the disk file. (b) Two eviction kinds: reconstructible (file
  reads — DB body redundant with disk) vs irreplaceable (non-file output); the former
  rank high as L3 candidates. (c) A deliberate "throwaway/loaded-for-testing" intent is
  a clean direct-to-L3 delete (the §0.1 carve-out working as designed) — note the WHY
  as provenance, not a verdict. (d) Eviction records PROVENANCE not JUDGMENT.
  (e) Session/project METRICS need ZERO new per-eviction storage — manifest
  aggregations consumed by B5.

---

## 10. SESSION CHECKOUT (read_first §10 — the ritual)

Three artifacts, in order: (1) the `README_patches.md` dated block (mechanics, patch
numbers, anchors) — an append patch; (2) an update to THIS file's §4 DONE ledger + §8
frontier + §9 loose ends — a MERGE PATCH in place (`patches/merge_v9_*.py`, anchored on
short ASCII substrings, `.bak`-guarded, idempotent, dry-run-first), NOT a new handoff
doc; (3) the narrow context preset(s) the next session opens (read_first §10 — minimal,
~2–4 files, the rest by grep). **Compress V9 → V10 ONLY at the NEXT phase boundary**
(§0 detail-gradient), never mid-phase. Next session opens THIS file + read_first + the
preset and runs §11 first.

---

## 11. RECONCILE-FIRST GREP BLOCK (RUN BEFORE TRUSTING ANY LINE)

- schema `user_version` **expect 31** (patch282 bumped 30→31 for `chat_turns.path`).
- **Context-curation A1-A4 ON DISK:** `context_manifest` (+ `full_tokens`,
  `skill_span_id`, `skill_span_active`, `is_duplicate_of`, `staleness_score`);
  `drop_turns`/`collect_dropped`/`delete_turns`/`_delete_eligible` in session_store;
  `DropTurnsTool`/`CollectDroppedTool` in tool_registry (`delete_turns` NOT an agent
  tool — L3 UI-only); `set_turn_status_range`; `tool_result_ids_in_span`;
  `stale_skill_body_spans` + `_dedup_skill_bodies_in_store` REMOVED-or-dead (A4 via
  whole-turn machinery; skill-body eviction `evict_turns` REVERTED 248 — grep
  `end_skill` for NO `evict_turns` call).
- **Token Inspector ON DISK:** `token_inspector.py` panel + `context_inspector_data`;
  NO Qt sort engine (`grep -nE "setSortingEnabled|setSortRole|_NumItem|__lt__"
  token_inspector.py` → expect NONE; Python-side sort only); `_resort_only`/`self._data`
  cache; col-4 restore + `_restore_total`; `render_data`/`_prefetched` (301).
- **Phase D ON DISK (308-321):** `core/git_tools.py` (D3) + session_store re-export
  shims; `ui_qt/shared/threads.py` `_StoreScanThread` (D2a); `ui_qt/chat_replay_manager.py`
  `chat_history_to_js` PURE (D2b); `ui_qt/bridge.py` `_CompactionBridge` (D2c);
  `core/file_tree_state.py` pure math (D1a); FileTreeModel `self.checked` set +
  `modelLoaded.connect` restore, NO `singleShot(0/10)` settle in file_tree rename path
  or panel_base `_do_fs_refresh` (320/321 — grep `singleShot` in both → expect NONE on
  those paths); `_reapply_checks` REMOVED (320 — grep → expect NONE); SEL-TRACE/patch114
  trace lines stripped from `_do_fs_refresh` (320).
- **A.5 freezes (299-307) ON DISK:** `_StoreScanThread` + `_TokenCountThread`;
  `_run_finish_tail`/`_finish_*_scan`/`_finish_*_apply`; `_warm_tokenizer`;
  `scan_files(root=` in scanner; `_build_tree` in file_tree (the removeRows wipe is HERE,
  not load); `session_store.db` skip in panel_base `_on_fs_change` (NOT a blanket
  .dev_center skip — 304 reverted).
- skill folder homes (`*/SKILL.md`, no flat); `use_skill`/`end_skill` + shared
  `WRITE_TOOLS` gate; `skill_spans` + LIFO pairing; `script_paths` on `Skill`.
- `core/debug.py` registered channels (incl. `watchdog`) + `set_enabled`/`set_all_enabled`.
- the `## ACTIVE SKILL` injection in `ai_client`.
- **bounded-DOM: `folded_turn_dom_ids` (session_store) AND `window.pruneFoldedTurns`
  (chat_render.js) BOTH present** — the 235 lesson: the store half can exist while the
  JS half is missing and the guarded call silently no-ops.
- `load_active_context` skips `in_context=0` (the counter is correct; don't "fix" it);
  `include_hidden` flag is render-path-only (grep no non-render caller passes it).
- `tokens_folded` STILL absent (only `summary_tokens`) — §8-C3 is a real build.
- **A5 COMPLETE (patch329-333):** store_db base (329, store_* cycle killed);
  ContextManifestTool (330); context-cleanup SKILL.md (331); gated agent delete
  (332, §0.1 user-triggered) + allow-delete toggle (333). **[RESOLVED patch335/336] Token
  Inspector renders only Instructions (~6.2k) vs counter 48.9k — manifest HEALTHY
  (1765 turns/203 in_assembler), the PANEL isn't consuming it. FIX FIRST.**
  **STILL NOT on disk** (Phase B targets): the Copy feature; per-container stable IDs; the `hidden`→`dropped` rename.
- patch 236 leak-probe presence (decide keep/revert).
- HEAD branch durable (no orphaned shadow-only commits).



addendum on splitting files:
Good — 320/321 committed clean (112 deletions, the dead `_reapply_checks` plus traces). And the `_toggle_excludes` doubling explained: line 138 is a `pass` stub, 471 the real one — harmless, but that's why the old anchor found 2.

On the file sizes — honest answer, and it splits into two different situations.

**What Phase D actually targeted vs. what you expected.** Phase D was scoped as *God-Class decomposition* but the real goal in the V8/V9 text is narrower than "make every big file small." Read §3/§8-D: the goal was "decouple the God-Classes, isolate git, make replay testable, kill the FileTreeModel race." That's about **separating concerns that were tangled** — git logic mixed into the store, replay logic un-testable because it needed Qt, the bridge welded to the controller — not about line count for its own sake. By that measure it succeeded: agent_controller went 2407→2179, session_store 2483→2345, and 366 lines moved into 5 *focused* modules (git_tools, threads, chat_replay_manager, bridge, file_tree_state). The extractions that mattered for testability and failure-isolation happened.

But you're right that the headline numbers barely moved, and your instinct is correct: **2180 and 2345 are still too big, and the refactor stopped at the seams that were causing active pain rather than the ones causing slow maintenance pain.** Those are different problems. Phase D fixed the acute ones (the circular import, the untestable replay, the git/DB coupling). It did not fix the chronic one (a controller and a store that each do five jobs).

**Is it OK for maintenance?** Partly, and it depends on the file:

- **agent_controller.py (2180)** — this is the one that should keep shrinking. It's a controller doing event handling + token-counter orchestration + the `_on_finish` tail chain + inspector refresh + dedup wiring + web-channel registration. Phase D pulled the bridge and threads out, but the *event-handling* core and the *refresh orchestration* are still fused. That fusion is exactly what made the 290-298 freeze hard to find. It's not urgent now (freezes are gone), but every new panel adds a call site here. This is real debt.

- **session_store.py (2345)** — large but *more* defensible. It's append-only spine + chat + summaries + skill_spans + manifest + cleanup ops. A store being big isn't automatically a smell if the methods are cohesive (they all operate on one DB, one `seq` clock). The git extraction (D3) already removed the *one* concern that genuinely didn't belong. You could split it by stream (chat / compaction / skill / cleanup), and that'd help navigation, but it's lower-risk-lower-reward than the controller.

- **tool_registry.py (1456)** — this is probably *fine as-is*. A registry of tool classes is naturally long and naturally flat; splitting it mostly moves imports around without reducing coupling. Length here is volume, not complexity.

- **project_picker.py (1440)** — this one surprises me, because it's **not mentioned anywhere in the roadmap as a concern.** A 1440-line picker is a lot of UI for one job. It never came up in Phase D because Phase D was scoped to the controller/store/file-tree pillar. It may be carrying onboarding-wizard half-builds (§9 mentions "first-run onboarding wizard half exists via picker"). Worth a look, but it's untracked debt — not something the current roadmap claims to have addressed.

**My actual recommendation:** don't reflexively split all four. The lesson the project already learned (§6: "extract by writing a NEW file, not splicing the minefield") cuts both ways — splicing a working God-Class to chase a line count is high-churn and risks regressions, which is *exactly* why D4 was deferred. The same logic applies here.

What I'd do instead:

1. **Leave session_store, tool_registry, project_picker alone for now.** They're big but not actively hurting you. Splitting them is the high-churn/low-gain trap.

2. **Keep chipping at agent_controller specifically**, because it's the one where size correlates with real pain (the freeze hunt, every new panel touching it). But do it *opportunistically* — the next time you add a panel or touch the refresh path, extract that concern then, rather than a dedicated "shrink the controller" session that risks the whole pillar.

3. **The roadmap should say this honestly.** Right now V9 says "Phase D COMPLETE — God-Classes decoupled." That overclaims. The accurate statement: "structural coupling resolved (git isolated, replay testable, race killed); raw line-count reduction was a non-goal and the controller/store remain large by design — further splitting is opportunistic, not a phase." That keeps the next session from either (a) believing the files are small when they aren't, or (b) launching a risky full-split thinking the roadmap demands it.

So: not insane that they're big, but the roadmap wording is too triumphant about it. Want me to write the merge patch that softens the Phase-D done-claim and adds project_picker to §9 as untracked debt? That's a one-anchor edit to the V9 artifact — and this time I'll dry-run-confirm the anchors against the file before writing anything.

<!-- merge_v9_checkout_327_328 -->

<!-- merge_v9_checkout_329_333 -->


<!-- merge_v9_checkout_334_337 -->
### Checkout 334-337 (2026-06-08) — Token Inspector render bug RESOLVED
- **FIXED (335/336):** inspector showed only Instructions (~6.2k). ROOT = the
  329/326 extraction class: `context_manifest` (store_cleanup) never imported
  `_message_from_row`/`_summary_message_from_row`; `loaded_files_in_context`
  (store_files) never imported `_current_seq_value`. NameErrors swallowed by bare
  except -> tokens=0 / empty Files panel. Lazy-imported at call site (no cycle).
  chat_tok 0->35234, summary_tok 0->16235, files panel populates.
- **GUARD (337):** §11 reconcile now INVOKES + asserts the invariant (not just
  imports) in session_start.sh VERIFY. Import-resolution != call-resolution.
- **[RESOLVED patch338] preset-deselect checked-set bug.** Deselecting a preset cleared
  the explorer GLYPH but NOT `FileTreeModel.self.checked` (D1b source of truth, 313-
  319). export.txt / copy / duplicate read the stale set. INVERSE of the 315-319
  paint asymmetry (there: source set, glyph blank; here: glyph clear, source set).
  file_tree.py / panel_base.py — RISKY, OWN RUNWAY, do NOT tail-splice (the D1b
  "RISKY" flag stands). Probe `set_selected_by_paths` vs the preset-deselect path
  for the skipped checked-set write before cutting. FIX: root was shared/context.py
  `_apply_selection` (NOT file_tree.py) — checkstate mutated under `_is_updating` (no
  _sync_checked) + the patch110 proxy repaint is checked-only, so unchecks never hit
  model.checked. Authoritative rebuild of model.checked from real checkstate before
  the emit (3rd D1b writer).
- **OWED (not blocking):** live delta-0 unverified (57k computed vs 48.9k counter —
  in_ctx=2 stub / summary accounting; eyeball Workshop). session_start.sh `>>`
  footer text stale (store_db + A5 both done).


<!-- merge_v9_checkout_338 -->
### Checkout 338 (2026-06-08) — preset-deselect checked-set bug RESOLVED
- **FIXED (338):** deselecting a preset cleared the glyph but not
  `FileTreeModel.checked` -> export/copy/duplicate read the stale set. ROOT was
  shared/context.py `_apply_selection` (NOT file_tree.py as the frontier guessed):
  preset deselect routes favorites -> main_window_presets -> `ctx.clear_selection()`
  -> `_apply_selection([], "replace")`, which mutates checkstate under `_is_updating`
  (on_item_changed early-returns, `_sync_checked` never fires) while the patch110
  proxy repaint is CHECKED-ONLY -> unchecks never reach model.checked. Fix =
  authoritative source-walk rebuild of model.checked before the emit. 3rd D1b writer.
- **FRONTIER NOW: B1 snapshots** (the recovery net to safely test cleanup/delete).
  NEW PANEL — resolve session-id reuse + working-tree policy FIRST (agreed: discuss
  before build).
- **ROADMAP RESTRUCTURE OWED (do at THIS phase boundary, before B-build):** V9 is
  ~1000 lines. Plan: (a) move section 3 built-architecture -> `ARCHITECTURE_V10.md`
  companion (reference-only, grepped not read; leave one-line pillar pointers in V9);
  (b) hard-prune section 9 (most loose ends done/cosmetic-forever or belong in the
  `tasks` table, not roadmap prose); (c) collapse the stacked `merge_v9_checkout_*`
  blocks into the section 4 ledger (they accumulate by design, fold in at compress).
  Target: ~400-500 line core (constitution + lessons + invariants + frontier) +
  architecture companion. Section 0: compress at phase boundary ONLY — now.
- **OWED (not blocking):** live delta-0 unverified (57k computed vs 48.9k counter).
  session_start.sh `>>` footer text stale.
