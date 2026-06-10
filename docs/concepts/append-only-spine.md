# Append-Only Spine — Concept Reference

> **What:** The single persistence foundation of Dev-Center: one SQLite event log with a
> monotonic `seq` clock across three streams, where every system-initiated reduction is an
> *appended flag the assembler honors* — never a row mutation or deletion. The one
> sanctioned exception is deliberate user deletion.
> **Roadmap home:** ROADMAP_V11 §0.1 (the one principle), §0.2 (deletion carve-out), §1
> (three streams), §5 (schema), §7 (invariants); READ_FIRST_CLAUDE §6.
> **Code anchors:** `core/store_db.py` — the spine base module (extracted patch329):
> `events`/`seq_counter`/`snapshots` schema, `connect`, `_migrate`, `next_seq`,
> `append_event`, `_set_user_version(...,31)`; `core/session_store.py` — the spine core +
> chat CRUD (`load_active_context` re-exported from `store_compaction`, `save_turns`,
> `set_turn_status_range`); `core/git_tools.py` (extracted patch308) — `ensure_repo`,
> `shadow_branch_name`, `ensure_shadow_branch`, `commit_edit` (the fs stream); the 5
> `store_*` family modules import spine primitives FROM `store_db` (cycle killed 329).
> **Patches:** 27–29b (schema + spine + chat persistence), 28/134/134b (commit-on-edit
> repair), 99 (segmented summaries), 100 (eviction), 145–148 (L2 roll-up), 218–224
> (user-drop axis), 282 (schema 30→31, `chat_turns.path`), 308 (git_tools extraction), 329
> (store_db base extraction, store_* cycle killed), 332 (`delete_turns` carve-out on disk).
> **Patches (last-verified):** patch451.
> **Status:** spine + chat + fs streams BUILT; schema `user_version` **31**. Git fns
> EXTRACTED to `core/git_tools.py` (patch308) — a git failure is now structurally isolable
> from a DB-txn failure. The user-deletion carve-out is BUILT: `delete_turns` is on disk
> (patch332), eligibility-gated, agent path gated by `allow_agent_delete` (332/333).
> Snapshots: BUILT (339-355) — create/list/get/restore + the panel; restore = a
> `restore:<snap_id>` session event, the assembler resolves the ceiling (§3.5/§7.3).
> (ROADMAP §8 Phase E) — UNBUILT.

---

## 1. ONE-PARAGRAPH ESSENCE

There is one database (`.dev_center/session_store.db`) built around an **event spine**:
every recorded thing is an `events` row, and a single monotonic `seq` counter gives one
clock across three streams (`fs` / `chat` / `session`), so the unified timeline is just
`SELECT ... FROM events ORDER BY seq`. The log is **append-only**: features that *look*
destructive — hide a message, compact context, supersede a wrong knowledge note, evict
bytes, restore a snapshot — are implemented as **appended state-change events + flags that
assembly and queries respect**, never as row mutation or deletion. Over-fold, the
coverage-map bug, eviction, and L2 roll-up all lost ZERO data; every one recovers by
flipping a flag. The single sanctioned exception is **user-initiated deletion** (§6.2): a
human deliberately destroying their own rows is not the failure mode §0 guards against
(which is the *system* losing data behind the user's back).

---

## 2. THE MENTAL MODEL

### 2.1 One spine, one clock, three streams
`events(id, ts, seq, stream, type, session_id)` is the spine. Detail tables reference it by
`event_id`. The `seq_counter` (single row id=0) issues a monotonic value via `next_seq`
(`UPDATE … value+1` then read, **in the same txn** as the event insert). Three streams
share that clock, distinguished by `events.stream`:

| stream | records | source of truth | undo |
|---|---|---|---|
| `fs` | file changes | git (shadow branch); `fs_commits` = SHA↔spine index | git checkout/revert |
| `chat` | turns | `chat_turns`, append-only, linear | drop / fold / evict / (L3) delete |
| `session` | snapshots, pending diffs/tasks, presets, KB notes, skill spans | side tables + spine event types | restore a labeled instant |

The unified activity timeline is one ordered select; "revert code only" vs "restore
everything" is always an explicit UI choice, never one button.

### 2.2 Overlays change what is ACTIVE; assembly respects active state
The spine is append-only; what changes is **which rows are currently active**, encoded as
flags the assembler honors. The pattern is uniform:
- hide/drop a message → `status='dropped'` (disk literal: `'hidden'`, §5.5)
- compact → a summary over a seq range; raw turns `in_context=0`
- evict bytes → `in_context=2` + a stub
- roll up → a level-2 summary supersedes level-1s
- fix a KB note → a new note supersedes the old (`status='superseded'`, `supersedes=`)
- restore a snapshot → re-point to an earlier `seq`
Every one is an append. **If a SYSTEM feature seems to need mutation or deletion, it is
designed wrong.**

### 2.3 The assembler is the reader that honors the flags
`load_active_context` (defined in `store_compaction`, re-exported through `session_store`)
is the one function that rebuilds the live conversation from the spine, honoring the flag
columns: skip `status != 'active'` (user axis), skip `in_context=0` unless `pinned`
(folded), emit the stub for `in_context=2` (evicted), and place summaries at their covered
position. The flags are inert data; the assembler is what gives them meaning.

---

## 3. DATA SHAPE

### 3.1 The spine (`events`)
`id PK · ts · seq INTEGER UNIQUE · stream ('fs'|'chat'|'session') · type · session_id`.
`type` includes `skill_start`/`skill_end` on the session stream (no new spine table —
skills are bracketed event pairs).

### 3.2 The seq counter (`seq_counter`)
Single row `(id=0, value)`. `next_seq(conn)` increments and reads inside the caller's txn.
`seq` is **stable forever** once issued (append-only) — which is why a snapshot is just a
pointer to a `seq`.

### 3.3 The flag columns the assembler honors
- `chat_turns`: `status DEFAULT 'active'` (user axis: active|dropped; disk literal
  `'hidden'`) · `pinned DEFAULT 0` (force raw into context) · `in_context DEFAULT 1`
  (compaction axis: 1 active / 0 folded / 2 evicted) · `evict_stub` · `token_count` (NULL on
  disk — the manifest computes tokens live, context-management §4.1) · `path` (patch282,
  indexed loaded-files).
- `summaries`: `level` · `covers_from_seq`/`covers_to_seq` · `supersedes_json` (the
  L2-supersedes-L1 substrate) · `in_context DEFAULT 1`.
- `kb_notes`: `status` (active|superseded) · `supersedes` (the supersession chain).

### 3.4 fs↔git index (`fs_commits`)
`event_id · sha · branch · file_path · original · patch · tool · reverted · chat_seq` (the
seq of the chat turn that caused the edit). The bridge between the `fs` stream and git.

### 3.5 Snapshots = pointers (`snapshots`)
`event_id PK · name · created_by · chat_until_seq · fs_sha · manifest_json`. A snapshot
copies nothing — `chat_until_seq` is the chat-view ceiling on restore, `fs_sha` is the git
checkout target. BUILT (339-355): create_snapshot/list/get/restore_snapshot + active_restore_ceiling (the SUBSTR(type,9) join, 345); panel shipped 349-355.

---

## 4. THE ALGORITHM

### 4.1 Append an event (`append_event`, in `store_db`)
Allocate `seq` via `next_seq` in the same txn, insert the `events` row, write any detail row
in that same txn (e.g. `record_skill_start` for a skill span, `fs_commits` for an edit).
Atomicity of "spine row + detail row" is why a span or a commit can never half-exist.

### 4.2 fs stream — commit-on-edit onto a shadow branch (`core/git_tools.py`, patch308)
`ensure_repo` lays git groundwork (init, ignore `.dev_center/`); `ensure_shadow_branch`
creates `dev-center/session-<id>` **without checking out**; `commit_edit` commits a
just-written file onto that branch and records the SHA on its `fs_commits` row (best-effort,
returns SHA or None). Extracted to `git_tools.py` (D3/308) so a git failure is structurally
isolable from a DB-txn failure. The commit-on-edit path was silently dead once (empty
`fs_commits`, no branch) and was repaired in three layers — bootstrap, `_store` scope,
unconditional git identity (patch 134/134b). Spot-check each session that edits land SHAs
(§9.3).

### 4.3 chat stream — append-only, linear
Turns persist by uuid, append-only (`save_turns` only appends turns whose id isn't already
stored). No chat branching — linear-with-checkpoints. The assembler reconstructs the bounded
`[summary][recent raw]` shape per turn.

### 4.4 session stream — overlays + restore
Snapshots, KB notes, skill spans, summaries ride here. Restore = re-point (checkout the
`fs_sha`, reload, truncate the chat view to `chat_until_seq`) — an append of a restore
intent, not a rewind of the log. The B1 build composes restore from primitives that already
exist: git_tools' checkout machinery + the seq-aware assembler (§7.3).

### 4.5 The store_db base module (patch329 — the dependency floor)
`connect`/`_migrate`/`next_seq`/`append_event` + the schema text live in `core/store_db.py`.
`session_store` AND the 5 `store_*` family modules import these FROM `store_db`. `store_db`
imports NOTHING from `session_store` — which kills the bottom-import re-export cycle the
family modules used to form (ast.parse can't catch a cycle, §engineering-lessons; an
ImportFrom-walk asserts it stays dead, ROADMAP §11).

---

## 5. SEMANTICS & EDGE CASES

### 5.1 Every recovery is a flag flip
Over-fold, the coverage-map bug, eviction, and L2 roll-up all lost ZERO data because each is
reversible: un-fold (`in_context=1`), un-evict (restore body / pin), un-drop
(`status='active'`), undo-rollup (flip the L1s back, fold the L2 out). The recovery is always
"flip the flag the assembler reads," never "find the deleted data."

### 5.2 A skill span is a bracketed pair, not a row
`skill_start`/`skill_end` are event TYPES; the active-skill prompt line is recomputed from
the spine, never stored (skill-system §5.3). The spine carries the span; no mutation, no new
spine table.

### 5.3 Git failure is isolable from DB failure — and now separated in code
A git failure (`commit_edit` returns None) does not corrupt the DB txn — best-effort-decoupled
at runtime. As of patch308 the git functions also LIVE in their own module
(`core/git_tools.py`), so the isolation is structural, not just runtime. (This resolved the
former §7.1 open question.)

### 5.4 The assembler can lie; the spine doesn't
A derived view (in-memory list, assembled context, DOM) can disagree with the rows. The raw
spine wins (engineering-lessons §2.2). This is why the store — not the in-memory message
list — is the source of truth for the counter, the context-files table, and the render.

### 5.5 `status` literal is `'hidden'` on disk; the intended word is `'dropped'`
The user-axis hide is stored as `status='hidden'` today; the roadmap locks the word as
`'dropped'` (ROADMAP §2.6). The rename sweep (JS + SQL + notes) is Phase-B naming debt. This
doc and the roadmap use "dropped" as the intended term; a grep of the DB still finds `'hidden'`.

---

## 6. DESIGN DECISIONS & RATIONALE

### 6.1 Append-only for ALL system reduction (THE constitution — never superseded)
**Decision:** every system-initiated reduction is an appended flag the assembler honors.
**Rejected:** mutating or deleting rows for system features. **Why:** the failure mode is the
*system* silently losing the user's data; reversibility is the entire value of structuring
context this way (the differentiator — context as curated, inspectable, undoable memory). If
a system feature seems to need mutation, it is designed wrong.

### 6.2 The deletion carve-out (the ONE sanctioned exception, ROADMAP §0.2)
**Decision:** a USER may deliberately destroy their own rows (L3 `delete_turns`: hard `DELETE`
+ `VACUUM`). **Why it's not a violation:** §6.1 guards against the *system* losing data behind
the user's back — a human choosing to erase is the opposite. **Eligibility (the spine's one
hard constraint):** delete a WHOLE turn only, and ONLY a `seq` not referenced by a surviving
pointer (a summary's `supersedes_json`, an `fs_commit.chat_seq`, a snapshot — which is exactly
why B1 snapshots constrain delete eligibility). Never half a turn; never a referenced seq.
**Status:** BUILT (patch332) — `delete_turns` on disk, eligibility-gated; the agent path is
additionally gated by `allow_agent_delete` (off by default, 332/333). Keep the `events` row
(seq stays monotonic); delete only `chat_turns`. **SSD honesty:** `DELETE`+`VACUUM` shrinks
the DB but does not guarantee physical erasure (wear-levelling); encrypt-at-rest is the
separate future feature — do not market delete as secure-erase. (Full treatment in
context-management §6.2–6.3.)

**Redaction extension (settled 2026-06-10; ROADMAP_V11 s0.2):** redacting a
leaked secret = SUPERSEDE + DELETE - append a redacted copy of the turn
(placeholder where the secret was) that supersedes the original, then
hard-delete the original row through this same L3 machinery (user-initiated,
eligibility-gated, delete_log'd). No substring mutation of a stored row, ever;
no second carve-out. Builds in Phase G2.

### 6.3 One clock, three streams (not three logs)
**Decision:** one `seq_counter`, one `events` spine, `stream` distinguishes. **Rejected:**
separate per-stream logs/clocks. **Why:** the unified timeline is then a single ordered
select; cross-stream ordering ("this edit happened during that turn") is free via the shared
clock (`fs_commits.chat_seq`).

### 6.4 Snapshots are pointers, not copies
**Decision:** a snapshot stores `chat_until_seq` + `fs_sha` + `manifest_json`. **Rejected:**
copying state. **Why:** append-only makes `seq=N` stable forever, so a pointer is a complete,
cheap description of an instant.

### 6.5 No chat branching
**Decision:** code branches freely (git, unlimited); chat is linear-with-checkpoints.
**Rejected:** chat branching. **Why:** a single linear chat stream keeps the spine and the
assembler simple; checkpoints (snapshots) give the recovery branching would.

### 6.6 Detail rides the spine; minimal new spine tables
**Decision:** skill spans, summaries, commits are DETAIL tables keyed by `event_id`; the
spine stays `events`. **Rejected:** promoting every feature to a spine peer. **Why:** one
timeline, one clock; a feature is "some event types + a detail table," not a new spine.

### 6.7 A base module under the family (patch329)
**Decision:** the spine primitives (`connect`/`append_event`/`next_seq`/`_migrate`) live in
`store_db.py`; `session_store` and every `store_*` sibling import FROM it. **Rejected:**
leaving the primitives in `session_store` with the siblings re-exporting back through it.
**Why:** the re-export-back formed a bottom-import cycle ast.parse couldn't catch; a base
module both files depend on breaks it cleanly (the D3/322 shim pattern, low-risk-high-reward).

---

## 7. OPEN QUESTIONS (deferred — with where they resolve)

### 7.1 Git/Store separation — RESOLVED (patch308)
The git functions were extracted to `core/git_tools.py` (D3); a git failure is now
structurally isolable from a DB-txn failure. (Kept here as a resolved marker — was the
standing open question through V8/V9.)

### 7.2 `delete_turns` (the carve-out implementation) — RESOLVED (patch332)
The constitution sanctioned it; the code is now on disk: whole-turn, eligibility-gated, agent
path gated by `allow_agent_delete`. (Was the Phase-A open question.)

### 7.3 Single `session_id` policy + snapshot restore — the B1 frontier (ROADMAP §8-E)
RESOLVED (B1, 339-348): keep single `session_id="qt_session"` + view-truncate to `chat_until_seq` (append-only makes old seqs stable; restore = a view ceiling + an appended restore event, all 12 read sites inherit via active_restore_ceiling). Original options retained below for the record.
Currently one `session_id="qt_session"`. Before/at snapshots (B1), decide: (a) restore keeps
the single id + truncates the chat view to `chat_until_seq` (recommended — append-only makes
old seqs stable, restore is a view ceiling + an appended restore event), vs a new id; (b)
dirty-working-tree on restore — `stash`-first then `checkout fs_sha` (recommended — the one
data-loss path §6.1 doesn't cover is clobbering untracked edits) vs a hard checkout. The
shadow-branch name derives from the session id. Restore composition uses git_tools' checkout +
the seq-aware assembler — both already on disk.

---

## 8. INTERACTIONS

### 8.1 With context management
The compaction/eviction/drop flags (§2.2) ARE the context-management axes; the assembler
(§2.3) is the reader the `context_manifest` mirrors at delta 0. (See `context-management.md`.)

### 8.2 With the skill system
Skill spans are bracketed spine events; LIFO-paired by `seq` (skill-system §4.4). No mutation
— open/close are appends.

### 8.3 With engineering lessons
"The store is the source of truth" and "the assembled view can lie" (§5.4) are spine
properties generalized into debugging discipline (engineering-lessons §2.2). The store_db
cycle (§4.5) is the "ast.parse ≠ name/cycle resolution" lesson made concrete
(engineering-lessons §5.1).

### 8.4 With git (the fs stream)
`fs_commits` indexes SHAs to spine seqs; `chat_seq` ties an edit to the turn that caused it.
Code undo is git-native (checkout/revert); the spine records that the undo happened. B1 restore
checks out an `fs_sha` recorded at snapshot time.

---

## 9. VERIFICATION (runnable; from the project root, `PYTHONPATH=src`)

### 9.1 Schema version + the spine exists
```
sqlite3 .dev_center/session_store.db "PRAGMA user_version;"   # expect 31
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

### 9.4 The store_db cycle stays dead (patch329)
```
PYTHONPATH=src python3 -c "
import ast, pathlib
src = pathlib.Path('src/dev_center/core/store_db.py').read_text()
bad = [n for n in ast.walk(ast.parse(src))
       if isinstance(n, ast.ImportFrom) and n.module and 'session_store' in n.module]
print('session_store imports in store_db:', len(bad)); assert not bad, 'CYCLE REINTRODUCED'"
```

### 9.5 The carve-out is the only DELETE (patch332)
```
grep -rn 'DELETE FROM\|VACUUM' src/dev_center --include=*.py
```
Expect these ONLY in the L3 `delete_turns` path (`store_cleanup.py`), eligibility-gated —
nowhere else. (Pre-332 this was empty; now it's exactly one home.)

---

## 10. GLOSSARY / POINTERS

- **spine** — the `events` table; the one append-only timeline.
- **seq** — the monotonic clock value; stable forever once issued.
- **stream** — `fs` | `chat` | `session`; the three record kinds sharing the clock.
- **overlay** — an appended flag (`status`/`in_context`/`pinned`/`supersedes`) the assembler
  honors to change what's active.
- **assembler** — `load_active_context`; rebuilds the live context from the spine.
- **shadow branch** — `dev-center/session-<id>`; the fs stream's git home.
- **the carve-out** — user-initiated `delete_turns` (the one sanctioned destruction; built 332).
- **snapshot** — a pointer (`chat_until_seq` + `fs_sha` + `manifest_json`) to an instant, not
  a copy; create/restore is the B1 frontier.
- **store_db** — the spine base module (patch329); the dependency floor the store_* family
  imports from.
- **Roadmap §refs:** §0.1 (the principle), §0.2 (carve-out), §1 (streams), §5 (schema), §7
  (invariants).
- **Patch refs:** 27–29b spine+chat · 28/134/134b commit-on-edit · 99 segmented · 100 eviction
  · 145–148 L2 roll-up · 218–224 user-drop · 282 schema 31 · 308 git_tools · 329 store_db ·
  332 delete carve-out.


## Addendum - the redaction extension: supersede + delete on the SAME event_id
(patch447, appended at the 451 checkout)

Secret redaction is NOT a second carve-out. It composes the two existing moves:
APPEND a redacted copy of the turn that supersedes the original, then hard-delete
the original row via the user-initiated L3 path. The key mechanic: the spine
`events` row never moves - the redacted detail row lands on the SAME event_id,
so seq order, pointers, and replay are undisturbed; only the secret-bearing
detail row is destroyed. The constitution stays one-exception (ROADMAP s0.2).

Also riding the spine since the 451 checkout: `pending_task` events (session
stream) pairing with `pending_tasks` detail rows - runtime continuations such
as `kind='skill_install'` (G2-6).
