---
name: shell-sed-edit
description: Surgical in-place file edits via sed in execute_bash. Use ONLY when the user asks for sed or for line-number/regex batch edits; otherwise prefer replace_text.
requires_confirmation: false
write_authority: shell
thinking: off
---
# Shell sed edit

Standard recipe — do NOT re-derive escaping rules per call.

## Instructions
1. Locate first: `grep -n "<short anchor>" <file>` (line numbers + exact text).
2. Build the substitution with `|` as delimiter. NEVER `#` (collides with
   markdown headings) and never `/` if the text contains paths.
3. Escape inside the MATCH side: `.` -> `\.` ; `|` must not appear (pick
   another delimiter). `(` `)` `~` `=` are literal in BRE — leave them.
4. Apostrophes inside a single-quoted bash string: close-escape-reopen,
   i.e. `inspector'\''s`.
5. Verify in the SAME call: `sed -i 's|OLD|NEW|' f && grep -n -A2 "<key new text>" f`.
   The grep output is ground truth — do not re-read the file afterwards.
6. Multi-line blocks are NOT sed territory — use replace_text instead.

## When NOT to use
- Exact single-block replacement -> replace_text (no escaping, loud miss).
- New file / >30% rewrite -> write_file.
