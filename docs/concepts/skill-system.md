# Skill System — Concept Reference

> **What:** A skill is a *governed, bracketed span* of the conversation — explicitly opened and
> closed — within which the agent operates under a declared authority level (read / write / shell)
> that is enforced by a hard tool gate, not a prompt promise.
> **Roadmap home:** ROADMAP_V11 §2 (skill settled decisions), §7 (invariants); READ_FIRST_CLAUDE §6.
> **Code anchors:** `core/skills.py` (`Skill` dataclass, `discover_skills`, folder-home glob
> `*/SKILL.md`); `core/tool_registry.py` (`UseSkillTool` sets `context['active_skill']`,
> `EndSkillTool` clears it); `core/ai_client.py` (the `## ACTIVE SKILL` injection — active + NONE
> branches; `active_skill_name` threading); `core/store_skills.py` (`skill_spans()` LIFO pairing,
> `record_skill_start`, `tool_result_ids_in_span` — extracted patch325; `skill_spans` table in
> `store_db` schema); `core/file_tools.py` (`_jail` read-only exemption — the gate mechanism);
> `ui_qt/assets/chat_render.js` (`startSkill` envelope); `ui_qt/components/skill_panel` (the
> Workshop Skill-log panel).
> **Patches:** 189–191 (governance + enforcement), 192 (folder homes + migration), 193/195 (spans +
> container + CSS), 194a–203 (skill-log panel + LIFO pairing), 204/213 (active-skill injection fix),
> 215/216 (scripts + name hard-fail), 217 (panel column persist); 325 (skill family extracted to
> `store_skills.py`); 270/271 (skill-body whole-turn dedup — see context-management §8.5).
> **Patches (last-verified):** patch451.
> **Status:** COMPLETE — the pillar is built (ROADMAP §4 DONE ledger). The skill family was
> extracted to `core/store_skills.py` (patch325) behind re-export shims (the store-decomposition);
> the `context-cleanup` skill (patch331) is the first dogfooded agent-curation skill authored on
> this system. New work would be additive (third-party install §7.1; Phase-F personalities-as-
> siblings §7.2). The skill-body dedup (270/271) addressed the ~98k re-injection bloat.

---

## 1. ONE-PARAGRAPH ESSENCE

A skill is **not a tool call** — it is a governed, bracketed *span*. The agent opens one explicitly
with `use_skill(name)` and closes it with `end_skill`; in between, a declared `write_authority`
("read" | "write" | "shell") governs what tools are permitted, and a `read` skill **blocks all
write/shell tools** through the same gate that enforces agent-mode — a HARD guarantee, not a prompt
request (more than Cursor offers). Skills live in folder homes (`<name>/SKILL.md`, no flat fallback)
with read-only `references/` siblings and project-local-only `scripts/`. The span rides the
append-only event spine as `skill_start`/`skill_end` event types (no new spine table; a `skill_spans`
detail table carries name/authority/path), paired LIFO. The active skill is **authoritative from the
spine and re-injected into the prompt every turn** as a `## ACTIVE SKILL` line — the model trusts
that injected line, never its own prior narration, which can survive a fold.

---

## 2. THE MENTAL MODEL

### 2.1 Span, not call
A tool call is a point event; a skill is an *interval*. Everything the agent does between `use_skill`
and `end_skill` happens "inside" the skill — governed by its authority, attributed to its span,
rendered inside its envelope. The span is the unit of governance, attribution, and display.

### 2.2 Explicit invocation, no heuristics
`use_skill(name)` opens; `end_skill` closes. A skill defines its OWN stop-condition in its body; the
Workshop panel can force-fold a stuck span; there are **NO auto-close heuristics**. Deliberate —
heuristic close was rejected (§6.1).

### 2.3 `write_authority` is a hard guarantee
Three levels, declared in the skill's frontmatter (validated on load with a warn-and-default-to-`read`
on bad input):
- **read** — blocks all write/shell tools while active.
- **write** — file writes permitted.
- **shell** — shell execution permitted.
The block is enforced by the **same gate** that enforces agent-mode — one enforcement point, two
callers (§4.2). A read skill's lock survives turn-rebuild because the active skill is re-seated from
the spine.

### 2.4 Folder homes only
`<name>/SKILL.md` — the skill's name comes from the folder; there is **no flat-file fallback**.
`references/` is a read-only sibling, loaded on demand. `scripts/` is **project-local only**: built-in
skills live outside the `/workspace` mount, so they get references but not runnable scripts; a built-in
that needs a script is copied into the project (`has_scripts` gated on `source == "project"`).

### 2.5 Active state is spine-authoritative, injected per turn
The model is told, every turn, which skill is active via a `## ACTIVE SKILL` prompt line (an explicit
NONE line when none is active). This is recomputed from the spine each turn, **never stored** in the
prompt history — because a compaction can fold the `skill_start` raw turn away, and the model would
otherwise trust stale "already active" narration (the patch-213 gamebreaker; §5.3).

---

### 2.6 Thinking routing rides the span (387/388)
A skill's frontmatter may declare `thinking: on|off`. On `use_skill` the router
sets per-request enable_thinking and (for off) a non-thinking sampling preset;
`end_skill` restores normal sampling via the `_skill_sampling` flag. Routing
fires ONLY on use_skill - bare edits still think. VERIFIED live 2026-06-10:
zero thinking blocks inside both a shell-sed-edit and a text-edit span; the
blocks before use_skill (deciding to enter) and after end_skill (restored) are
expected. Procedural skills (shell-sed-edit, text-edit, onboarding family)
declare `thinking: off`; investigative ones stay `on`.

---

## 3. DATA SHAPE

### 3.1 The `Skill` dataclass (`core/skills.py`)
| field | type | meaning |
|---|---|---|
| `name` | str | from the folder name |
| `description` | str | frontmatter |
| `requires_confirmation` | bool | gate a confirmation before the skill acts |
| `write_authority` | str | "read" \| "write" \| "shell" (default "read") |
| `has_references` | bool | sibling `references/` dir present |
| `has_scripts` | bool | sibling `scripts/` dir present AND `source == "project"` |
| `script_paths` | list | project-local runnable script paths (patch210) |
| `thinking` | str | "on" \| "off" (387) - span-scoped thinking routing (s2.6) |
| `warnings` | (carried) | soft-validation messages |

### 3.2 The `skill_spans` table (`store_db` schema)
Detail row hanging off the `skill_start` spine event (patch194a): `event_id PK` (the skill_start
event) · `name` · `write_authority` · `relative_path`. The matching `skill_end` stays a **bare spine
event**; `skill_spans()` pairs them.

### 3.3 The span as returned by `skill_spans(session_id)` (`store_skills.py`, patch325)
`{event_id, name, write_authority, relative_path, from_seq, to_seq|None, active}`. An open span (a
`skill_start` with no later `skill_end`) has `to_seq=None, active=True`. Pure read over the spine;
never raises (`[]` on error).

### 3.4 Active-skill context key
`context['active_skill']` holds the live `Skill` object (set by `use_skill`, cleared by `end_skill`).
`options['active_skill_name']` threads the name into the prompt builder.

---

## 4. THE ALGORITHM

### 4.1 Discovery (`discover_skills`, `core/skills.py`)
Walks folder homes: built-in default dir then the project dir, each `sorted(glob("*/SKILL.md"))`.
Frontmatter parsed; `write_authority` lowercased and validated — invalid → warn + default `read`.
`has_scripts` requires `source == "project"`. (Frontmatter uses a deliberate constrained `key: value`
parser, not `yaml.safe_load` — it degrades rather than throws; a design choice, not debt.)

### 4.2 The ONE enforcement gate
A `read` skill blocks write/shell tools through the **same gate** that enforces agent-mode — one point,
two callers. On disk this is the `file_tools._jail` read-only exemption combined with the
`agent_mode`/`write_authority` checks. **Anchor caveat (ROADMAP §11 "roadmap is a claim"):** the
roadmap names this gate `WRITE_TOOLS`, but there is **no literal `WRITE_TOOLS` constant on disk** — the
mechanism is the `_jail` + `agent_mode`/`write_authority` path. Treat "the WRITE_TOOLS gate" as the
*concept name*, not a grep target. (`grep -rn WRITE_TOOLS src/dev_center` → expect NONE.)

### 4.3 Span lifecycle on the spine
`use_skill` → appends a `skill_start` session event and writes the `skill_spans` detail row in the SAME
txn (`record_skill_start`) → sets `context['active_skill']`. `end_skill` → appends a bare `skill_end`
event + clears the context key. Execution mode is **sequential** ("mutates `context['active_skill']`;
must not race").

### 4.4 LIFO pairing (`skill_spans()`, `store_skills.py`)
Read all `skill_start`/`skill_end` events on the session stream in seq order; push a start onto a stack,
a `skill_end` closes the **most-recent open start**. This is the same pairing the manifest's skill-span
attribution uses (context-management §4.6).

### 4.5 Per-turn active-skill injection (`ai_client.py`)
Each turn, read `options['active_skill_name']` (sourced from the live `context['active_skill']`). Inject
`## ACTIVE SKILL …` (the active body/authority) or the explicit `## ACTIVE SKILL\nNONE …`. Recomputed
every turn.

---

## 5. SEMANTICS & EDGE CASES

### 5.1 A drop/fold must not orphan a span
When a user drops a turn range, the drop **snaps OUTWARD** to swallow any overlapping
`skill_start..skill_end` (`set_turn_status_range`), so a drop can't split a span or orphan an
`end_skill` result on reload. Skill spans and the user-drop axis interact exactly here.

### 5.2 `references/` vs `scripts/` asymmetry
`references/` loads for any skill (built-in or project). `scripts/` only exists for project skills
(`has_scripts` gated on `source == "project"`) — built-ins are outside the `/workspace` mount and cannot
expose runnable scripts. A built-in needing a script is copied into the project.

### 5.3 The active-skill gamebreaker (why injection is spine-sourced)
The first debug-channel consumer: the model trusted stale "already active" narration over reality. Root
cause — a compaction folded the `skill_start` raw turn away mid-span, so the prompt no longer contained
the open. Fix: the per-turn, spine-sourced `## ACTIVE SKILL` injection (patch213). The model trusts the
injected line, never its own prior narration.

### 5.4 Re-seating the lock across turn-rebuild
The active skill is re-seated from the open span (`skill_spans()` filtered to `active`) so the
`write_authority` lock survives a turn-rebuild — the lock is a property of the spine state, not of an
in-memory flag a rebuild could drop.

### 5.5 Skill bodies dedup on re-injection (the ~98k fix)
`use_skill` re-injects the full `SKILL.md` body each call; with no supersession, identical bodies
accumulated (~98k tokens observed). The skill-body whole-turn dedup (270/271/270b) supersedes the prior
identical body at the re-injection seam, span-aware (no bare-result orphan — the 239 mistake reverted
248), lossless and idempotent. Reuses the manifest's exact-dup hash signal (context-management §8.5).

---

## 6. DESIGN DECISIONS & RATIONALE

### 6.1 Explicit invocation beats heuristics (constitution-level for skills)
`use_skill`/`end_skill` are explicit; the skill defines its own stop-condition; the panel can
force-fold. **Rejected:** auto-close heuristics — a heuristic close is exactly the kind of system guess
that desyncs from the user's intent and from the spine.

### 6.2 `write_authority` is enforcement, not a prompt promise
The lock runs through the real tool gate, so a `read` skill *cannot* write even if the model "decides"
to. **Rejected:** trusting the model to honor a prompt-stated read-only contract — a prompt promise is
not a guarantee; the gate is.

### 6.3 One gate, two callers
The skill `write_authority` block and the agent-mode block share **one** enforcement point.
**Rejected:** a second, skill-specific gate — under the ROADMAP §6 invariant (one algorithm, not two;
two gates drift). (ROADMAP §7 lists the single skill/agent gate as a must-not-regress invariant.)

### 6.4 Folder homes, no flat fallback
Name from folder; `references/` sibling; project-only `scripts/`. **Rejected from Cursor:** bundled
runnable scripts as default, path globbing, GitHub install. The 338-skill alirezarezvani repo is a
SUPPLEMENT; steal `skill-security-auditor` only if third-party skills are ever installed.

### 6.5 Spans ride the spine; no new spine table
`skill_start`/`skill_end` are event TYPES on the session stream; only a `skill_spans` *detail* table is
added. **Rejected:** a standalone span table as the source of truth — the append-only spine is the one
timeline (append-only-spine §6.6), and a span is just a bracketed pair of spine events.

### 6.6 Active state recomputed, never stored
The `## ACTIVE SKILL` line is recomputed per turn from the spine. **Rejected:** storing the
active-skill line in prompt history — a fold can remove the `skill_start` turn, leaving stored
narration that lies (§5.3).

---

### 6.7 Skills are entered ONLY via use_skill (core.md, patch405)
**Decision:** the agent acts on a skill body only inside its span - core.md now
states that reading a SKILL.md via read_file does NOT activate governance, and
use_skill is the sole entry. **Rejected:** the pre-span core.md instruction to
read_file the body and act on it (ungoverned: no gate, no attribution, no
thinking routing). 405 also added: one closing reply after end_skill (no
double-confirm), and the rule-4 intent carve-out (requested state already
holds / ambiguous target -> ask, never guess a write - the live trace's silent
reverse-translation was the trigger).

## 7. OPEN QUESTIONS (deferred — with where they resolve)

### 7.1 Third-party skill install — not built
Only if third-party skills are ever installed: port `skill-security-auditor` from the alirezarezvani
supplement. No install path today (GitHub install was rejected, §6.4).

### 7.2 Personalities as skill SIBLINGS — Phase-F (ROADMAP §8-F1)
The Phase-F chat/tutorial mode wants selectable "personalities" managed *like* skills (`.md` +
frontmatter) but in a SEPARATE registry, carrying NO `write_authority` (voice shaping is a different
concern from a governance span). Sibling to, not part of, the skill system. `agent_mode` already threads
through the manifest in anticipation. Needs a design pass.

### 7.3 `WRITE_TOOLS` naming — reconcile roadmap to disk
The roadmap names the gate `WRITE_TOOLS`; the disk mechanism is `file_tools._jail` +
`agent_mode`/`write_authority`. Either rename the disk path to match or correct the roadmap's name.
Recorded so the next session doesn't grep for a nonexistent constant (§4.2).

### 7.4 The Skills ↔ Token-Inspector discrepancy — ROADMAP §9 cluster
The Skill-log panel and the Inspector's skill grouping share ONE span model but two lenses that
disagree ("N skills used vs 14 turns" not reconciling; no per-span tokens in the inspector). Owed: group
the Skill-log per name (collapsible, active pinned above), make the inspector skill group expandable into
spans sharing the span model, cross-panel click-to-highlight. Root: one model, two lenses — unify the
model, keep the lenses. (Driven by USER_TODO #39/#43/#44.)

---

## 8. INTERACTIONS

### 8.1 With the append-only spine
Spans are spine events; pairing is LIFO over `seq`. The skill system adds no mutation — open and close
are appends, attribution is a read. (See `append-only-spine.md`.)

### 8.2 With context management
The context manifest tags each turn with its owning `skill_span` (context-management §4.6, same LIFO
pairing). Skill BODIES re-injected by `use_skill` are deduped at the re-injection seam (§5.5;
context-management §8.5).

### 8.3 With the user-drop axis
Drops snap outward around spans so they can't orphan an `end_skill` (§5.1).

### 8.4 With the debug channels
The `skill` channel traces use_skill/end_skill + span open/close. The active-skill fix (§5.3) was the
channel system's first consumer.

### 8.5 With the render layer
`startSkill(name, writeAuth)` (`chat_render.js`) draws the governance envelope: read = slate, write =
amber; 🧩 envelope, ⚙️ nested tools. The Workshop "Skill log" panel shows per-span
name/authority/files/tools with force-fold + persisted column widths (patch217).

### 8.6 With the cleanup pillar (dogfooding)
The `context-cleanup` skill (patch331, `write_authority: read`) is the first agent-curation skill
authored ON this system — it curates the chat log via `drop_turns`/`collect_dropped` while a `read`
skill blocks the write gate, exactly the guarantee wanted while it reasons over the manifest
(context-management §6.6).

---

## 9. VERIFICATION (runnable; from the project root, `PYTHONPATH=src`)

### 9.1 Discovery + folder homes (no flat fallback)
```
PYTHONPATH=src python3 -c "
from pathlib import Path
from dev_center.core.skills import discover_skills
sk = discover_skills(Path('.'))
print(len(sk), 'skills')
for s in sk: print(' ', s.name, '| auth=', s.write_authority, '| refs=', s.has_references, '| scripts=', s.has_scripts)"
```

### 9.2 Spans pair LIFO + report authority
```
PYTHONPATH=src python3 -c "
from dev_center.core.session_store import skill_spans
for sp in skill_spans('qt_session'):
    print(sp['name'], sp['write_authority'], sp['from_seq'], sp['to_seq'], 'active' if sp['active'] else '')"
```

### 9.3 Active-skill injection present (both branches)
```
grep -n 'ACTIVE SKILL' src/dev_center/core/ai_client.py
```
Expect two hits: the active line and the explicit NONE line.

### 9.4 The gate is one point (sanity: no second WRITE_TOOLS constant)
```
grep -rn 'WRITE_TOOLS' src/dev_center
```
Expect NO hits — confirms the gate is the `_jail`/`agent_mode` mechanism, not a separate constant
(§4.2 caveat).

---

## 10. GLOSSARY / POINTERS

- **span** — the interval between `skill_start` and `skill_end`; the unit of
  governance/attribution/display.
- **write_authority** — read | write | shell; the declared tool-permission level.
- **the gate** — the single enforcement point (`file_tools._jail` + `agent_mode`/`write_authority`);
  the roadmap calls it `WRITE_TOOLS` (a concept name, not a literal — §4.2).
- **folder home** — `<name>/SKILL.md`; name from the folder; no flat fallback.
- **`## ACTIVE SKILL`** — the per-turn, spine-sourced prompt line; never stored.
- **force-fold** — the Workshop panel's manual span-close for a stuck skill.
- **Roadmap §refs:** §2 (skill settled decisions), §7 (invariants), §8-F1 (personalities),
  §9 (Skills/Inspector cluster).
- **Patch refs:** 189–191 governance · 192 folder homes · 193/195 spans+CSS · 194a–203 panel+LIFO ·
  204/213 active-skill fix · 215/216 scripts+name hard-fail · 217 column persist · 325 store_skills
  extraction · 270/271 skill-body dedup.


## Addendum - agent AUTHORS, never ENACTS (patch451, appended at that checkout)

The agent may draft skills via `propose_skill` (a WRITE_TOOL): the draft lands
in `.dev_center/pending_skills/<name>/SKILL.md`, loader-INERT by location
(`discover_skills` walks only the default and project `skills/` dirs) and
sandbox-reachable only through a deliberate `is_policy_bearing` carve-out for
that one staging dir (the jail check still applies; bash writes into staging
remain BASH_POLICY_TOKENS-blocked - the tool is the single sanctioned path).
Install is HUMAN-ONLY: `skills.install_pending_skill` moves the folder into the
live skills dir and marks the `pending_tasks kind='skill_install'` row done.
Rationale: a SKILL.md body is stored prompt-injection surface - human approval
is required even for read-only skills (ROADMAP s2). Loader fact worth knowing:
a SKILL.md without a `description:` frontmatter key is skipped with a warning.
