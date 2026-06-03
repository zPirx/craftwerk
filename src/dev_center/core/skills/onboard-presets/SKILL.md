---
name: onboard-presets
description: Propose context presets (saved file selections in .dev_center/context/) grouping related files by subsystem. Use this as phase 3 of project onboarding, or any time the codebase has grown and the existing presets miss new files.
requires_confirmation: true
write_authority: write
---

# Onboard — Phase 3: Context Presets

Goal: produce a useful starter set of context presets so the user can
load a coherent slice of the codebase into the IDE with one click.

Phase 3 is **interactive** — propose the presets, the user accepts or
edits, then you write them. Phase 3 is also repeatable: run it again
after the codebase has grown to add or refresh presets.

## Stop condition

You are done when:
- A small set (3–8) of context presets covers the major subsystems.
- Each preset is small enough to fit in a working context (<30 files
  typical, <60 maximum).
- The user has confirmed each preset before it was written.

When the presets are written and verified, call `end_skill("onboard-presets")`
to release the write authority — do not hold the span open across unrelated work.

## Procedure

1. **Read the project map and existing presets.**
   `read_file(".dev_center/agent_instructions.md")` and
   `list_context()`. If presets already exist, treat this as a refresh —
   propose additions or revisions, do not duplicate.

2. **For each subsystem in the Layout table, propose a preset.** Aim
   for:
   - Topic-focused presets — "Trainer", "API routes", "Frontend Workshop"
   - Cross-cutting presets where useful — "Config schema everywhere",
     "All entry points"
   - One "everything in subsystem X" preset per subsystem, defined by
     a glob pattern rather than an explicit file list.

3. **Use patterns when the set is open-ended.** A preset JSON has both
   `files` (explicit paths) and `patterns` (globs). Prefer patterns for
   subsystem-wide selections so the preset stays accurate as files are
   added:
   - `"patterns": ["src/training/**/*.py"]`
   - `"patterns": ["frontend/src/components/**/*.tsx"]`
   - `"files": ["src/main.py", "src/config.py"]` — for an exact pair.

4. **Propose to the user.** Before writing, list each proposed preset:
   ```
   Proposed presets:
   1. Trainer — patterns: ["src/training/**/*.py"] — ~12 files
   2. API routes — patterns: ["apps/api/routes/**/*.py"] — ~8 files
   3. ...
   Reply with any names to remove, rename, or modify. Otherwise I will
   write all of them.
   ```

5. **Wait for the user's reply.** Adjust the list if asked.

6. **Write the JSON files.** For each accepted preset:
   `write_file(".dev_center/context/<folder>/<name>.json", ...)` with:
   ```json
   {
     "name": "Trainer",
     "files": [],
     "patterns": ["src/training/**/*.py"]
   }
   ```
   Use subfolders only when 6+ presets exist and a natural grouping
   applies (`backend/`, `frontend/`). Otherwise flat in
   `.dev_center/context/`.

7. **Verify with `list_context()`.** Each preset should show the
   expected file count. A pattern that resolves to zero files is wrong;
   fix it.

8. **Confirm.** One sentence: number of presets created, plus a
   suggestion that the user load one to test it.

## Pattern reference

Patterns are globs by default:
- `*` — matches anything except `/`
- `**` — matches anything including `/` (zero or more full segments)
- `?` — single character not `/`
- Prefix `re:` to use a regex instead.

Examples:
- `src/**/*.py` — every Python file under src, any depth
- `src/agents/*.py` — Python files directly in src/agents, no descent
- `re:.*_test\.py$` — regex matching test files

`{a,b}` brace expansion is NOT supported. Use multiple patterns.

## What not to do

- Do not write presets without confirmation. This skill is
  `requires_confirmation: true` for that reason.
- Do not create one preset per file. Presets are file *groups*.
- Do not create presets larger than ~60 files — they overflow the
  agent's context window when loaded.
- Do not invent presets for subsystems that do not exist in the
  Layout table.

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
