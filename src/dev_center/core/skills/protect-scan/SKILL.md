---
name: protect-scan
description: Scan the project tree for secret-bearing files (.env, keys, credentials, token files) and protect them via the deny-list BEFORE they can ever enter context. Use on onboarding, after a hard reset, or when the user asks to audit the project for secrets.
requires_confirmation: false
write_authority: read
thinking: on
---
# Protect scan

Walk the project for files that LOOK like they hold secrets and protect each
via `protect_paths` (one-way: you can only TIGHTEN the deny-list; removal is
human-only). This is a READ-AUTHORITY skill - protect_paths is deliberately
allowed because it only adds protection.

## Instructions

1. Shape pass - search for the known secret-shaped names (do NOT open them):
   `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `id_ed25519*`,
   `*credential*`, `*secret*`, `*token*`, `*.p12`, `*.pfx`, `.netrc`,
   `.npmrc`, `.pypirc`, and any directory named `secrets/`, `keys/`,
   `credentials/`, `.ssh/`.
2. For every hit: call `protect_paths` with the pattern and a one-line reason
   naming the shape that matched. Prefer protecting a whole directory over
   listing its files. "Already protected" responses are fine - never retry.
3. Entropy peek - ONLY for ambiguous small config files (`.json`, `.yaml`,
   `.toml`, `.ini` under ~5 KB that names suggest could hold keys): read the
   file; the boundary redaction will replace any secret with
   [REDACTED:<hash>] before you see it. If redaction tags appear in the
   output, protect that file too.
4. NEVER read a file from step 1's shape list to "verify" - the shape IS the
   verdict. Reading it is exactly the leak this skill prevents.
5. Finish with ONE summary: protected patterns + reasons, ambiguous files
   checked, anything you recommend the human review. Then `end_skill`.

## Stop condition

The tree walk is complete and every hit is protected or reported. One pass -
do not re-walk.
