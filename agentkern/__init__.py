"""agentkern - host-agnostic agentic-context engine.

AGENTCORE PUBLIC CONTRACT (extraction s4). A HOST (dev-center Qt, rldeck FastAPI,
a CLI) depends on this package and PROJECTS its events; it does NOT reach past
the surface below into store/file internals. The core never imports a host.

THE CONTRACT - core EMITS typed events + EXPOSES the gate/assembler; host SUBSCRIBES:
  - agent_service.AgentService  : construct, subscribe(cb), run/steer/stop.
  - ai_client.AgentLoop         : the bus - subscribe()/emit()/run()/request_stop()/
                                  steer()/compact_history(). Host MAY drive run(),
                                  OR drive execute_tool + the assembler itself.
  - agent_types                 : AgentEvent + the typed messages (the event vocab).
  - tool_registry.registry      : THE one gate (execute). Every tool routes here;
                                  hosts NEVER call file_tools.write_file/apply_patch
                                  or any write path directly - that bypasses the
                                  sandbox + secret-scan the gate enforces.
  - session_store / store_db    : the assembler + event spine reads (load_active_context,
                                  context_manifest, the manifest enrichment).
  - compaction / tokenizer      : the single token-counter source of truth.
  - config / skills / scanner   : instruction/skill discovery; read-only fs-tree scan
                                  (scan_files/build_tree_text are VIEW reads - allowed).

PRIVATE (host must not import): file_tools (write paths - gate only), backup, hooks,
  hook_loader, builtin_hooks, command_screener, store_* internals beyond the reads above.

Lazy cross-imports inside the package are DELIBERATE (cycle discipline, 329/489) -
do NOT convert this file to eager re-exports.
"""

# Public module names - the host-facing surface (names, not eager imports).
__all__ = [
    "agent_service", "ai_client", "agent_types", "tool_registry",
    "session_store", "store_db", "compaction", "tokenizer",
    "config", "skills", "scanner", "secret_scan",
]

__version__ = "0.1.0"
