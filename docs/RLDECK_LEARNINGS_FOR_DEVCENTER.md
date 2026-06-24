<!-- Pasteable into dev-center planning. What rldeck built on top of the frozen
     dev-center context spine that dev-center does NOT have. ASCII-only.
     Lineage: rldeck patches in (parens). dev-center is AHEAD on the harness
     (one-gate/sandbox/secret/skills/KB/snapshots); these are the reverse flow. -->

# rldeck -> dev-center : portable wins

Context: rldeck ported dev-center's context spine (agent_types, store, compaction,
context_manifest, eviction) and runs it against a LOCAL llama.cpp model on a 24GB
card. That constraint forced features dev-center never needed. These are candidates
to fold back.

## 1. Automatic context hygiene (dev-center DEFERS this; rldeck shipped it)
dev-center policy = "auto-evict DEFERRED, agent-driven + deliberate only". rldeck
found that lingering read-only tool results silently bloat context to the VRAM cliff
(the 43k whale: context_manifest returning ALL turns incl. folded).
- **Ephemeral introspection sweep (126):** an EPHEMERAL_TOOLS set + an append_message
  hook keeps only the latest mid-turn, then fully evicts read-only results at
  turn-end (reversible, via the eviction overlay). Manifest/status/summary reads
  never accrete.
- **Turn-end size cap (136):** evict non-ephemeral tool results over a token cap
  (8k) at turn-end; pinned + in_context=1 filtered out for free via
  live_tool_result_ids, so it is pinned-safe. Size measured with count_text(str),
  NOT count_message - the ~45% JSON undercount would let whales evade the cap.
These fit dev-center's "curation ladder" (s2) as the SUGGEST->confirm->autonomous
exact-dup rung, but the size-cap and ephemeral-sweep are safe enough to default-on
because they only touch read-only tool output and are fully reversible overlays.

## 2. agent keep-from resolver - BUILT (dev-center has it as a SPEC only)
dev-center ROADMAP s8-C "Semantic compaction V1: LLM picks the cut from a cheap turn
manifest". rldeck built it (086/087): resolve_effective_cut (pure, protect-only,
clamps to (0,candidate)) + a temp-0 LLM pass over the last ~20 foldable turns parsing
"KEEP-FROM: <index>", with a deterministic fallback. KEY SCAR: the summary is
computed FROM the cut region, so the cut must be FIXED BEFORE summarizing - keep-from
is its own step, never piggybacked on the summarizer. Second scar: under a hard
budget keep-from must be ADVISORY (force-fold bypasses it), or an over-protective
resolver makes the fold a no-op (137).

## 3. Hard budget surfacing for a LOCAL model
dev-center's compute_suspend_floor lives in the run-to-completion loop. rldeck needed
a live, agent-visible budget because the llama.cpp server OOMs on VRAM (~33k) FAR
BELOW n_ctx (65536) - vision mmproj + MTP draft + ctx-checkpoints on 24GB.
- **get_context_status agent tool (134):** used/n_ctx/headroom/threshold/pct_of_max
  through the one gate, NOT ephemeral - the agent can see its own budget.
- **hard_context_floor (137/142):** an EMPIRICAL VRAM floor, not an n_ctx fraction
  (a fraction would never fire below the cliff). Above it, escalate to force-fold +
  keep_recent=0 + bypass keep-from. Order is compact_threshold <= hard_floor <= cliff.
If dev-center ever targets local models, this is the missing piece.

## 4. UX the Token Inspector could adopt
- **Merged single panel** (vs split inspector + files): background/compact by default
  (token gauge + counts), expandable to the full manifest.
- **Chat-bubble preview IN the manifest rows** + **preview text on compaction
  containers** (folded->summary delta, agent-authored TITLE). Makes "what will I lose
  if I evict this" legible without opening anything.
- **jump-to-seq:** click a manifest row/range -> chat scrolls + flashes; folds jump
  to the compaction container via data-fold-from (folded turns have no bubble).
- **Structured sortable compactions table** with L-tag badges + expandable
  folded-range drill.

## What rldeck still owes dev-center (the reverse is bigger)
For honesty: dev-center is ahead on one-gate ToolRegistry (auto schemas) + sandbox
jail (G1) + secret redaction (G2) + governed skill spans + KB/findings + snapshots +
the full L1-drop/L2-collect/L3-delete removal ladder + staleness_score in the
manifest. rldeck is porting those next (Phase 4-6). These four items are the only
clean upstream flow.

## 5. dup-cleanup ACTION (dev-center flags dups but never evicts them)
dev-center's context_manifest carries is_duplicate_of (exact length+sha1 -> lowest-seq
canonical), same as rldeck's port. But dev-center's roadmap s9 still lists "dup-cleanup
action ... still owed" - the flag exists, nothing acts on it. rldeck shipped the action
(187): a cleanup_duplicates tool that reads the manifest, filters live + flagged +
unpinned turns, and evicts them through the existing eviction overlay (one gate,
reversible, pinned-safe, folded-safe via a state=="live" guard). Each duplicate's
strictly-earlier canonical stays in context, so nothing is lost. ~10 lines: it delegates
to the existing evict tool rather than adding a second eviction path. Direct port back:
dev-center has DeleteTurnsTool/DropTurnsTool but no "collapse the flagged dups" verb.
