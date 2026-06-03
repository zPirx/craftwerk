---
name: onboard-map
description: Produce or refresh the Project Map section of agent_instructions.md — layout table, terminology, project conventions. Use this as phase 1 of project onboarding, or any time the project's top-level structure has changed and the map is stale.
requires_confirmation: false
write_authority: write
---

# Onboard — Phase 1: Project Map

Goal: produce or refresh `agent_instructions.md` so it accurately
describes the project's layout, terminology, and house conventions.

This is the **shallow, fast** phase. Deep documentation per subsystem
comes from `onboard-knowledge`. Context-preset generation comes from
`onboard-presets`.

Phase 1 is repeatable — re-run it any time the project's top-level
structure changes.

## Stop condition

You are done when:
- The Layout table reflects the actual top-level structure.
- The Terminology section either lists project-specific terms or is
  explicitly empty with a one-line note.
- The Project conventions section lists obvious house rules or is
  explicitly empty.
- The Current focus section is left as a placeholder for the user
  (do not invent content for it).

When the map is written, call `end_skill("onboard-map")` to release write
authority before handing off to the knowledge phase.

Time budget: aim for under 8 tool calls. If you need more, stop and ask.

## Procedure

1. **Read the existing file.**
   `read_file(".dev_center/agent_instructions.md")` to see what is
   already there. If it is still the scaffold template (italic
   `_Fill in..._` placeholders), you are doing a fresh fill. Otherwise
   you are refreshing — preserve user-authored content where possible.

2. **Map the top level.**
   `list_directory()` for the project root. For each top-level folder
   that is not `.dev_center/`, `.git/`, `node_modules/`, `venv/`, or
   similar, decide what it is:
   - Source roots (`src/`, `lib/`, `app/`, `apps/`) — if you see a source
     root, use `list_directory("<folder_name>", recursive=False)` to see
     what languages/frameworks live directly inside it.
   - Frontend (`frontend/`, `web/`, `client/`) — note the framework if
     `package.json` exists.
   - Tests (`tests/`, `test/`, `spec/`) — note the framework.
   - Config (`configs/`, `presets/`, `etc/`) — note the format.
   - Documentation (`docs/`) — leave for phase 2.
   - Build outputs (`dist/`, `build/`, `target/`) — skip.

3. **Detect tech stack** by reading the standard manifest files in
   parallel (only the ones that exist):
   `pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`,
   `requirements.txt`, `README.md`.

   *Reality Check:* Code is truth; READMEs are often outdated or copied
   from other projects. If the README claims it is an RL backend but you
   only see React/Vite frontend code, trust the code. Do not hallucinate
   architecture based on a stale README.

   *Reality Check:* Code is truth; READMEs are often outdated or copied
   from other projects. If the README claims it is an RL backend but you
   only see React/Vite frontend code, trust the code. Do not hallucinate
   architecture based on a stale README.

4. **Look for terminology collisions.** Especially watch for project-local
   meanings of: `preset`, `context`, `config`, `agent`, `skill`,
   `service`. These collide with Dev Center concepts and confuse the
   agent if not disambiguated. Add a row to Terminology for each one
   you find.

5. **Spot the obvious conventions.** From the root listing and the
   manifests you can usually detect:
   - "All endpoints live in X" (single routes folder)
   - "Tests mirror the source tree"
   - "Migrations are immutable"
   - Component-registry or plugin patterns (a single registry file)

   Add 2–4 rules at most. Do not invent conventions you cannot verify.

6. **Write the file.**
   `write_file(".dev_center/agent_instructions.md", ...)` with the
   populated map. Keep the section structure of the scaffold.

7. **Confirm and hand off.** One sentence: what you wrote, plus a
   suggestion to run the Generate Knowledge phase next.

## House style

- Layout table rows are short. Three to ten total.
- Notes column is one phrase: "FastAPI + Uvicorn", not a sentence.
- Pick the top level only — do not list every subdirectory.
- If something is unclear, write `_(unclear — verify)_` rather than
  inventing.

## What not to do

- Do not read source files in this phase. Phase 2 reads source.
- Do not create knowledge files. Phase 2 creates those.
- Do not propose context presets. Phase 3 proposes those.
- Do not add sections beyond what the scaffold provides.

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
