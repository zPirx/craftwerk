# Context Management — Concept Reference

> **What:** How Dev-Center treats the LLM context window as curated short-term
> memory — an append-only event log where every reduction is a reversible,
> inspectable overlay, plus the one sanctioned user-deletion carve-out.
> **Roadmap home:** V8 §0, §0.1, §0.5, §2.2, §2.6, §8-Phase-A.
> **Code anchors:** `core/session_store.py` (`context_manifest`,
> `load_active_context`, `set_turn_status_range`, `folded_turn_dom_ids`);
> `core/compaction.py` (`estimate_tokens`, `compute_context_tokens`,
> `find_cut_point`).
> **Patches:** 35–99 (compaction), 100–108 (eviction+knowledge), 173 (reread
> supersession), 218–224 (hide/drop), 234/235 (bounded DOM), 237/237b (the manifest
> keystone).
> **Status:** manifest BUILT (237/237b, reconciled delta 0). Token Inspector,
> cleanup ops (drop/collect/delete), skill-body dedup, cleanup skill — NOT yet built
> (§8-A2…A5).

---

## 1. ONE-PARAGRAPH ESSENCE

Knowledge is linked long-term memory; context is curated short-term memory; both are
shaped over sessions by the user **and** the agent. The context window is not
ephemeral scratch — it is an **append-only event log**. Every reduction the *system*
performs (fold, evict, dedup, compact, roll-up) is an **appended flag the assembler
honors**, never a mutation or deletion: nothing is ever lost, and any reduction is
reversible by flipping a flag. The single exception is **user-initiated deletion**
(§6.2): a human may deliberately destroy their own rows, an explicit sanctioned act.
The `context_manifest()` is the one cheap, shared inventory of every context item and
its metadata; the Token Inspector is its visible UI face and the **proof** of the
model — a competitor whose context isn't structured this way cannot show "here is
every token, and you can reclaim any of it losslessly."

---

## 2. THE MENTAL MODEL

### 2.1 Two memories
- **Long-term (knowledge):** `kb_notes` / `documents` — durable findings about file
  *content*, the L3 project digest, supersession chains. Survives every session.
- **Short-term (context):** the assembled `[system][KB index][summaries][raw recent]`
  prompt — bounded, reconstructed each turn, every reduction a reversible overlay.
- **Both are curatable by both parties** (user and agent). The agent already shapes
  knowledge (`save_finding`, supersede a note); the cleanup feature gives both the
  same deliberate power over short-term context.

### 2.2 The two orthogonal axes (the load-bearing distinction)
A turn carries **two independent flags that never interfere**:

- **`in_context`** — the **COMPACTION axis** (the *system* manages it, for bytes):
  - `1` = **active** — full text, in context.
  - `0` = **folded** — rolled into a summary; the raw turn is dropped from context,
    the summary carries its content over a *range*.
  - `2` = **evicted** — the turn stays present positionally, but its body is swapped
    for a short stub (`evict_stub`); reclaims bytes while preserving the
    assistant↔tool_result pairing the API needs.
- **`status`** — the **USER axis** (the *user* manages it):
  - `'active'` = normal.
  - `'dropped'` = the user hid this turn. *(On-disk today the literal is `'hidden'`;
    renaming to `'dropped'` is the §8-Phase-B3 naming-debt sweep. This doc uses the
    intended word "dropped" throughout.)*

**Why orthogonal matters:** a turn can be **both dropped AND folded** — two flags,
each independently recoverable. The assembler applies them as two separate filters
(skip `status != 'active'`; skip `in_context=0` unpinned). Dropping is a user view/LLM
decision; folding/eviction is system byte-management. They never special-case each
other. (Compaction already skips dropped turns, so a dropped turn is never folded —
no special case, fully recoverable.)

### 2.3 Fold vs evict (the "two unload lifetimes")
- **Fold** = bulk *range* compression: "summarize this stretch." One level-1 summary
  replaces many raw turns; the turns go `in_context=0`.
- **Evict** = surgical *single-message* byte-reclaim: "keep this message present but
  gut its body." Body → stub; `in_context=2`.
- Don't conflate them: a gentle user fold and an agent evict+stub are different
  lifetimes (V8 §6).

### 2.4 The three removal LEVELS (ascending intent — §2.6 of the roadmap)
- **L1 — drop** (`status='dropped'`): greyed in place, one-click recoverable. The
  agent can do this.
- **L2 — collect**: gather scattered dropped stubs into one collapsed container
  (the mirror of L2 *summary* roll-up); recoverable. *Blocked on per-container stable
  IDs, §8-Phase-B2.*
- **L3 — delete**: hard `DELETE` + `VACUUM` — unrecoverable, eligibility-gated
  (§6.2). UI-only at first (too sharp for autonomous agent use).
- There is **no time-based trash bin** — L1/L2 *are* the recoverable buffers; L3 is
  immediate-and-permanent by design.

---

## 3. DATA SHAPE

### 3.1 The `context_manifest(session_id)` contract
Returns a flat `list[dict]`, **two item kinds**, tagged by `kind`. Pure read, NEVER
raises (every row guarded; on any failure returns what it assembled). Items are
**turns first, then summaries** (each carries `seq`; consumers sort/group themselves).

### 3.2 Turn item (`kind == 'turn'`)
| field | type | meaning |
|---|---|---|
| `kind` | str | `'turn'` |
| `seq` | int | spine clock position (from `events.seq`) |
| `event_id` | str | PK; matches a `.msg` `data-turn-id` in the DOM |
| `role` | str | user / assistant / tool_result / … |
| `agent_mode` | None | reserved; monochrome until Phase-F chat/tutorial mode |
| `status` | str | user axis: `'active'` / `'dropped'`(disk: `'hidden'`) |
| `in_context` | int | compaction axis: `1` active / `0` folded / `2` evicted |
| `pinned` | int | `1` = forced into context regardless of fold/evict |
| `in_assembler` | bool | **does `load_active_context` COUNT this item** — the reconcile guarantee (§4.3) |
| `tokens` | int | tokens **actually in context** — the stub count when evicted |
| `full_tokens` | int | full-body cost (the **restore cost**; added 237b) |
| `preview` | str | first ~60 chars of content |
| `skill_span` | str\|None | owning skill name (LIFO-paired `skill_start`/`skill_end`) |
| `is_duplicate_of` | int\|None | seq of the **lowest-seq identical body** (exact) |
| `tool_call_id` | str\|None | from `tool_calls_json`; matches a tool container `#id` |
| `staleness_score` | float | soft RANK heuristic in `[0,1]` — **never a delete trigger** |

### 3.3 Summary item (`kind == 'summary'`)
| field | type | meaning |
|---|---|---|
| `kind` | str | `'summary'` |
| `seq`, `event_id` | | as above |
| `level` | int | 1 (segment) / 2 (roll-up) / (3 = KB-homed digest, separate) |
| `covers_from_seq`, `covers_to_seq` | int | the raw range this summary replaces |
| `in_context` | int | `1` active / `0` folded-out (54b checkbox) |
| `in_assembler` | bool | `in_context != 0` |
| `tokens` | int | the summary's own token cost |
| `preview` | str | first ~60 chars of body |
| `turns_folded` | int | how many raw turns it covers |
| `original_tokens` | int | summed `tokens` of those covered turns |
| `compression_ratio` | float\|None | `summary_tokens / original_tokens` |
| `folded_duplicates` | int | how many covered turns were exact duplicates |

### 3.4 Backing schema (the rows the manifest reads)
- `chat_turns(event_id PK, role, content, thinking, tool_calls_json, details,
  status DEFAULT 'active', pinned, token_count, in_context DEFAULT 1, evict_stub)`
  — **NOTE: no `session_id` column**; scope via the `events` join.
- `summaries(event_id PK, stream, level, covers_from_seq, covers_to_seq, body,
  supersedes_json, in_context DEFAULT 1)`.
- `events(id PK, ts, seq UNIQUE, stream, type, session_id)` — the spine; `seq` and
  `session_id` live HERE.
- `skill_spans(event_id PK, name, write_authority, relative_path)`.

---

## 4. THE ALGORITHM

### 4.1 Token counting — ONE algorithm, no second
`chat_turns.token_count` is **NULL for every row on disk** (the column exists but was
never populated; persisted exact counts were intended for a compaction layer that
doesn't fill them). Therefore the manifest **computes tokens live** via
`compaction.estimate_tokens(msg)` over the **same `AgentMessage`** the assembler
builds with `_message_from_row(...)`. This is the §6 "one source of truth = one
ALGORITHM, not one call site" rule: the manifest must never invent a second token
count. `estimate_tokens` prefers the calibrated `tokenizer.get_counter("qwen3")` and
falls back to a `len//4` heuristic; it never raises.

> **Import note:** `session_store` ↔ `compaction` is a known circular pair. The
> manifest imports `estimate_tokens` **lazily inside the function**, matching the
> existing pattern at `session_store.py` lines ~1121/1149.

### 4.2 Per-turn token rule (the 237b fix)
- Active/folded turn: `tokens = full_tokens = estimate_tokens(message-from-content)`.
- **Evicted turn** (`in_context == 2` and not pinned): `tokens = estimate_tokens(
  message-from-EVICT_STUB)`, `full_tokens = estimate_tokens(message-from-content)`.
  This **mirrors `load_active_context`**, which emits the stub for evicted turns.
  Counting the full body here was the original A1 bug (§5.2 of this doc; the 2008-token
  drift the reconcile caught).

### 4.3 `in_assembler` — the reconcile guarantee
`in_assembler` answers "would `load_active_context` *count* this item toward
context?" For a turn: `status == 'active'` AND **not** (`in_context == 0` and not
pinned). For a summary: `in_context != 0`. Summing `tokens` over `in_assembler` items
**must equal** the assembler's own token total (and the chat counter). Verified at
delta 0 (§9.1). If this ever drifts, the Token Inspector would show a total that
disagrees with the chat counter — the precise §6 failure the design forbids.

### 4.4 Dedup — ALGORITHM (exact, deterministic)
For each turn, key = `(len(content), sha1(content))`. The first (lowest-seq) body
with a key registers as the origin; any later body with the same key gets
`is_duplicate_of = origin_seq`. This is **exact**, not fuzzy — the agent can act on
it directly (drop a duplicate by seq) without loading bodies. On disk this flags 368
duplicate turns, of which the ~32 onboard-preflight skill bodies (patch 235) are a
subset. **Never make the LLM eyeball what the hash decides** (§2.6).

### 4.5 Staleness — HEURISTIC (soft rank, never a trigger)
`staleness_score = min(1.0, 0.4·age_fraction + 0.4·is_exact_duplicate + 0.2·folded)`,
where `age_fraction = 1 − seq/max_seq`. It **RANKS candidates** for user/agent
*confirmation* only. It is explicitly **not** a delete trigger — a delete decision is
a transient verdict, never automated off this score. *(Known omission: does not yet
weight `in_context==2`; see §7.1.)*

### 4.6 Skill-span attribution
The manifest walks `skill_start`/`skill_end` events in seq order, pairs them **LIFO**,
and tags any turn whose seq falls inside a span with that span's `name`. Recomputed
per call from the spine — never stored.

---

## 5. SEMANTICS & EDGE CASES

### 5.1 What "evicted" really stores, and the file-read asymmetry
"Evict the file" is the canonical case: the agent reads a big file, extracts what it
needs (often via `save_finding`), and evicts the bulky body. Two honestly-different
eviction kinds hide under one `in_context=2`:
- **Reconstructible (file reads):** the DB body is **redundant with the disk file**.
  The disk is the backup; the only thing worth persisting is provenance (path +
  fs-SHA-at-read + any finding pointer).
- **Irreplaceable (non-file tool output, reasoning):** the DB body is the **only**
  record. It must persist.

This is why "keep the body in the DB?" has no single answer: *must*, for irreplaceable
output; *needn't*, for file reads.

### 5.2 "Body leaves" means the DB ROW, never the disk file
Precise language (a past ambiguity worth pinning): L3 `delete_turns` does `DELETE` +
`VACUUM` on the **`chat_turns` row** — it removes the *recorded* text from
`session_store.db`. Your **project file on disk is never touched** by any context
operation. "Where bodies leave" = the recorded body leaves the database.

### 5.3 The agent does not rehydrate evicted bodies on the hot path
Re-reads go through the `[REREAD]` supersession path (patch 173): a fresh read is
appended and supersedes the prior one; the agent reads **from disk via the tool**, not
from the DB-held evicted body. Restoring an evicted turn (un-evict) is the deliberate,
rare A3 `pinned`-restore path. So a DB-held evicted body is a **dormant record**, not
a working copy — which is exactly why an evicted *file read* is dead weight on disk and
a prime L3 candidate.

### 5.4 An evicted turn is cheap in context but not free on disk
On the **token axis** an evicted turn already costs only its stub (~tens of tokens), so
dropping/deleting it reclaims almost nothing *in context*. On the **disk axis** its
`full_tokens`-worth of body may still sit in the row. The two cleanup targets (§8.2)
are distinct: flag-flips don't shrink the DB.

### 5.5 Rating evicted CONTENT requires the deep mode
In cheap cleanup mode the agent sees only the stub + metadata — it **cannot judge the
content**, only the metadata. Re-rating evicted content **requires** the deep/evaluate
mode (§8-A5): deliberately load the body into a scratch evaluation, judge, then
keep/drop. An agent rating content it can't see would be the §6 "eyeball what the hash
decides" anti-pattern.

### 5.6 Known-benign compaction diagnostics (do NOT "fix")
`coverage_diagnostics()` logs OVERLAP/GAP/ACCRETION. Benign and intentional: a GAP
after a manual keep-tail fold; ACCRETION until an L2 roll-up runs; an OVERLAP from a
non-contiguous L2's unioned range. Do not "repair" these by re-summarizing.

---

## 6. DESIGN DECISIONS & RATIONALE

### 6.1 Append-only for SYSTEM reduction (constitution — never superseded)
Every system-initiated reduction is an appended flag the assembler honors —
hide→`status='dropped'`, compact→summary over a range, evict→`in_context=2`+stub,
roll-up→L2 supersedes L1s, restore→re-point to an earlier seq. Over-fold, the
coverage-map bug, eviction, and L2 roll-up all lost **zero** data. **If a SYSTEM
feature seems to need mutation or deletion, it is designed wrong.** The failure mode
this guards against is the *system* losing data behind the user's back.

### 6.2 The deletion carve-out (the ONE sanctioned exception)
Append-only governs CONTEXT, where reversibility is the value. It does **not** forbid
a USER from deliberately destroying their own data. L3 `delete_turns` MAY genuinely
remove rows — explicit, intentional, user-owned. This is a sanctioned exception, not a
violation. **Eligibility (the spine's one hard constraint):** hard-delete removes a
**whole turn** as a unit, and **only** a `seq` not referenced by a surviving pointer
(a standing summary's `supersedes_json`, an `fs_commit.chat_seq`, a snapshot). Never
half a turn; never a referenced seq. A deliberate "this was loaded just for testing /
throwaway" intent is a clean direct-to-L3 delete — the carve-out working as designed.
**Rejected alternative:** a time-based trash bin / soft-delete tier. Rejected because
L1/L2 already *are* the recoverable buffers; L3's value is being immediate-and-permanent.

### 6.3 SSD honesty
Row `DELETE` + `VACUUM` shrinks the DB and clears bloat — that is its real job and it
works. It does **not** guarantee physical erasure on SSDs (wear-levelling remaps
blocks). True secret-scrubbing is encrypt-at-rest, a separate future feature. **Do not
market delete as secure-erase.**

### 6.4 Findings, not verdicts (why eviction carries no rating)
**KB stores FINDINGS (facts about file CONTENT), never VERDICTS (task-fitness). The
CAR rating is transient session state, never persisted** (roadmap §2.2). Consequently
a **persisted rating on an eviction would breach this settled decision.** The legal
alternative, if anything is added, is a **provenance breadcrumb** (path / fs-SHA /
finding-pointer / a one-line "why evicted") — provenance is content/history, not a
fitness verdict. Judgment stays transient and is recomputed by the manifest from
durable facts. **Rejected alternative:** a persisted CAR/quality score on the eviction
container — rejected as a §2.2 breach.

### 6.5 Dedup = algorithm, staleness = heuristic (never mix them)
Identical content (length+hash) is a deterministic duplicate the manifest pre-flags;
the agent acts on it directly. "Probably stale/low-value" is a soft score that ranks
candidates for confirmation. The manifest carries both; they never substitute for each
other. **Rejected alternative:** letting an LLM judge exact duplication — rejected
because a hash decides it deterministically and cheaply.

### 6.6 Two cleanup MODES
- **Cheap:** the agent reasons over the manifest (metadata only), drops obvious
  duplicates by seq, never loads bodies — routine.
- **Deep / evaluate:** the agent deliberately loads dropped/evicted content into a
  scratch evaluation, judges, then drops/keeps — opt-in, for delicate/valuable context
  (e.g. reviewing a colleague's session without restoring it all). **The
  differentiator mode.**

### 6.7 One manifest, many faces (the keystone rule)
`context_manifest()` is the single cheap inventory **both** the Token Inspector (UI)
and the cleanup skill (agent) consume — built ONCE, before either consumer (§6
one-algorithm; precedent `list_summaries`). It is intended to be the **same**
parameterized manifest the semantic-compaction cut-point selection needs
(roadmap §8-C5 — reconcile `compaction.build_manifest(kind=…)` with this; likely one
function), and the source the L3 digest / session metrics aggregate (§8.3). One
manifest, four downstream consumers. **Rejected alternative:** a separate listing per
consumer — rejected because two algorithms for one quantity always drift (§6).

---

## 7. OPEN QUESTIONS (deferred — with where they resolve)

### 7.1 Staleness does not weight eviction — resolve in A5
An evicted turn is one the system already judged low-value; arguably a **stronger**
stale / disk-cleanup candidate than an active turn of the same age. Candidate tweak:
add an `in_context==2` nudge to §4.5. Defer to the A5 cleanup-skill design rather than
hot-fix.

### 7.2 Eviction provenance link — resolve in B5 (L3 digest)
Should the evicted turn record an explicit **finding-pointer** so the L3 digest can
traverse "evicted body → its finding" without re-deriving? Leaning yes; §6.4-legal
(provenance, not verdict). Decide when B5/L3 is designed.

### 7.3 Two-eviction-kinds optimization — record, don't build
Distinguishing reconstructible (file-read) from irreplaceable (output) evictions
(§5.1) could let file-read evictions be ranked as prime L3 candidates automatically.
It's an optimization, not the actionable rule. The actionable rule is simpler:
**evict for context, delete for DB, note the why; agent/user may choose delete
directly when intent is throwaway.**

### 7.4 Naming debt — `hidden` → `dropped`
The B1 work used "hidden" in JS/SQL/notes; the roadmap locks the word as "dropped"
(§2.6). Sweep is §8-Phase-B3.

---

## 8. INTERACTIONS

### 8.1 With the assembler (`load_active_context`)
The manifest **must mirror** the assembler's view of what's in context (§4.3). The
assembler is the source of truth for the chat token counter; the manifest reports the
same quantity itemized. They share `_message_from_row` and `estimate_tokens`.

### 8.2 Three cleanup TARGETS, one manifest
Distinct operations over shared candidates: **context flags** (reclaim tokens) ·
**DB delete+VACUUM** (reclaim disk) · **KB supersession** (reduce knowledge noise).
Today flag-flips do NOT shrink the DB — disk cleanup is its own L3 op.

### 8.3 With the L3 digest & session metrics (B5)
Session/project metrics (files read, evicted count, findings, duplicate mass, tokens
reclaimed) are **manifest aggregations** — they need **zero** new per-eviction
storage. The L3 digest consumes the manifest the same way the Inspector and cleanup
skill do. (Trap: the L3 digest is a FINDING about the PROJECT, never a transcript
digest.)

### 8.4 With the bounded-DOM invariant (234/235)
Compaction is a CONTEXT op, not a DOM op. After a fold, the DOM must hold no
`in_context=0` node (`folded_turn_dom_ids` + `window.pruneFoldedTurns`, store-resolved
blacklist). The manifest reports `in_context`/`tool_call_id` consistently with that
removal path.

### 8.5 With skills
Skill bodies are re-injected by `use_skill` with **no supersession** today (unlike file
reads' `[REREAD]`), so identical bodies accumulate (~98k tokens observed). The
skill-body dedup fix (§8-A4) supersedes the prior identical body on re-injection,
reusing the manifest's exact-dup hash signal.

---

## 9. VERIFICATION (runnable; from the project root, `PYTHONPATH=src`)

### 9.1 The reconcile invariant (must be delta 0)
```
PYTHONPATH=src python3 -c "
from dev_center.core.session_store import load_active_context, context_manifest
from dev_center.core.compaction import estimate_tokens
direct = sum(estimate_tokens(m) for m in load_active_context('qt_session'))
man = sum(i['tokens'] for i in context_manifest('qt_session') if i['in_assembler'])
print('direct:', direct, 'manifest:', man, 'delta:', man - direct)"
```
Expect `delta: 0`. Nonzero → the manifest is counting something the assembler skips
(historically: evicted turns counted at full body — the 237b fix).

### 9.2 Dedup sanity (origins resolve to one lowest-seq each)
```
PYTHONPATH=src python3 -c "
from dev_center.core.session_store import context_manifest
from collections import Counter
m = context_manifest('qt_session')
o = Counter(i['is_duplicate_of'] for i in m if i.get('is_duplicate_of') is not None)
print('top dup-origin seqs:'); [print(' ', s, '->', n) for s, n in o.most_common(5)]"
```

### 9.3 Shape spot-check
```
PYTHONPATH=src python3 -c "
from dev_center.core.session_store import context_manifest
m = context_manifest('qt_session')
print(len(m), 'items'); print('turns:', sum(1 for i in m if i['kind']=='turn'),
'summaries:', sum(1 for i in m if i['kind']=='summary'));
print('evicted:', sum(1 for i in m if i.get('in_context')==2))"
```

---

## 10. GLOSSARY / POINTERS

- **assembler** — `load_active_context(session_id)`; rebuilds the live prompt.
- **fold** — `in_context=0`; raw turn replaced by a summary over a range.
- **evict** — `in_context=2`; body → `evict_stub`, turn stays positionally.
- **drop** — `status='dropped'` (disk: `'hidden'`); user-axis hide, recoverable.
- **L1/L2/L3** — drop / collect / delete (ascending intent).
- **in_assembler** — manifest flag: would the assembler count this item.
- **finding** — durable KB fact about file CONTENT (`save_finding`); not a verdict.
- **CAR rating** — transient task-fitness verdict; never persisted.
- **Roadmap §refs:** §0 (append-only), §0.1 (carve-out), §0.5 (memory model),
  §2.2 (settled compaction/KB), §2.6 (curation constitution), §8-Phase-A (build),
  §8-C5 (manifest unification).
- **Patch refs:** 35–99 compaction · 99 segmented · 100–108 eviction+knowledge ·
  145–148 L2 roll-up · 173 reread supersession · 218–224 hide/drop · 234/235
  bounded DOM · 237/237b manifest keystone.
