---
name: text-edit
description: Translate, rewrite, reword, or reformat a SPECIFIC paragraph, section, or fragment of an existing text/markdown file. Use for localized prose edits; NOT for code logic and NOT for whole-document rewrites.
requires_confirmation: false
write_authority: write
thinking: off
---
# Text edit — surgical fragment rewrite

Standard recipe for "translate/rewrite paragraph X" tasks.

## Instructions
1. Locate the fragment: `search_file_content` or `grep -n "<heading or first words>"`.
   If the fragment is already visible in context (a prior read), do NOT re-read.
2. Produce the new text DIRECTLY in the `replace_text` arguments — old = the exact
   current fragment, new = the rewritten/translated fragment. Do not draft the
   result anywhere else first.
3. The tool's changed-region echo IS the verification. Do not re-read the file.
4. One fragment = one replace_text call. Multiple fragments = multiple calls,
   top-to-bottom.

## When NOT to use
- Whole-file restructure or >30% rewrite -> write_file.
- Line-number/regex batch edits the user asked for via sed -> shell-sed-edit.
- Code logic changes -> normal agent mode (this skill is prose).

## Stop condition
The requested fragments are replaced and echoed. Call `end_skill("text-edit")`.
