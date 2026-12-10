# Security & the Sandbox Jail

Craftwerk's agent can read, write, and run code. This page explains the
mechanics that bound what it can touch — what is enforced in code today, and
what is planned. The design principle throughout: **prompt discipline is not
enforcement.** The agent is not asked to behave; it is structurally prevented
from misbehaving.

## The one gate

Every tool call the agent makes — file writes, patches, shell commands —
passes through a single checkpoint (`ToolRegistry.execute`) before anything
executes. All restrictions below live at this one point. There is no second
gate anywhere, by rule: one enforcement point means one place to audit, one
place that can't be bypassed by a forgotten code path.

The gate stacks four checks, in order:

1. **Agent mode.** In `ask` or `plan` mode, all write tools are blocked.
2. **Skill authority.** A skill activated with `write_authority: read` blocks
   all write tools for as long as its span is open.
3. **Sandbox policy** (this page's subject).
4. **Hooks** (extension callbacks may cancel or modify a call).

## The sandbox jail (enforced)

When a session runs jailed — the default for every agent session — the policy
layer inspects each write/shell call's arguments *before execution* and
decides by precedence:

1. **Policy-bearing files: always denied.** Files that *define* the agent's
   privileges can never be written by the agent, regardless of any other
   setting: every `SKILL.md` anywhere, the `.agentkern/skills/` tree,
   `.agentkern/ignore`, `.agentkern/agent.json` and `.agentkern/config.json`. These
   patterns are constants in code — not a list on disk, not a database flag —
   so there is nothing the agent could edit to weaken them. This closes the
   self-escalation loop: a skill's `write_authority` is plain text in its
   frontmatter, and without this rule an agent could simply rewrite a skill
   file to grant itself shell access.
2. **Jail roots: allowed.** Writes inside the configured jail directories
   pass through. Per-project setting `jail_roots` in `.agentkern/agent.json`
   (itself policy-bearing — the jail config cannot be loosened by the jailed).
   Unset means only `test_agent/` and `.agentkern/` are writable.
3. **Everything else: denied.** No write ever lands outside the project root.

Shell commands get pattern inspection on top: `rm -rf`-class deletions,
`git reset --hard`, force-pushes, and device-destructive commands are blocked,
as is any mutating command that names a policy-bearing path (you cannot
`sed -i` a SKILL.md from bash either).

A blocked call returns a visible tool error —
`Blocked by sandbox policy [rule]: reason` — in the chat, so refusals are
never silent.

## One-way ratchets (design rule)

Protection only tightens automatically; it loosens only through you.

- The agent may *add* protections (the planned `protect_paths` tool appends to
  the deny-list); no removal tool exists at all.
- The agent may *author* new skills but never install them: drafts land in a
  staging area the loader never reads, and installation is a one-click human
  approval (pending task). This applies to read-only skills too — a skill
  body is injected instruction text, so an unreviewed skill is a stored
  prompt-injection vector.

## Honest limits

- The jail bounds *writes and shell side effects*. Reads are filtered only by
  the `.agentkern/ignore` deny-list (below).
- Prompt injection has no solved technical defense anywhere; Craftwerk
  contains the blast radius (jail + read-only spans), it does not eliminate
  injection.
- Deleting data and compacting the database does not guarantee physical
  erasure on SSDs (wear-levelling). Never treat delete as secure-erase.

## Secret hygiene (enforced)

- **Read deny-list:** `.agentkern/ignore` holds one pattern per line; read and
  search tools refuse any path it matches. It is policy-bearing, so only you
  can loosen it.
- **Scrub:** a secret that already reached the store can be scrubbed - the row
  is superseded by a copy with the secret replaced by `[REDACTED:<hash>]`.

## Planned (not yet enforced)

- **Boundary redaction:** replacing secrets in tool output with
  `[REDACTED:<hash>]` before the model sees them. The detector exists; it is
  not yet wired into the tool path.
- **Incognito projects (G3):** ephemeral sessions whose store is destroyed on
  close; later, password-encrypted project stores. Encryption protects data
  at rest only; context is plaintext in the inference process's RAM.

## Protect-scan transparency

Craftwerk ships a `protect-scan` skill that walks your project tree looking
for secret-SHAPED filenames (.env, *.pem, id_rsa*, credentials/, ...) and adds
them to the read deny-list so they can never enter the AI context. This scan
is deliberate and protective: it matches on NAMES, does not open the files it
protects, and can only TIGHTEN protection (removal is human-only, by editing
.agentkern/ignore). If you see it running, that is the feature working - not
surveillance.
