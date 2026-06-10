# Concept Docs — Index & Structure Spec

> **What this directory is.** `docs/concepts/` holds the **deep reference** for each large
> concept in Dev-Center — the full mental model, data shapes, algorithms, rationale, and open
> questions. These are pillars of truth the agent pulls when it needs the *complete* picture of
> a system, beyond what it needs to merely build the next patch. They are **grepped on demand**,
> not loaded every session.
>
> **This README is two things:** (1) the **index** of concept docs, and (2) the **structure
> spec** every concept doc MUST follow. When you add a concept doc, copy the skeleton in §3
> verbatim and conform to the rules in §4. One learned shape, navigable by `grep "^## "`.

---

## 1. THE FIVE HOMES (where each kind of truth lives)

Dev-Center's knowledge is a **detail gradient** across five homes. Putting a fact in the wrong
home is the most common documentation failure — each home answers a different question and has a
different read-frequency.

| Home | Path | Answers | Read pattern |
|---|---|---|---|
| **Roadmap** | `docs/ROADMAP_V11.md` | *What do I build next, and what's already built?* | Pasted every session; the picture + the frontier |
| **Working agreement** | `docs/READ_FIRST_CLAUDE.md` | *How do I work — the hard rules?* | Always present; enforced behaviours |
| **Baton** | `docs/FOLLOW_UPS.md` | *What is THIS session's handoff?* | Top entry pasted; the next-session claim |
| **Concept docs** | `docs/concepts/*.md` | *What is this system, fully — the model and the why?* | Grepped on demand; the complete picture |
| **Patch log** | `patches/README_patches.md` | *How is this wired — anchors, functions, gotchas?* | Grepped (the baton names a range); per-patch mechanics |

Two more surfaces sit beside these: `docs/USER_TODO.md` (the human's inbox, agent-append-only)
and `docs/legacy/*.md` (frozen superseded roadmaps — decision archaeology only, almost never
read).

**The rule of thumb:** the roadmap holds the picture and the build frontier; the patch log holds
the wiring; **concept docs hold the model and the rationale.** If a fact is needed to *build the
next patch*, it belongs in the roadmap (high-level) with mechanics in the patch log. If a fact is
needed to *understand the system deeply* — why it's shaped this way, every edge case, the deferred
questions — it belongs in a concept doc. The roadmap then carries a one-line **pointer** to the
concept doc (the §0.x "Full model: …" lines).

**No duplication of detail.** A concept doc is the single deep source; the roadmap must not
re-explain it, only point to it. When they appear to conflict, the **roadmap wins on
build-frontier facts** (what's built, what's next) and the **concept doc wins on model facts**
(how it actually works). If a model fact in the roadmap drifts from the concept doc, fix the
roadmap to point, not to restate.

---

## 2. INDEX

| Doc | Concept | Roadmap home | Last-verified | Status |
|---|---|---|---|---|
| [`append-only-spine.md`](./append-only-spine.md) | The event log, three streams, one `seq` clock, overlay-not-mutation, the deletion carve-out, snapshots-as-pointers | §0.1, §0.2, §1, §5, §7 | patch406 | spine/chat/fs BUILT; schema 31; git extracted (308); delete carve-out on disk (332); snapshots = the B1 frontier |
| [`context-management.md`](./context-management.md) | Context as curated short-term memory: the manifest, fold/evict/drop, the three removal levels, deletion ethics, dedup-vs-staleness | §0.1, §0.2, §0.3, §2, §8-A, §8-C | patch406 | Phase-A pillar COMPLETE (manifest, Inspector, cleanup primitives, dedup, cleanup skill); semantic compaction + L3 digest unbuilt |
| [`skill-system.md`](./skill-system.md) | Governed bracketed spans, `write_authority`, the one gate, span attribution, active-skill injection | §2, §7, §8-F1 | patch406 | COMPLETE; family extracted to `store_skills.py` (325); the WRITE_TOOLS-not-a-constant caveat is current |
| [`engineering-lessons.md`](./engineering-lessons.md) | Probe-first, one-algorithm-not-one-call-site, the assembled-view-lies, the named traps; "how we debug here" | §6, §7 | patch406 | living discipline — append new lessons as paid for |

*All four pillars are written. Future concept docs (e.g. a dedicated snapshot/persistence doc once
Phase E lands) reuse the §3 skeleton.*

**The last-verified stamp.** Each doc's header-card carries a `Patches (last-verified): patchN`
line — the patch through which the doc was checked true on disk. This column mirrors it as a scan
view; the header-card is authoritative. The roadmap's §3 concept-ledger is the staleness dashboard:
a doc whose last-verified patch lags HEAD AND whose code anchors were touched in that gap is
presumptively stale — grep + check, then bump the stamp (READ_FIRST_CLAUDE §10.2).

---

## 3. THE SKELETON (copy verbatim for every new concept doc)

```
# <Concept> — Concept Reference

> **What:** one sentence — the concept in plain language.
> **Roadmap home:** the ROADMAP_V11 §refs this concept is governed by.
> **Code anchors:** file(s) + key functions an agent greps to find it.
> **Patches:** the patch numbers that built it (ranges OK).
> **Patches (last-verified):** the patch through which this doc is true on disk.
> **Status:** what's built vs not, with patch refs.

---

## 1. ONE-PARAGRAPH ESSENCE
   What an agent needs if it reads nothing else. No lists — one dense paragraph.

## 2. THE MENTAL MODEL
   The concepts, named, with load-bearing invariants. ### sub-anchors per named idea.

## 3. DATA SHAPE
   The contract: schema, fields, types, return shapes. Tables for field lists.

## 4. THE ALGORITHM
   How it's computed, step by step. Name the ONE algorithm; flag any place a second
   would drift. Import/threading notes go here.

## 5. SEMANTICS & EDGE CASES
   The subtle behavior — the "why does it do X in case Y" forks, the known-benign
   things you must NOT "fix", the precise-language clarifications.

## 6. DESIGN DECISIONS & RATIONALE
   Settled choices and what they REJECT, each with its reason. Mark constitution-level items.

## 7. OPEN QUESTIONS
   Deferred decisions — each with WHERE it resolves (phase/patch). Never a bare "TODO".

## 8. INTERACTIONS
   How this system touches every other system it shares state or invariants with.

## 9. VERIFICATION
   The runnable checks that PROVE the system works. Copy-pasteable commands.

## 10. GLOSSARY / POINTERS
   Terms defined once; the roadmap §refs and patch refs in one place.
```

---

## 4. STRUCTURE RULES (what makes these docs extractable)

1. **Fixed top-level headings.** Every concept doc uses exactly `## 1`…`## 10` above, in that
   order, with those names. `grep "^## "` any doc → the same ten-section map. Don't rename,
   reorder, or add top-level sections — put new material under the section it belongs to, as a
   `###` sub-anchor.
2. **The header card is mandatory** (What / Roadmap home / Code anchors / Patches / Patches
   (last-verified) / Status). It's the first thing read and the fastest triage.
3. **Each `##` section is self-contained and opens with a one-line summary** so a grep-and-read of
   a single section makes sense without the rest.
4. **`###` sub-anchors are the extraction unit.** Name them as findable phrases (`### 4.3
   in_assembler — the reconcile guarantee`), not generic labels.
5. **Number the sub-anchors** (`### 4.2`, `### 4.3`) so cross-references are stable and a section
   can be cited precisely (the roadmap and patch log cite `§4.3`).
6. **Tables for contracts and field lists; prose for rationale.** Field/schema tables in §3;
   reasoning in prose in §5/§6.
7. **§6 records what a decision REJECTS, not only what it chose** — the value is stopping the
   re-litigation of settled questions; name the rejected alternative and why.
8. **§7 never holds a bare TODO** — every open question names where it resolves (a phase, a patch,
   a doc). A question with no resolution home is either a §6 decision in disguise or doesn't belong.
9. **§9 commands are copy-pasteable and real** — the project's actual idiom (`PYTHONPATH=src
   python3 -c "…"`). A verification you can't run isn't one. Prefer an INVOKE-assert over an
   import-assert (engineering-lessons §5.9 — importing a name ≠ surviving a call).
10. **Markdown only, plain.** No HTML, no framework — read in an editor, in chat, and by grep.

---

## 5. ADDING OR UPDATING A CONCEPT DOC

**To add one:**
1. Copy the §3 skeleton into `docs/concepts/<kebab-name>.md`.
2. Fill the header card first (it forces you to locate the concept in code + roadmap).
3. Add a row to the §2 index here (with the last-verified stamp).
4. Add a one-line **pointer** in the roadmap section that owns the concept (the "Full model: …"
   line) and the §3 concept-ledger row; ensure the roadmap only *points*, does not *restate*.

**To update one (the checkout discipline, READ_FIRST_CLAUDE §10.2):** when a session changes a
concept's reality (a feature ships, a decision settles, an open question resolves), amend the
concept doc **in the same checkout** that amends the roadmap §4/§8 and the patch log — all three
move together. **A concept greped during onboarding is a prime staleness suspect** — you greped it
because the work touched its territory; ask "did this session change its reality?" and either amend
it (and bump the last-verified stamp) or bump only the stamp. A concept doc that lags the roadmap
becomes a lie, and the whole point of a pillar of truth is that it isn't one. Amend in place, no
new versioned files.

**Conflict rule (restated):** roadmap wins on *build-frontier* facts; concept doc wins on *model*
facts. Fix the lagging one to defer to the other — never let both carry the same detail
independently.

---

## 6. WHY THIS EXISTS (the one-paragraph rationale)

The whole project history is handoffs asserting work that wasn't on disk — "a roadmap is a CLAIM
until verified." The same disease afflicts *understanding*: a concept explained inline across §0,
§2, §2.6, and three patches is a concept no one can extract whole, and it drifts silently as the
roadmap compresses built work to make room for the frontier. Concept docs are the cure: the deep
model lives in one navigable, grep-addressable place; the roadmap compresses freely and just
points; and an agent opening a fresh session can pull the *complete* picture of any pillar without
reconstructing it from scattered fragments. One learned structure, many concepts, nothing lost.
