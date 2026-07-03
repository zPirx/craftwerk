# agentkern harness - CLI helper

Headless agent driver + trace-shape suite. Third host of the event-bus
contract (Qt, FastAPI, CLI). Ships WITH the package.

## Runtime preconditions
- Scenario (scripted, default): NEITHER - headless, stubbed LLM, tmp DB.
  Real store untouched.
- `--live` / `--task`: llama server UP (model_config auto-loaded from
  `~/.config/craftwerk/models/*.yaml`, fallback 127.0.0.1:8080).

## Run a scenario (human CLI)

    PYTHONPATH=src python -m agentkern.harness.cli agentkern/harness/scenarios/<name>.json [--live]

Exit code = number of failed expectations (0 = ALL GREEN). Verdicts are
GRADED per expectation, never one binary.

## Run a task as a disposable child agent (sub-agent entry)

    PYTHONPATH=src HARNESS_CHILD_OPTS='{"tool_call_limit":10,"exclude_tools":["run_scenario","sub_agent"]}' \
    python -m agentkern.harness.cli --task "<prompt>" --live

Prints ONLY the child's final assistant message (the parent tool captures
stdout). Options via HARNESS_CHILD_OPTS env (JSON): tool_call_limit,
sandbox_jail, jail_roots, exclude_tools.

## Scenario file shape (DATA, not code - H5)

    {
      "name": "smoke_scripted",
      "prompt": "the user message",
      "script": [ [["delta","..."], ...], ... ],   // per-turn scripted LLM events
      "files": {"rel/path.txt": {"content": "x", "repeat": 1}},
      "options": {"tool_call_limit": 25},
      "copy_store": false,        // true = copy the REAL store into tmp (opt-in, 681)
      "keep_from_answer": null,   // scripted keep-from resolver answer
      "expect": {"turns": 1, "fold_fired": false, "tools": []}
    }

`expect` keys = Trace.summary() keys: turns, tools, fold_fired, keep_from,
evicted, events, thinking_tokens. Dict values compare per-key.

## Agent-facing tools (through the ONE gate)
- `run_scenario {path}` - subprocess-isolated scenario run, graded verdict
  returned. Not a WRITE_TOOL. 120s timeout.
- `sub_agent {task, budget_turns}` - disposable child AgentLoop, jail
  inherited, NO grandchildren (schema-level exclude), 300s timeout, output =
  FINDING-shaped text through the parent gate. Child DB is tmp; it never
  writes the parent store.

## Known-benign
keepfrom_601 emits GAP/ACCRETION warnings NATIVELY (own multi-fold,
ROADMAP s2). Assert-worthy trace events - do NOT silence.
