---
name: measure-llm-server
description: Measure and tune the local llama-server on this machine - the largest context a preset fits, prefill and decode speed, how many MoE expert layers to keep in RAM for a target context, vision on or off. Use when the user asks how much context fits, how fast a preset is, which offload setting to pick, or to benchmark, compare or refine server settings. Not for questions about the chat's own token budget, which get_context_status answers.
metadata:
  requires_confirmation: "false"
  write_authority: read
  thinking: "on"
---

# Measure the LLM server

Craftwerk keeps llama-server measurements per machine (GPU, VRAM, RAM), so a number read on another computer never passes as this one's. You read them with `read_llm_benchmarks` and start new ones with `queue_llm_benchmark`.

## Why a run waits for the end of your turn

A benchmark needs the GPU alone, so it stops the llama-server that you are running on. Craftwerk therefore starts a queued run only after your turn ends, and starts the server again when it finishes. The result then comes back to this chat as the next user message, beginning `[benchmark result]`, and you continue from there with your context intact. Queue at most one run per turn, end the turn right after queueing, and never stop or start llama-server yourself through a shell, because that would cut off your own turn.

## Workflow

1. Run `read_llm_benchmarks` first. It names this machine, the active preset and its settings, every preset on disk and a table of what is already measured: one row per preset and setting combination, with the newest values, the context range over its runs and the llama.cpp build. Answer from this table when it covers the question; a run costs the user minutes.
2. When a measurement is missing, say which run you would queue, how long it takes (measure about 3 minutes, target about 8, ladder about 12) and that the server stops meanwhile. Queue it only when the user asked for a measurement or agrees.
3. Call `queue_llm_benchmark` with one mode:
   - `measure`: the preset with its current Settings values, optionally changed for this run by `settings`, e.g. `{"n_cpu_moe": "6", "vision": "off"}`.
   - `target` with `target_ctx`: the fewest expert layers in RAM whose context reaches the target. Use this when the user names a context size.
   - `ladder`: 0, 6, 12 and all expert layers in RAM, to show the whole trade-off.
   Set `apply: true` only when the user wants the result used. It saves the measured settings and a context a little below the measured maximum as the preset's Settings values, and the server restarts with them.
4. When the `[benchmark result]` message arrives, read its rows, compare them with what the user wants, and either recommend a setting or propose the next run.

## Reading the numbers

- `max context` in the table, and `fits N tokens` in a result message, is the context llama-server's `--fit` chose with everything else fixed; the table shows the newest run's, the range over every run in brackets. It varies by about 3k between starts, so a preset should ask for a few thousand tokens less; `apply` does this for you.
- Prefill (t/s) is how fast a prompt is read and decode (t/s) how fast the answer is written. Moving expert layers into RAM raises the context and lowers both, prefill the most. The prompt cache means only new tokens are prefilled, so a slow prefill hurts mostly the first long prompt of a chat.
- `lazy mode off` keeps a CPU tensor over 4 GiB, such as a per-layer embedding, in RAM; the llama.cpp default reads its rows from disk per token, which on a slow disk cut prefill from about 6000 to about 800 t/s. A row without it ran the default.
- Vision on loads the image encoder. With the encoder on the CPU it costs only 2-3k tokens of context.
- A row whose build differs from the current llama.cpp build may be out of date; offer to measure again.
- `experts in RAM` reads `all` when every expert layer is in RAM; a result message shows it as `layers in RAM 99`.

## Gotchas

- A row matches the settings it was measured with. If the user changed a setting since, the active settings have no row until a new run.
- A run refuses while some other llama-server runs on the machine, since a shared GPU fits less. The read tool reports a run in progress.
- Only `n_cpu_moe`, `moe_cache_mib`, `cache_type_k`, `cache_type_v`, `vision`, `spec_type` and `n_ubatch` vary per run; anything else is changed by the user in Settings.
