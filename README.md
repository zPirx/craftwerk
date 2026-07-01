# craftwerk

Local-first AI development workspace built around an embedded agent (Python / PySide6).

The agent's work stays transparent: you see exactly what it reads, searches, and executes. Every context reduction is a reversible overlay on an append-only event log — every token in the agent's context is inspectable and losslessly reclaimable.

The agentic core is the standalone `agentkern/` package (event spine, one-gate tool registry, sandbox jail, secret redaction, governed skill spans, snapshots, SQLite knowledge base); the Qt UI is one host of it.

## Key Features

* **Token Inspector:** every token in the assembled context is visible and attributable; drop, fold, evict, or restore any of it — reductions are overlays, never deletions.
* **Diff Panel:** proposed changes as side-by-side diffs; approve, modify, or reject individually or in batches.
* **Approval Queue:** shell execution, deletions, and skill installs pause until explicitly authorized.
* **Sandbox Jail:** agent writes confined to configured roots; policy-bearing files deny-listed; bash inspected at the one tool gate.
* **Secret Hygiene:** tool output scanned and redacted at the boundary before persistence; leaked secrets scrubbed via supersede + delete.
* **Markdown Skills:** governed, bracketed agent behaviors as `SKILL.md` recipes; per-skill write authority; the agent may author skills, never install them without approval.
* **Snapshots:** label an instant (chat position + git SHA) and restore; code revert and chat restore are separate, explicit choices.
* **Context Presets & Exports:** curated codebase slices to prime the context window.
* **Split-Stream Terminals & Status LED:** categorized output panes; live status for local LLM endpoints.

## Installation

Requires Python 3.9+.

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
pip install -e ./agentkern
python run.py
```

## LLM Server Configuration

No bundled weights — this is a client for an OpenAI-compatible endpoint. Open **Settings > LLM Server**; model profiles are YAMLs under `~/.config/dev_center/models/` (**Save As** generates one); configure launch command, host (`127.0.0.1`), port (`8080`); use **Start / Stop Server**.

## Agent Modes

Enforced at the tool-registry layer: **Review** (writes need diff-panel approval), **Agent** (full autonomy), **Ask** (read-only), **Plan** (markdown plans only).

## State Layout

Global: `~/.config/dev_center/` (model YAMLs, logs, layout). Per-project: `<root>/.dev_center/` (presets, knowledge, skills, event store).

## License

Apache-2.0 — see LICENSE.
