---
name: onboard-knowledge
description: Produce or refresh README_*.md files in .dev_center/knowledge/ for each major subsystem identified in agent_instructions.md. Use this as phase 2 of project onboarding, or any time a subsystem has been refactored and its documentation is stale.
requires_confirmation: false
write_authority: write
---

# Onboard — Phase 2: Knowledge Base

Goal: produce one `README_<topic>.md` per major subsystem listed in
`agent_instructions.md`'s Layout table. This is the **deep** pass —
use research mode if it is enabled.

Phase 2 is repeatable per-subsystem. Run it on the whole project the
first time; re-run on individual subsystems as they evolve.

## Stop condition

You are done when:
- Every subsystem in the Layout table has a `README_<topic>.md` in
  `.dev_center/knowledge/`.
- `FILE_REGISTER.md` indexes them all.
- The Knowledge base index table in `agent_instructions.md` lists
  each README.

Time budget: 4–8 tool calls per subsystem. If a subsystem needs more,
write what you have and add `_(needs deeper investigation)_` markers.

When every subsystem README is written and indexed, call
`end_skill("onboard-knowledge")` to release write authority.

## Procedure

1. **Read the project map** once at the start:
   `read_file(".dev_center/agent_instructions.md")`. You will work
   from its Layout table.

For **each subsystem** in that table:

2. **Survey the subsystem.**
   `list_directory("<subsystem_path>", recursive=False)`. Pick the 2–4
   most important entry points (look for `main.py`, `app.py`,
   `__init__.py`, `index.ts`, `mod.rs`, `routes.py`, or files named
   after the subsystem itself).

3. **Read entry points in parallel** — up to 6 reads per turn. For large
   files (>500 lines), use `line_start`/`line_end` to skim the top.

4. **Identify the public surface.** What does this subsystem expose?
   What does it depend on? What is the data model? What patterns repeat?

5. **Draft the README** using this structure:
   ```
   # <Subsystem Name>

   <One-paragraph purpose statement.>

   ## Layout
   <Bullet list of key files, one line each, with path and role.>

   ## Public surface
   <What other parts of the codebase import from here.>

   ## Key concepts
   <2–5 short sections on data models, patterns, conventions.>

   ## Gotchas
   <Anything that would surprise a new contributor. Optional.>
   ```

6. **Write the file.**
   `write_file(".dev_center/knowledge/README_<topic>.md", ...)`. Use
   lowercase with underscores for `<topic>` (matches the convention).

7. **Update the index.** Append a row to `FILE_REGISTER.md`:
   ```
   | README_<topic>.md | <short description> | README |
   ```

8. **Update the project map.** When all READMEs are done, edit the
   Knowledge base index table in `agent_instructions.md` to list
   them. Use `replace_text` for surgical edits.

9. **Confirm and hand off.** One sentence: count of READMEs written,
   plus a suggestion to run the Generate Presets phase next.

## House style

- Prose over bullets for concepts. Bullets are for enumerations.
- Cite file paths and line ranges: `src/x.py:42-58`.
- No large code blocks — reference paths instead.
- Cross-reference other READMEs: "See `README_engine.md` for the
  ruleset interface."
- Write for the next person debugging at 2am.

## What not to do

- Do not read every file in a subsystem. Pick entry points.
- Do not duplicate content across READMEs. Cross-reference.
- Do not create `RESEARCH_*.md` files here — those are for accumulated
  findings, not onboarding.
- Mark uncertain areas `_(needs deeper investigation)_` and move on.

## Path conventions

All path arguments to tools (`read_file`, `list_directory`, `write_file`,
`search_file_content`, etc.) are relative to the **project root** - the
directory the user opened in the picker. They are NEVER relative to your
previous listing, never relative to wherever skill files live on disk,
and never absolute (except for built-in skill paths emitted in the catalog).

When `list_directory("src")` returns `src/dev_center` in its output, the
next call is `list_directory("src/dev_center")` - NOT
`list_directory("src/src/dev_center")`. The listing output already
includes the prefix.

If you are unsure, prefer a shorter path. The tool will return a clear
"Not found" error with a suggestion if you duplicated a segment.
