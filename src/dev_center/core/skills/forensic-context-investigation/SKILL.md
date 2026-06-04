---
name: forensic-context-investigation
description: Investigate a chat/agent-loop bug whose symptom appears in the UI (blank turns, repeated stubs, model "stalling", a poisoning loop, or a hidden/restored turn that reappears or vanishes wrong across reload) by reconstructing what the model ACTUALLY received, before forming any fix theory. Use when a handoff or a user report names a likely cause but the mechanism is unconfirmed, or when an earlier fix attempt failed. Strictly read-only — produces a finding, never a patch.
requires_confirmation: false
write_authority: read
---
# Forensic Context Investigation — reconstruct the real artifact before theorizing

Goal: turn a vague symptom ("the model keeps replying 'Read.' and won't stop",
"context looks poisoned", "compaction lost something") into a CONFIRMED mechanism,
by descending an escalation ladder until the data either matches the leading
theory or contradicts it. This phase is strictly read-only. You write NO files,
flip NO flags (`status`, `in_context`, `pinned`), and propose NO patch here. Your
deliverable is a finding.

## The governing rule (read_first §4a — non-negotiable)
- **A handoff is a CLAIM, not a fact. A user's theory is a starting hypothesis,
  not a diagnosis.** The whole point of this skill is to check the claim against
  the data before anyone edits code.
- **If a prior fix attempt already failed once, the next step is a PROBE — this
  ladder — NOT another fix.** One failed attempt means the mental model is wrong.
- **Confirm WHICH LAYER and WHICH ARTIFACT before patching.** Most wasted effort
  comes from patching the in-memory prompt, then the panel-staging path, then the
  wrong table — each an unverified guess. Naming the real data source ends it.
- **The store is the source of truth** (`.dev_center/session_store.db`), not the
  in-memory message list and not the rendered DOM. The counter, the context-files
  table, and the chat render all read the store.

## When to use this
- A symptom is visible in the chat UI or agent behavior and the cause is asserted
  but unconfirmed.
- An earlier patch aimed at this symptom did not fix it (STOP fixing; run this).
- A handoff says "the bug is X" and you are about to act on it (verify X first).

## Example invocation
```
use_skill("forensic-context-investigation")
# rung 1: which session holds the symptom?
search_file_content(query="qt_session", directory=".dev_center")
# rung 4 (decisive): did the 'empty' turn actually carry thinking + calls?
read_file(".dev_center/session_store.db")  # via the store helpers, not raw
# ...report finding...
end_skill("forensic-context-investigation")
```

## The escalation ladder
Descend one rung at a time. **After each rung, ask: does the data so far match the
leading theory?** If it does AND the mechanism is now unambiguous, stop and report.
If it does NOT — or the rung is silent — descend. The contradiction between an
upper rung and a lower one is usually the finding itself.

### Rung 1 — Enumerate sessions
You cannot investigate a session you can't name. List chat sessions with their turn
counts and seq ranges so you know which `session_id` holds the symptom (often the
hardcoded `qt_session`, but confirm — do not assume).
- Query `events` grouped by `session_id` where `stream='chat'`: count, min/max seq.
- Report the candidate session(s). If only one, proceed with it.

### Rung 2 — Grep the logs (free evidence)
Before reconstructing anything, read what the app already recorded. These are
cheap and may pinpoint the rung-3/4 target.
- `.dev_center/logs/dev_center.log` — search for `[COMPACT] post-fold`, `[BATCH]`,
  `[EVICT]`, `superseded`, `evicted`. A `[BATCH] aggregate ... trimming` line near
  the symptom implicates batch truncation; `[COMPACT] post-fold OVERLAP/GAP/
  ACCRETION` implicates the summary map.
- `.dev_center/logs/chat_*.md` — find the file(s) mentioning the symptom's subject
  (e.g. a filename being re-read). The dated log nearest the incident is the one.
- Note what the logs implicate, but do NOT conclude yet — logs are a hint, the
  assembled context is the proof.

### Rung 3 — Reconstruct the ASSEMBLED context (what the model was fed)
This is the model's-eye view. Reconstruct it deterministically from the store:
- Call `load_active_context(session_id)` -> the assembled message list (honors
  status, in_context, pinned, summaries — the SAME assembler the live loop uses).
- Pass it through `convert_to_llm(...)` -> the exact dicts sent to the endpoint.
- Census the result: total messages; count of tool_results whose content contains
  `[evict`, `superseded`, or `[TRUNCATED: batch budget`; and print the **last
  6-8 messages** as `role : first ~90 chars`. The TAIL is what the model weighs
  most — a stub buried at the top matters far less than one at the tail.
- Compare to the leading theory. Example: if the theory is "superseded-read stubs
  poison the model", a tail full of `[superseded ...]` tool results supports it.
- **But if the assembled view looks plausible yet the symptom is severe, or the
  blank/stall turns follow EVERY kind of tool result (not just the suspected
  stub) — the assembled view is lying to you about the cause. Descend to rung 4.**

### Rung 4 — Drop to RAW pre-assembly rows (the decisive rung)
This is the rung that breaks open the cases the assembled view gets wrong, because
assembly can hide the real signal. Read the raw `chat_turns` rows for the tail of
the session, BEFORE assembly, showing for each turn: `seq`, `role`, `in_context`,
`status`, **`len(content)`, `len(thinking)`, and the tool_call names**.
- The key question a blank/stall symptom poses: **did the "empty" assistant turn
  actually have `thinking` and `tool_calls`?**
  - If `content=0` but `thinking>0` and `calls=[...]` -> the MODEL WORKED CORRECTLY.
    It reasoned in the thinking channel and fired a tool; emptiness is in `content`
    only. The bug is in the RENDER/REPLAY layer (it shows the empty content div),
    NOT in the context, NOT in the model, NOT in eviction. This is a cosmetic-but-
    misleading bug masquerading as a poisoning loop.
  - If `content=0` AND `thinking=0` AND `calls=-` -> the model genuinely produced
    nothing. Now look UPSTREAM (the stream payload, the system prompt, the
    endpoint), not at the store.
- Whichever way it splits, you now know the layer. That is the finding.

### Rung 5 — The STATUS axis (hide / restore / drop)
Use this rung when the symptom is a turn that hides/restores wrong: a hidden turn
reappears on reload, only part of a turn hides, a restore brings back only one
bubble, or an `end_skill` result orphans. `status` (active|hidden|dropped) is the
USER axis; `in_context` (0=folded) is the COMPACTION axis — they are ORTHOGONAL.
A turn can be hidden AND folded; both are independent recoverable flags. Never
conflate "vanished because hidden" with "vanished because folded".

The decisive probe — dump the exact seq-range status off disk (NOT the render,
NOT the in-memory list):
```
sqlite3 .dev_center/session_store.db "SELECT substr(t.event_id,1,6) id, t.role, \
  t.status, e.seq FROM chat_turns t JOIN events e ON e.id=t.event_id \
  WHERE e.session_id='qt_session' ORDER BY e.seq DESC LIMIT 20;"
```
Read it as: a "turn" is seq-contiguous (user row -> assistant -> tool_results ->
next user). For a correctly-hidden turn, EVERY row in that range reads `hidden`,
with no `active` row sandwiched between two `hidden` ones. An active row inside a
hidden stretch is the bug — it is what re-renders on reload (the "second restart
makes it vanish" two-state tell: a later reload finally refilters it).

Skill-span integrity (skill_start/skill_end are SESSION-stream events, not
chat_turns — they will not show in the dump above):
```
sqlite3 .dev_center/session_store.db "SELECT e.seq, e.type FROM events e \
  WHERE e.session_id='qt_session' AND e.type IN ('skill_start','skill_end') \
  ORDER BY e.seq DESC LIMIT 8;"
```
A hide that touches a span MUST swallow it whole: the skill_start and skill_end
seqs must both fall inside one contiguous hidden block. A span split across a
hidden/active boundary orphans the `end_skill` result on reload.

Status census (quick "did anything land?" check):
```
sqlite3 .dev_center/session_store.db "SELECT t.status, COUNT(*) FROM chat_turns t \
  JOIN events e ON e.id=t.event_id WHERE e.session_id='qt_session' \
  GROUP BY t.status;"
```

The layer split this rung produces:
- Rows read correctly on disk but the turn renders wrong -> RENDER/REPLAY layer
  (the render reads `self.chat_history`/the DOM, not the store; or `data-turn-id`
  is stamped per-bubble so a single-id grey/ungrey misses the rest of the turn).
- Rows read wrong on disk (active inside a hidden range, or only one row flipped)
  -> the WRITE path (`set_turn_status_range` seq-range / skill-span snap), not the
  render. Fix there, not in JS.

TRAP that cost ~12 rounds: do NOT theorize a `save_turns`/`service.messages`
"stomp" — `save_turns` is append-only idempotent and never UPDATEs status. The
disk dump above settles it in one reproduction; a fix-on-theory does not.

## Reporting the finding
State, in this order and tightly:
1. **Symptom** (one line, as observed).
2. **Leading theory checked** (the handoff/user claim) and **whether the data
   confirmed or refuted it.**
3. **The decisive evidence** (the specific rung-3 census or rung-4 row that
   settled it — quote the numbers: e.g. `seq=618 assistant content=0 think=357
   calls=[read_file]`).
4. **The layer the bug actually lives in** (context assembly / render-replay /
   model-stream / eviction / batch-budget).
5. **Recommended next action** — usually "write a probe to confirm live" or "the
   mechanism is confirmed; the fix belongs in <file/function>". You do NOT write
   the fix in this phase.

## Stop condition
You are done when the layer is identified and reported, OR when the ladder is
exhausted and you must escalate to an armed live probe (a logging probe that fires
only when the symptom recurs, since some bugs can't be reproduced on demand).
Do NOT begin editing source. Do NOT flip any store flag to "test" a theory.

When the layer is identified and reported (or you have escalated to an armed
live probe), call `end_skill("forensic-context-investigation")` to release the
read-only lock — your finding is the deliverable, and writing the fix happens
outside this skill's span.

## What not to do
- Do not patch on the strength of rung 1, 2, or 3 alone if the symptom is severe —
  rung 4 has overturned the upper rungs before.
- Do not skip rung 4 because rung 3 "looks like enough." The cases that matter most
  are exactly the ones where the assembled view and the raw rows disagree.
- Do not mutate the store. No `set_turn_status`, no `mark_out_of_context`, no
  eviction, no `pinned` — read-only means read-only.
- Do not reconstruct from memory what a function does — call it and read its output
  (read_first §4a "confirm which artifact").
- Do not declare the bug fixed. That is the user's call after a live probe proves
  it (read_first §4a "probes stay applied until the fix is PROVEN").

## Path conventions
All path arguments to tools (`read_file`, `search_file_content`, `list_directory`,
`run_script`, etc.) are relative to the **project root** — the directory opened in
the picker — never to wherever skill files live on disk, and never absolute (except
built-in skill paths from the catalog). The session store is always at
`.dev_center/session_store.db` relative to the project root. If a path errors,
prefer a shorter one; the tool returns a "Not found" suggestion if a segment was
duplicated.
