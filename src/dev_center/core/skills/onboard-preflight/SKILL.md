---
name: onboard-preflight
description: Analyze the codebase to verify it contains recognizable source files or manifests before beginning full onboarding. Use this as Phase 0 to ensure the project isn't empty.
requires_confirmation: false
write_authority: read
---

# Onboard — Phase 0: Pre-Flight Analysis

Goal: verify that this directory actually contains a codebase and give
the user a fast summary before they commit to the full onboarding phases.

This phase is strictly read-only. Do not write or edit any files.

## Procedure

1. **Scan the root directory.** `list_directory()` to see what is here.

2. **Look for manifests.** If you see files like `package.json`,
   `requirements.txt`, `pyproject.toml`, `Cargo.toml`, `go.mod`, or
   `docker-compose.yml`, read them to identify the stack. Read in
   parallel where possible.

3. **Look for source code.** If you see directories like `src/`, `app/`,
   `lib/`, `frontend/`, or `backend/`, run a fast non-recursive
   `list_directory("<folder>")` on one or two of them to confirm they
   contain code.

4. **Report back.** Summarize your findings in 3–5 bullet points:
   - What stack/language appears to be used?
   - Does the codebase look populated, or mostly empty?
   - Any obvious red flags (e.g., this is just a folder of images, or
     it is completely empty)?
   - Any README/code mismatch worth flagging early?

5. **Handoff.**

   If the directory looks like a valid codebase:
     "The project looks ready. I suggest running **Phase 1 (Generate
     project map)** next."

   If the directory looks empty or invalid:
     "This directory appears empty or lacks standard code files. Verify
     you selected the correct project path. You can still run **Phase 1**
     to scaffold from nothing, or re-run **Pre-flight** after fixing the
     path."

## Stop condition

You are done after step 5. Do not start filling in
`agent_instructions.md` — that is Phase 1's job. Call
`end_skill("onboard-preflight")` once you have reported back.

## What not to do

- Do not write or modify any file.
- Do not read source files beyond what's needed to identify the stack.
- Do not propose context presets or knowledge docs.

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
