---
name: context-cleanup
description: When the user asks to clean up, trim, or reclaim context tokens, remove duplicate or stale turns, or review what is taking up the context window. Use when the context is large and the user wants it curated losslessly (dropped turns stay recoverable).
requires_confirmation: false
write_authority: read
thinking: off
---

# Context Cleanup

Curate the live chat context: reclaim tokens by dropping redundant or
low-value turns, losslessly and recoverably. Every drop is an append-only
recoverable). Drops are append-only overlays the user can restore.
Permanent deletion (`delete_turns`) is also possible, but ONLY when the user
has explicitly armed it for the session AND confirms each call — use it solely
for content the user has judged throwaway (e.g. a file loaded just to test a
tool). When in doubt, drop (recoverable), never delete.

This skill is `write_authority: read` — while active it blocks all
filesystem and shell tools. It curates context only, via `drop_turns` and
`collect_dropped`. That guarantee is the point: you reason over the manifest
and trim context without any risk of touching the codebase.

## When to use

- The user asks to "clean up context", "trim the window", "reclaim tokens",
  or "get rid of duplicates".
- The context is large and the user wants to see what is costing tokens.
- The user wants to review the dropped (recoverable) pile.

Do NOT use this skill to delete files, edit code, or for anything outside
the chat context window.

## The two modes

**Cheap (default).** Reason over `context_manifest` metadata ONLY. Never load
turn bodies. Act on the deterministic `is_duplicate_of` signal: an exact
(length + sha1) duplicate of a lower-seq turn is safe to drop directly. This
is routine and the common case.

**Deep / evaluate (opt-in).** For delicate or valuable context where metadata
is not enough, deliberately review candidate turns before judging — rank them
with `staleness_score`, decide, then drop or keep. Use this only when the user
asks for careful curation; it is slower and more deliberate.

`is_duplicate_of` is an ALGORITHM (exact, act on it directly).
`staleness_score` is a HEURISTIC in [0,1] — it RANKS candidates for your or the
user's judgement, it is NEVER a drop trigger on its own.

## Procedure

1. **Read the manifest.** Call `context_manifest`. It returns
   `active_token_total`, `duplicate_seqs`, every `turn`
   (seq, role, status, in_assembler, tokens, is_duplicate_of,
   staleness_score, preview), and a compact `summaries` list. This is one
   cheap read — start here every time.

2. **Cheap pass — exact duplicates.** Take `duplicate_seqs` (each turn whose
   `is_duplicate_of` points at an earlier identical turn). These are safe,
   deterministic drops. Drop the DUPLICATE (the higher seq), never the
   original it points to.

3. **Drop them.** Call `drop_turns(seqs=[...])` with the duplicate seqs. Each
   drop is whole-turn, recoverable, and user-confirmed (the tool asks the user
   per call). Report how many turns and tokens were reclaimed.

4. **Deep pass — only if asked.** If the user wants more than exact-duplicate
   cleanup: rank remaining turns by `staleness_score` (highest first), review
   each candidate's `preview` (and, if truly needed, ask the user before
   treating low-value content as droppable). Propose the list to the user,
   then `drop_turns` the confirmed seqs. Never drop on staleness alone without
   confirmation.

5. **Review the pile if asked.** `collect_dropped` lists everything currently
   dropped (recoverable), in seq order. Use it to show the user what has been
   trimmed, or before deciding whether to leave it dropped.

6. **Report.** One short summary: turns dropped, tokens reclaimed, and that
   everything is recoverable via the chat menu.

## What not to do

- Do NOT drop a turn inside an active skill span unless the user explicitly
  asks — `skill_span` on a turn marks it as part of a skill's work.
- Do NOT drop the LOWEST-seq member of a duplicate set (that is the original).
- Do NOT treat `staleness_score` as a delete trigger — it ranks, it does not
  decide.
- Do NOT delete unless the user has armed agent-deletion AND the
  content is genuinely throwaway. Deletion is UNRECOVERABLE. Prefer drop_turns.
  Always pass a truthful `reason` (it is stored as permanent provenance).
- Do NOT load turn bodies in the cheap pass; the manifest metadata is enough.

## Stop condition

You are done when the requested cleanup is complete: duplicates dropped (cheap
mode), or the user-confirmed candidate list dropped (deep mode), and the result
reported. Call `end_skill("context-cleanup")` to release the read lock.
