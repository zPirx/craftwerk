# Concept Docs — Index & Structure Spec

> **What this directory is.** `docs/concepts/` holds the **deep reference** for each
> large concept in Dev-Center — the full mental model, data shapes, algorithms,
> rationale, and open questions. These are pillars of truth the agent pulls when it
> needs the *complete* picture of a system, beyond what it needs to merely build the
> next patch.
>
> **This README is two things:** (1) the **index** of concept docs, and (2) the
> **structure spec** every concept doc MUST follow. When you add a concept doc, copy
> the skeleton in §3 verbatim and conform to the rules in §4. New manifests/concepts
> reuse this exact structure — that is the point: one learned shape, navigable by
> `grep "^## "`.

---

## 1. THE FOUR HOMES (where each kind of truth lives)

Dev-Center's knowledge is a **detail gradient** across four homes. Putting a fact in
the wrong home is the most common documentation failure — each home answers a
different question.

| Home | Path | Answers | Detail level |
|---|---|---|---|
| **Roadmap** | `ROADMAP_V8.md` | *What do I build next, and what's already built?* | Build-frontier; built work compresses to "what it is + key invariant + patch ref" |
| **Working agreement** | `read_first_dev.md` | *How do I work — the hard rules?* | Behaviors, enforced |
| **Patch log** | `patches/README_patches.md` | *How is this wired — anchors, functions, gotchas?* | Per-patch mechanics; reference only |
| **Concept docs** | `docs/concepts/*.md` | *What is this system, fully — the model and the why?* | The complete conceptual picture |

**The rule of thumb:** the roadmap holds the picture and the build frontier; the patch
log holds the wiring; **concept docs hold the model and the rationale.** If a fact is
needed to *build the next patch*, it belongs in the roadmap (high-level) with the
mechanics in the patch log. If a fact is needed to *understand the system deeply* —
why it's shaped this way, every edge case, the deferred questions — it belongs in a
concept doc. The roadmap then carries a one-line **pointer** to the concept doc
(see the §0.5 "Deep reference" line for context management as the model).

**No duplication of detail.** A concept doc is the single deep source; the roadmap
must not re-explain it, only point to it. When they appear to conflict, the
**roadmap wins on build-frontier facts** (what's built, what's next) and the
**concept doc wins on model facts** (how it actually works). If a model fact in the
roadmap drifts from the concept doc, fix the roadmap to point, not to restate.

---

## 2. INDEX

| Doc | Concept | Roadmap home | Status |
|---|---|---|---|
| [`context-management.md`](./context-management.md) | Context as curated short-term memory: the manifest, fold/evict/drop, the three removal levels, deletion ethics | §0, §0.1, §0.5, §2.2, §2.6, §8-A | manifest BUILT (237/237b); Inspector + cleanup NOT built |

*Planned extractions (not yet written — see §5):*
- `skill-system.md` — governed bracketed spans, `write_authority`, the shared
  `WRITE_TOOLS` gate, span attribution.
- `append-only-spine.md` — the event log, three streams, one `seq` clock, the
  overlay-not-mutation constitution + the deletion carve-out.
- `engineering-lessons.md` — probe-first debugging, one-algorithm-not-one-call-site,
  the hard-won traps; the "how we debug here" onboarding doc.

---

## 3. THE SKELETON (copy verbatim for every new concept doc)

```
# <Concept> — Concept Reference

> **What:** one sentence — the concept in plain language.
> **Roadmap home:** the V8 §refs this concept is governed by.
> **Code anchors:** file(s) + key functions an agent greps to find it.
> **Patches:** the patch numbers that built it (ranges OK).
> **Status:** what's built vs not, with patch refs.

---

## 1. ONE-PARAGRAPH ESSENCE
   What an agent needs if it reads nothing else. No lists — one dense paragraph.

## 2. THE MENTAL MODEL
   The concepts, named, with the load-bearing invariants. Use ### sub-anchors per
   named idea. This is the "how to think about it" section.

## 3. DATA SHAPE
   The contract: schema, fields, types, return shapes. Tables for field lists.
   This is what a consumer codes against.

## 4. THE ALGORITHM
   How it's computed, step by step. Name the ONE algorithm; flag any place a second
   would drift. Import/threading notes go here.

## 5. SEMANTICS & EDGE CASES
   The subtle behavior — the "why does it do X in case Y" forks, the known-benign
   things you must NOT "fix", the precise-language clarifications.

## 6. DESIGN DECISIONS & RATIONALE
   Settled choices and what they REJECT, each with its reason. This is the section
   that prevents re-litigating decided questions. Mark constitution-level items.

## 7. OPEN QUESTIONS
   Deferred decisions — each with WHERE it resolves (which phase/patch). Never a
   bare "TODO"; always "defer to X".

## 8. INTERACTIONS
   How this system touches every other system it shares state or invariants with.

## 9. VERIFICATION
   The runnable checks that PROVE the system works. Copy-pasteable commands.

## 10. GLOSSARY / POINTERS
   Terms defined once; the roadmap §refs and patch refs in one place.
```

---

## 4. STRUCTURE RULES (what makes these docs extractable)

1. **Fixed top-level headings.** Every concept doc uses exactly the `## 1`…`## 10`
   above, in that order, with those names. An agent can `grep "^## "` any doc and get
   the same ten-section map. Do not rename, reorder, or add top-level sections — put
   new material under the section it belongs to, as a `###` sub-anchor.

2. **The header card is mandatory** (What / Roadmap home / Code anchors / Patches /
   Status). It is the first thing read and the fastest triage: an agent learns *where
   the concept lives in code and the roadmap* before reading a word of body.

3. **Each `##` section is self-contained and opens with a one-line summary** so a
   grep-and-read of a single section makes sense without the rest of the file.

4. **`###` sub-anchors are the extraction unit.** Name them as findable phrases
   (`### 4.3 in_assembler — the reconcile guarantee`), not generic labels. An agent
   pulling "how is the token total reconciled" should land on a `###` that says so.

5. **Number the sub-anchors** (`### 4.2`, `### 4.3`) so cross-references are stable
   and a section can be cited precisely (the roadmap and patch log cite `§4.3`).

6. **Tables for contracts and field lists; prose for rationale.** Field/schema tables
   in §3; reasoning in prose in §5/§6. No bulleted essays.

7. **§6 records what a decision REJECTS, not only what it chose.** The value of the
   rationale section is stopping the re-litigation of settled questions — so name the
   rejected alternative and why.

8. **§7 never holds a bare TODO.** Every open question names where it resolves (a
   phase, a patch, a doc). A question with no resolution home is either a §6 decision
   in disguise or doesn't belong.

9. **§9 commands are copy-pasteable and real.** Use the project's actual invocation
   idiom (`PYTHONPATH=src python3 -c "…"`). A verification you can't run isn't one.

10. **Markdown only, plain.** No HTML, no framework. These are read in an editor, in
    the chat, and by grep — keep them portable.

---

## 5. ADDING OR UPDATING A CONCEPT DOC

**To add one:**
1. Copy the §3 skeleton into `docs/concepts/<kebab-name>.md`.
2. Fill the header card first (it forces you to locate the concept in code + roadmap).
3. Add a row to the §2 index here.
4. Add a one-line **pointer** in the roadmap section that owns the concept
   (the "Deep reference: … lives in `docs/concepts/<name>.md`" line), and ensure the
   roadmap only *points*, does not *restate*.

**To update one (the checkout discipline):** when a session changes a concept's
reality (a feature ships, a decision settles, an open question resolves), amend the
concept doc **in the same checkout** that amends the roadmap §4/§8 and the patch log —
all three move together. A concept doc that lags the roadmap becomes a lie, and the
whole point of a pillar of truth is that it isn't one. Per the working agreement §11:
amend in place, no new versioned files.

**Conflict rule (restated, because it matters):** roadmap wins on *build-frontier*
facts; concept doc wins on *model* facts. Fix the lagging one to defer to the other —
never let both carry the same detail independently.

---

## 6. WHY THIS EXISTS (the one-paragraph rationale)

The whole project history is handoffs asserting work that wasn't on disk — "a roadmap
is a CLAIM until verified." The same disease afflicts *understanding*: a concept
explained inline across §0, §2.2, §2.6, and three patches is a concept no one can
extract whole, and it drifts silently as the roadmap compresses built work to make
room for the frontier. Concept docs are the cure: the deep model lives in one
navigable, grep-addressable place; the roadmap compresses freely and just points; and
an agent opening a fresh session can pull the *complete* picture of any pillar without
reconstructing it from scattered fragments. One learned structure, many concepts,
nothing lost.
