# craftwerk

**Local-first AI development workspace with a fully inspectable agent memory.**

<p align="center">
  <a href="media/craftwerk_fullres.jpeg">
    <img src="media/craftwerk_fullres.jpeg" alt="craftwerk workspace" width="720">
  </a>
  <br><em>click for full resolution</em>
</p>

Long-running agent sessions eventually outgrow the model's context window.
Most tools handle this by truncating or summarizing, and the discarded detail
is gone for good. craftwerk treats it as a storage problem instead. The
agent's context is an append-only event log, and every reduction is a
reversible overlay on top of it. You can see where each token in the prompt
came from, fold or evict what you don't need right now, and restore it later
without losing anything. Everything runs against your own local LLM endpoint,
so nothing leaves the machine.

The agentic core is the [agentkern](https://pypi.org/project/agentkern/) package (event
spine, one-gate tool registry, sandbox jail, secret redaction, governed skill
spans, snapshots, findings store, headless eval harness). The Qt UI is its
first host; a FastAPI host runs the same core.

## Design principles

- **Glass-box context.** The Token Inspector shows every token in the
  assembled prompt and where it came from. Reductions (fold / evict / drop)
  are overlays on the append-only spine, never deletions. One click restores.
- **Durable memory that round-trips.** The agent distills raw ranges into
  findings, searches them, and pulls them back on demand, because the raw
  material is never discarded, every conclusion is re-derivable and auditable.
- **Mechanism over prompt.** Consequential actions (writes, deletes, shell,
  skill installs) are gated by an enforcement matrix at ONE tool gate, not by
  hoping the model follows instructions.
- **Measured, not claimed.** A headless eval harness runs the same model with
  the machinery on vs. off (honest truncate-when-full baseline) and reports
  the lift, pass^k, with committed baselines.

## Features

- **Token Inspector**, per-token attribution, drop/fold/evict/restore, live
  manifest reconciled against the assembler (delta-0 asserted).
- **Diff Panel & Approval Queue**, proposed edits as side-by-side diffs;
  shell, deletions, and skill installs pause for explicit authorization.
- **Sandbox Jail & Secret Hygiene**, writes confined to configured roots,
  policy files deny-listed, bash inspected at the gate; tool output scanned
  and redacted before persistence, leaked secrets scrubbed via supersede+delete.
- **Markdown Skills**, governed, bracketed behaviors as `SKILL.md` recipes
  with per-skill write authority; the agent may author skills, never install.
- **Snapshots**, label an instant (chat position + git SHA), restore either
  or both, always an explicit choice.
- **Compaction you can trust**, segmented summaries with pair-snapped cut
  points, nested L2 roll-ups, sticky per-fold controls, and one-click access
  to every original turn.
- **Local-model economics**, KV-prefix-stable prompt assembly, quantized
  status injection, prompt-reprocess detection surfaced in the log.

## Quickstart

Requires Python 3.11+ and an OpenAI-compatible LLM endpoint (e.g. llama.cpp).

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt   # pulls agentkern from PyPI
bash tools/fetch_monaco.sh        # optional: the Monaco editor, or Settings -> Update Monaco
python run.py
```

Open **Settings → LLM Server**: model profiles are YAMLs under
`~/.config/craftwerk/models/` (**Save As** generates one); set launch command,
host (`127.0.0.1`) and port (`8080`), then **Start / Stop Server**. No bundled
weights, craftwerk is a client for your own endpoint.

## Agent modes

Enforced at the tool-registry layer, not by prompt: **Review** (writes need
diff approval) · **Agent** (full autonomy) · **Ask** (read-only) · **Plan**
(markdown plans only).

## State layout

Global config: `~/.config/craftwerk/` (model YAMLs, logs, layout).
Per-project: `<root>/.craftwerk/` (presets, scripts, settings) and `<root>/.agentkern/`
(reference docs, skills, the append-only event store).

## Architecture

```
src/craftwerk/skills/ host-side skills (debug instrumentation, UI theming)
src/craftwerk/ui_qt/  PySide6 host: panels are thin projections of the core
```

Render is a dumb projection behind a `window.*` bridge; no store or compute on
the GUI thread; every tool call passes one gate.


## License

MIT, see [LICENSE](LICENSE).

Copyright (C) 2026 zPirx.

## Contact

zpirx.dev@proton.me

## AI policy

The code here is drafted by AI and directed and verified by me, with no autonomous agents or agent swarms. The full policy is in [AI_POLICY.md](AI_POLICY.md); how to contribute is in [CONTRIBUTING.md](CONTRIBUTING.md).
