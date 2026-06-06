# Append-Only Spine — Concept Reference

> **What:** The single persistence foundation of Dev-Center: one SQLite event log
> with a monotonic `seq` clock across three streams, where every system-initiated
> reduction is an *appended flag the assembler honors* — never a row mutation or
> deletion. The one sanctioned exception is deliberate user deletion.
> **Roadmap home:** V8 §0 (the one principle), §0.1 (deletion carve-out), §1 (three
> streams), §5 (schema), §7 (invariants); read_first §7.
> **Code anchors:** `core/session_store.py` — `events` table @84, `seq_counter` @77,
> `_next_seq` @286, `append_event` @292, `connect`/`user_version` 30 @235/245;
> `fs_commits` @108, `ensure_repo` @380, `shadow_branch_name` @406, `commit_edit`
> @471; `snapshots` @166; `load_active_context` (the assembler) @925; the load-bearing
> design-principle docstring @13.
> **Patches:** 27–29b (schema + spine + chat persistence), 28/134/134b
> (commit-on-edit repair), 99 (segmented summaries), 100 (eviction), 145–148 (L2
> roll-up), 218–224 (user-drop axis).
> **Status:** spine + chat + fs streams BUILT; schema `user_version` 30. Git fns
> still LIVE IN `session_store.py` (extraction to `core/git_tools.py` is unbuilt,
> §8-D3). User-deletion carve-out is CONSTITUTIONAL but `delete_turns` is NOT yet on
> disk (Phase-A).

---

## 1. ONE-PARAGRAPH ESSENCE

There is one database (`.dev_center/session_store.db`) built around an **event
spine**: every recorded thing is an `events` row, and a single monotonic `seq` counter
gives one clock across three streams (`fs` / `chat` / `session`), so the unified
timeline is just `SELECT ... FROM events ORDER BY seq`. The log is **append-only**:
features that *look* destructive — hide a message, compact context, supersede a wrong
knowledge note, evict bytes, restore a snapshot — are implemented as **appended
state-change events + flags that assembly and queries respect**, never as row mutation
or deletion. Over-fold, the coverage-map bug, eviction, and L2 roll-up all lost ZERO
data; every one recovers by flipping a flag. The single sanctioned exception is
**user-initiated deletion** (§6.2): a human deliberately destroying their own rows is
not the failure mode §0 guards against (which is the *system* losing data behind the
user's back).

---

## 2. THE MENTAL MODEL

### 2.1 One spine, one clock, three streams
`events(id, ts, seq, stream, type, session_id)` is the spine (@84). Detail tables
reference it by `event_id`. The `seq_counter` (@77, single row id=0) issues a
monotonic value via `_next_seq` (@286: `UPDATE … value+1` then read, **in the same
txn** as the event insert). Three streams share that clock, distinguished by
`events.stream`:

| stream | records | source of truth | undo |
|---|---|---|---|
| `fs` | file changes | git (shadow branch); `fs_commits` = SHA↔spine index | git checkout/revert |
| `chat` | turns | `chat_turns`, append-only, linear | drop / fold / evict / (L3) delete |
| `session` | snapshots, pending diffs/tasks, presets, KB notes, skill spans | side tables + spine event types | restore a labeled instant |

The unified activity timeline is one ordered select; "revert code only" vs "restore
everything" is always an explicit UI choice, never one button.

### 2.2 Overlays change what is ACTIVE; assembly respects active state
The spine is append-only; what changes is **which rows are currently active**, encoded
as flags the assembler honors. The pattern is uniform:
- hide/drop a message → `status='dropped'`
- compact → a summary over a seq range; raw turns `in_context=0`
- evict bytes → `in_context=2` + a stub
- roll up → a level-2 summary supersedes level-1s
- fix a KB note → a new note supersedes the old (`status='superseded'`, `supersedes=`)
- restore a snapshot → re-point to an earlier `seq`
Every one is an append. **If a SYSTEM feature seems to need mutation or deletion, it
is designed wrong.**

### 2.3 The assembler is the reader that honors the flags
`load_active_context` (@925) is the one function that rebuilds the live conversation
from the spine, honoring the flag columns: skip `status != 'active'` (user axis), skip
`in_context=0` unless `pinned` (folded), emit the stub for `in_context=2` (evicted),
and place summaries at their covered position. The flags are inert data; the assembler
is what gives them meaning.

---

## 3. DATA SHAPE

### 3.1 The spine (`events`, @84)
`id PK · ts · seq INTEGER UNIQUE · stream ('fs'|'chat'|'session') · type ·
session_id`. `type` includes `skill_start`/`skill_end` on the session stream (no new
spine table — skills are bracketed event pairs).

### 3.2 The seq counter (`seq_counter`, @77)
Single row `(id=0, value)`. `_next_seq(conn)` (@286) increments and reads inside the
caller's txn. `seq` is **stable forever** once issued (append-only) — which is why a
snapshot is just a pointer to a `seq`.

### 3.3 The flag columns the assembler honors
- `chat_turns`: `status DEFAULT 'active'` (user axis: active|dropped) · `pinned
  DEFAULT 0` (force raw into context) · `in_context DEFAULT 1` (compaction axis:
  1 active / 0 folded / 2 evicted, added by migration @265) · `evict_stub` (@270).
- `summaries`: `level` · `covers_from_seq`/`covers_to_seq` · `supersedes_json` (@144;
  the L2-supersedes-L1 substrate) · `in_context DEFAULT 1` (@276).
- `kb_notes`: `status` (active|superseded) · `supersedes` (the supersession chain).

### 3.4 fs↔git index (`fs_commits`, @108)
`event_id · sha · branch · file_path · original · patch · tool · reverted ·
chat_seq` (@117: the seq of the chat turn that caused the edit). The bridge between
the `fs` stream and git.

### 3.5 Snapshots = pointers (`snapshots`, @166)
`chat_until_seq` (@170) + `fs_sha` (@171, the git checkout target on restore). A
snapshot copies nothing; it records an instant to re-point to.

---

## 4. THE ALGORITHM

### 4.1 Append an event (`append_event`, @292)
Allocate `seq` via `_next_seq` in the same txn, insert the `events` row, write any
detail row in that same txn (e.g. `record_skill_start` for a skill span,
`fs_commits` for an edit). Atomicity of "spine row + detail row" is why a span or a
commit can never half-exist.

### 4.2 fs stream — commit-on-edit onto a shadow branch
`ensure_repo` (@380) lays git groundwork (init, ignore `.dev_center/`); 
`ensure_shadow_branch` (@410) creates `dev-center/session-<id>` (@406) **without
checking out**; `commit_edit` (@471) commits a just-written file onto that branch and
records the SHA on its `fs_commits` row (best-effort, returns SHA or None). The
commit-on-edit path was silently dead once (empty `fs_commits`, no branch) and was
repaired in three layers — bootstrap, `_store` scope, unconditional git identity
(patch 134/134b). Spot-check each session that edits land SHAs (§9.3).

### 4.3 chat stream — append-only, linear
Turns persist by uuid, append-only (`store_new_turns` only appends turns whose id
isn't already stored). No chat branching — linear-with-checkpoints. The assembler
reconstructs the bounded `[summary][recent raw]` shape per turn.

### 4.4 session stream — overlays + restore
Snapshots, KB notes, skill spans, summaries ride here. Restore = re-point (checkout
the `fs_sha`, reload, truncate the chat view to `chat_until_seq`) — an append of a
restore intent, not a rewind of the log.

---

## 5. SEMANTICS & EDGE CASES

### 5.1 Every recovery is a flag flip
Over-fold, the coverage-map bug, eviction, and L2 roll-up all lost ZERO data because
each is reversible: un-fold (`in_context=1`), un-evict (restore body / pin), un-drop
(`status='active'`), undo-rollup (flip the L1s back, fold the L2 out). The recovery is
always "flip the flag the assembler reads," never "find the deleted data."

### 5.2 A skill span is a bracketed pair, not a row
`skill_start`/`skill_end` are event TYPES; the active-skill prompt line is recomputed
from the spine, never stored (see skill-system §5.3). The spine carries the span; no
mutation, no new spine table.

### 5.3 Git failure is isolable from DB failure — but not yet separated in code
A git failure (commit_edit returns None) does not corrupt the DB txn — they're
best-effort-decoupled at runtime. But the git functions still LIVE IN
`session_store.py` (@380–496); roadmap §8-D3 wants them extracted to
`core/git_tools.py` so a git failure is structurally isolable from a DB-transaction
failure. Not done — note it before reasoning about failure modes.

### 5.4 The assembler can lie; the spine doesn't
A derived view (in-memory list, assembled context, DOM) can disagree with the rows.
The raw spine wins (engineering-lessons §2.2). This is why the store — not the
in-memory message list — is the source of truth for the counter, the context-files
table, and the render.

---

## 6. DESIGN DECISIONS & RATIONALE

### 6.1 Append-only for ALL system reduction (THE constitution — never superseded)
**Decision:** every system-initiated reduction is an appended flag the assembler
honors. **Rejected:** mutating or deleting rows for system features. **Why:** the
failure mode is the *system* silently losing the user's data; reversibility is the
entire value of structuring context this way (it's the differentiator — context as
curated, inspectable, undoable memory). If a system feature seems to need mutation, it
is designed wrong.

### 6.2 The deletion carve-out (the ONE sanctioned exception, V8 §0.1)
**Decision:** a USER may deliberately destroy their own rows (L3 `delete_turns`: hard
`DELETE` + `VACUUM`). **Why it's not a violation:** §0 guards against the *system*
losing data behind the user's back — a human choosing to erase is the opposite.
**Eligibility (the spine's one hard constraint):** delete a WHOLE turn only, and ONLY
a `seq` not referenced by a surviving pointer (a summary's `supersedes_json`, an
`fs_commit.chat_seq`, a snapshot). Never half a turn; never a referenced seq.
**Status:** constitutional, but `delete_turns` is NOT yet on disk (Phase-A). **SSD
honesty:** `DELETE`+`VACUUM` shrinks the DB but does not guarantee physical erasure
(wear-levelling); encrypt-at-rest is the separate future feature — do not market
delete as secure-erase. (Full treatment in context-management §6.2–6.3.)

### 6.3 One clock, three streams (not three logs)
**Decision:** one `seq_counter`, one `events` spine, `stream` distinguishes. **Rejected:**
separate per-stream logs/clocks. **Why:** the unified timeline is then a single ordered
select; cross-stream ordering ("this edit happened during that turn") is free via the
shared clock (`fs_commits.chat_seq`).

### 6.4 Snapshots are pointers, not copies
**Decision:** a snapshot stores `chat_until_seq` + `fs_sha`. **Rejected:** copying
state. **Why:** append-only makes `seq=N` stable forever, so a pointer is a complete,
cheap description of an instant.

### 6.5 No chat branching
**Decision:** code branches freely (git, unlimited); chat is linear-with-checkpoints.
**Rejected:** chat branching. **Why:** a single linear chat stream keeps the spine and
the assembler simple; checkpoints (snapshots) give the recovery branching would.

### 6.6 Detail rides the spine; minimal new spine tables
**Decision:** skill spans, summaries, commits are DETAIL tables keyed by `event_id`;
the spine stays `events`. **Rejected:** promoting every feature to a spine peer. **Why:**
one timeline, one clock; a feature is "some event types + a detail table," not a new
spine.

---

## 7. OPEN QUESTIONS (deferred — with where they resolve)

### 7.1 Git/Store separation — Phase-D (§8-D3)
Extract `ensure_repo`/`commit_edit`/`is_git_repo`/`shadow_branch_name` from
`session_store.py` into `core/git_tools.py` so a git failure is structurally isolable
from a DB-transaction failure. Unbuilt.

### 7.2 `delete_turns` (the carve-out implementation) — Phase-A (§8-A3)
The constitution sanctions it; the code is not on disk. Whole-turn, eligibility-gated,
UI-only at first (too sharp for autonomous agent use). Pairs with the cleanup feature
(context-management §2.4).

### 7.3 Single `session_id` policy — before B1
Currently one `session_id="qt_session"`. Before snapshots (B1), decide reuse+truncate
vs new id (recommendation: keep single-stream linear). The shadow branch name derives
from it (@406).

---

## 8. INTERACTIONS

### 8.1 With context management
The compaction/eviction/drop flags (§2.2) ARE the context-management axes; the
assembler (§2.3) is the reader the `context_manifest` mirrors. (See
`context-management.md`.)

### 8.2 With the skill system
Skill spans are bracketed spine events; LIFO-paired by `seq` (skill-system §4.4). No
mutation — open/close are appends.

### 8.3 With engineering lessons
"The store is the source of truth" and "the assembled view can lie" (§5.4) are spine
properties generalized into debugging discipline (engineering-lessons §2.2).

### 8.4 With git (the fs stream)
`fs_commits` indexes SHAs to spine seqs; `chat_seq` ties an edit to the turn that
caused it. Code undo is git-native (checkout/revert); the spine records that the undo
happened.

---

## 9. VERIFICATION (runnable; from the project root, `PYTHONPATH=src`)

### 9.1 Schema version + the spine exists
```
sqlite3 .dev_center/session_store.db "PRAGMA user_version;"   # expect 30
sqlite3 .dev_center/session_store.db "SELECT stream, COUNT(*) FROM events GROUP BY stream;"
```

### 9.2 seq is monotonic and unique
```
sqlite3 .dev_center/session_store.db "SELECT COUNT(*) total, COUNT(DISTINCT seq) distinct_seq, MAX(seq) max_seq FROM events;"
```
`total == distinct_seq` (UNIQUE holds); `max_seq` ≈ total for a single-session DB.

### 9.3 commit-on-edit lands SHAs (the 134 spot-check)
```
sqlite3 .dev_center/session_store.db "SELECT COUNT(*) commits, SUM(sha IS NOT NULL) with_sha FROM fs_commits;"
git -C . branch --list 'dev-center/session-*'
```
`with_sha` should track `commits`; the shadow branch should exist.

### 9.4 No system mutation crept in (the carve-out is the only DELETE)
```
grep -rn 'DELETE FROM\|VACUUM' src/dev_center --include=*.py
```
Today: expect NONE (delete_turns unbuilt). When Phase-A lands it, expect it ONLY in
the L3 `delete_turns` path, eligibility-gated — nowhere else.

---

## 10. GLOSSARY / POINTERS

- **spine** — the `events` table; the one append-only timeline.
- **seq** — the monotonic clock value; stable forever once issued.
- **stream** — `fs` | `chat` | `session`; the three record kinds sharing the clock.
- **overlay** — an appended flag (`status`/`in_context`/`pinned`/`supersedes`) the
  assembler honors to change what's active.
- **assembler** — `load_active_context`; rebuilds the live context from the spine.
- **shadow branch** — `dev-center/session-<id>`; the fs stream's git home.
- **the carve-out** — user-initiated `delete_turns` (the one sanctioned destruction).
- **snapshot** — a pointer (`chat_until_seq` + `fs_sha`) to an instant, not a copy.
- **Roadmap §refs:** §0 (the principle), §0.1 (carve-out), §1 (streams), §5 (schema),
  §7 (invariants).
- **Patch refs:** 27–29b spine+chat · 28/134/134b commit-on-edit · 99 segmented ·
  100 eviction · 145–148 L2 roll-up · 218–224 user-drop axis.
