# agentkern

Host-agnostic agentic-context engine. One engine, multiple hosts: craftwerk
(Qt) is the first host, a FastAPI/React host runs the same core. A bug fixed
here is fixed in every host.

## What it is

The context and memory machinery for a long-running local agent: an
append-only event spine, the context assembler with a single token-counter
source of truth, a one-gate tool registry with auto-generated schemas, a
sandbox jail, secret redaction at the tool boundary, governed skill spans
with per-skill write authority, a findings store with full-text search,
snapshots, and the drop / roll-up / delete removal ladder. Reductions are
reversible overlays; the raw material is never destroyed by the system.

`agentkern/harness/` adds a headless driver (temp-DB, scripted LLM) plus an
eval layer: suites, pass^k reporting, an honest no-machinery baseline arm,
and committed baselines.

## The host contract

The core emits a typed event stream and exposes the gate and the assembler.
A host subscribes and projects; it never reaches past the public surface,
and the core never imports a host.

- `ai_client.AgentLoop`: the bus. subscribe / emit / run / request_stop /
  steer / compact_history. A host may drive `run()`, or drive
  `registry.execute` plus the assembler itself.
- `agent_types`: AgentEvent and the typed message vocabulary.
- `tool_registry.registry`: the one gate. Every write routes through
  `execute`; hosts never call a write path directly.
- `session_store` / `store_db`: assembler and event-spine reads.
- `compaction` / `tokenizer`: the single token counter.
- `config` / `skills` / `scanner`: discovery and read-only tree scans.

`agentkern.__all__` is the greppable public module list. Everything else is
private.

## License

AGPL-3.0-only, see [LICENSE](LICENSE).

Copyright (C) 2026 zPirx.

A commercial license without the AGPL terms is available. Contributions require
a signed CLA; see CONTRIBUTING.md.

Commercial enquiries: zpirx.dev@proton.me

## Install

```bash
pip install -e ./agentkern
```

Pure Python, no heavy dependencies. Safe to install into a GPU environment.

## Status

Boundary and host contract complete; the bidirectional merge with the second
host's context-hygiene advances has landed; two hosts run this engine live
via editable installs. The package is developed inside the craftwerk
repository and will split into its own repository once the public API
settles. The name `agentkern` is reserved on PyPI for this project.
