# agentkern

Host-agnostic agentic-context engine, extracted from dev-center (2026-06-24).
ONE engine; multiple HOSTS depend on it. dev-center (Qt) is the first host;
rldeck (FastAPI/React) is the second. A bug fixed here is fixed everywhere -
this ends the two-fork divergence.

## Plan of record
`docs/AGENTCORE_EXTRACTION.md` in the dev-center tree is authoritative. Read it
before changing the boundary. This README is orientation only.

## What it is
The mature original: one-gate ToolRegistry (auto schemas), sandbox jail, secret
redaction, governed skill spans + write_authority, KB/findings, snapshots, the
L1-drop / L2-collect / L3-delete removal ladder, append-only event spine
(schema v31), the context assembler + token-counter source of truth.

## The contract (extraction s4)
Core EMITS a typed event stream and EXPOSES the gate + assembler; the host
SUBSCRIBES and projects. The host never reaches past the public surface into
store/file internals; core never imports a host.

- `agent_service.AgentService` - construct, subscribe(cb), run/steer/stop.
- `ai_client.AgentLoop` - the bus: subscribe/emit/run/request_stop/steer/
  compact_history. Drive `run()`, OR drive `execute_tool` + the assembler.
- `agent_types` - AgentEvent + typed messages (the vocabulary).
- `tool_registry.registry` - THE one gate (execute). Every write routes here;
  hosts NEVER call a write path (file_tools.write_file/apply_patch) directly.
- `session_store` / `store_db` - assembler + event-spine reads.
- `compaction` / `tokenizer` - the single token-counter.
- `config` / `skills` / `scanner` - discovery + read-only fs-tree scan.

`agentkern.__all__` is the greppable public module list. Everything else
(file_tools writes, hooks, backup, store_* internals) is private.

## Install (dev: editable, in both hosts' envs)
    pip install -e ./agentkern
Pure-Python, zero heavy deps - safe into a GPU env (no PyO3/TF/CUDA touch).

## Status
Extraction step 1 (boundary) + step 2 (contract) COMPLETE. Step 3 = merge
rldeck's context-hygiene advances back in (the hard part - data-shape
reconciliation). Phase B (own repo + rename - the pip name `agentkern` is a
PLACEHOLDER, taken on PyPI by another project) deferred until the API settles.
