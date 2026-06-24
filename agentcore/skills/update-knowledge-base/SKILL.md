---
name: update-knowledge-base
description: When the user asks to document a subsystem, capture findings from an investigation, or add or update a README_*.md or RESEARCH_*.md file in .dev_center/knowledge/. Also use this when you have just completed substantial research and want to propose recording it.
requires_confirmation: false
write_authority: write
---

# Update Knowledge Base

The project's `.dev_center/knowledge/` folder holds two kinds of file:

- **`README_<topic>.md`** — stable architectural reference. Subsystems,
  data models, design decisions, config formats. Should age well.
- **`RESEARCH_<topic>.md`** — investigation findings, gotchas,
  "I dug into X and discovered Y." Accumulates over time, less polished.

`FILE_REGISTER.md` in the same folder is the index. Every new doc gets a
row.

## When to use

- The user asks to "document" or "write up" a subsystem.
- The user asks you to update or rewrite an existing knowledge file.
- You have just finished significant research (3+ files read, non-trivial
  synthesis) and the findings would be useful next time.
- The user asks "where should I write this down?" about codebase knowledge.

Do NOT use this skill for one-off answers, trivia, or anything the user
will not want to read again.

## Decide: README or RESEARCH?

Ask yourself: *will this still be true in six months?*

- **Yes, and someone new to the codebase would want it** → `README_*.md`
- **Probably, but it's specific to a debugging session or a one-time
  investigation** → `RESEARCH_*.md`
- **Unclear** → ask the user before writing.

## Procedure

1. **Check what exists.** `read_file(".dev_center/knowledge/FILE_REGISTER.md")`
   to see the current index. `list_directory(".dev_center/knowledge")` to
   see actual files (the index can lag).

2. **Read the project map.** `read_file(".dev_center/agent_instructions.md")`
   — the Knowledge base index table tells you which topics are already
   covered. Avoid duplicating coverage.

3. **For a NEW doc:** propose the filename and a one-line summary to the
   user. Wait for confirmation unless the user already explicitly named
   the file. Then `write_file` with:
   - A clear title (matches the filename topic)
   - A short purpose statement (1–2 sentences) at the top
   - Sections with `##` headers
   - Code paths as inline code: `src/foo/bar.py`
   - Cross-references to other knowledge files where helpful

4. **For an EXISTING doc:** `read_file` it first. Use `apply_patch` or
   `replace_text` for surgical edits. Use `write_file` only when more
   than ~30% of the file changes.

5. **Update `FILE_REGISTER.md`.** Append one row:
   ```
   | README_foo.md | Short topic name | README |
   ```

6. **Update `agent_instructions.md` if needed.** The Knowledge base
   index table near the top should list every `README_*.md`. If you
   created a new one, add a row. Do not add `RESEARCH_*.md` rows there
   — research files are searchable but not indexed in the project map.

7. **Confirm.** One sentence: what was created or changed, and the path.

## Stop condition

You are done when the doc is written (or patched) and `FILE_REGISTER.md` —
plus `agent_instructions.md` for a new README — reflects it. Call
`end_skill("update-knowledge-base")` to release write authority.

## House style

- Prose over bullet lists when explaining concepts. Bullets are for
  enumerations.
- File paths are always relative to the project root.
- Tables are great for "X lives at Y" mappings.
- No marketing language. Write for the next person debugging at 2am.
- Cite file paths and line ranges when you can. `src/x.py:42-58` is more
  useful than "in the trainer module".

## What not to do

- Do not silently create knowledge files mid-task. Always offer first
  unless the user explicitly told you to write the doc.
- Do not paste large code blocks. Reference paths instead.
- Do not duplicate content across READMEs. Cross-reference.
- Do not write a RESEARCH file for something that's clearly architectural
  (and vice versa) just because the other is easier.
