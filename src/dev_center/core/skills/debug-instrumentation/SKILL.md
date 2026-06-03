---
name: debug-instrumentation
description: Add or extend debug instrumentation the right way — a registered, toggleable channel in core/debug.py with log() calls at the seams, NOT an ad-hoc global_logs.append or a one-shot probe. Use when a subsystem needs repeated, switchable tracing over time (the refactor seams, the skill lifecycle), or when migrating stray [TAG] debug lines onto the channel system.
requires_confirmation: false
write_authority: write
---

# Debug Instrumentation — channels, not scattered prints

Goal: instrument a subsystem so its tracing is permanent, named, and
toggleable from Settings — never a print you add and delete, never a raw
`global_logs.append("[TAG] ...")`. A channel's tag lives WITH the code; its
on/off lives in `app_config['debug_channels']` and the `_ENABLED` set.

## The governing decisions (roadmap §2.5 / §3B — do not relitigate)
- **Debugging is a permanent CHANNEL system, not one-shot inject/remove probes.**
  One `core/debug.py`, named channels, each independently on/off.
- **Granularity is the CHANNEL, not the line.** To silence one line without a code
  edit, give it a finer channel. One channel per independently-toggleable concern.
- **Two sinks per line:** the System Log (tagged `[channel]`, live) and a per-session
  file `.dev_center/logs/debug/session_<ts>.log`.
- **Crash-safe is non-negotiable.** A logging failure NEVER raises into instrumented
  code (read_first §4a: a diagnostic must not perturb what it measures).
- **`core` stays headless-safe** — `global_logs` is imported lazily inside `log()`;
  on/off lives in `debug.py`, not AppConfig (core has no ambient config access).
- **Probes still exist** (read_first §4a) for an ACUTE single-bug hunt. Channels are
  for a subsystem traced over weeks. Promote a probe to a channel once the bug is a
  recurring seam, not a one-off.

## When to use this
- A subsystem needs tracing you will toggle again later (skill lifecycle, a refactor
  seam, compaction folds).
- You are migrating a stray `[TAG]` / `print` / raw `global_logs.append` debug line
  onto the channel system.
- A single channel is too coarse — one noisy line drowns the signal — and you need
  to split it into a finer channel.

Do NOT use this skill for a one-shot probe of an acute bug — that is a probe
(read_first §4a), reverted once the fix is proven. Use it when the instrumentation
should OUTLIVE the current bug.

## Procedure

1. **Read the current channel registry.**
   `read_file("src/dev_center/core/debug.py")`. Note the existing channels
   (registered near the bottom with `register_channel(...)`) and the `log`,
   `is_enabled`, `set_enabled`, `set_all_enabled` surface. Reuse an existing
   channel if one fits — do not mint a duplicate.

2. **Decide: new channel, or an existing one?** One channel per independently-
   toggleable concern. If the new line would always be wanted/unwanted together
   with an existing channel's lines, reuse it. If it must toggle separately, add one.

3. **Register a new channel** (if needed) — ONE `register_channel` line beside the
   others, with a one-phrase description (it becomes the Settings checkbox label):
   `register_channel("mychannel", "What this traces")`.

4. **Add `log()` calls at the seams** — never a raw append:
   `from dev_center.core import debug as _dbg` then
   `_dbg.log("mychannel", f"event X: {detail}")`. Guard expensive message
   construction with `if _dbg.is_enabled("mychannel"):` only when building the
   string is itself costly — `log()` already no-ops when the channel is off.

5. **If migrating a stray line**, replace the `global_logs.append("[TAG] ...")`
   with the channel call and pick the channel from the tag (e.g. `[DIFF-DEBUG]`
   → `monaco`, `[SEL-TRACE]` → `selection`). Retire any standalone toggle setting
   into the channel (one system, not two — the `debug_monaco` retirement is the
   precedent).

6. **Verify wiring without running the app.** Grep that the channel is registered
   AND used; `ast.parse` the edited `.py`. Confirm Settings will render it (it
   iterates the registered channels — no extra wiring needed).
   `search_file_content(query="register_channel", directory="src/dev_center/core")`

7. **Confirm.** One sentence: channel name, the seams instrumented, default off.

## Example invocation
```
use_skill("debug-instrumentation")
read_file("src/dev_center/core/debug.py")        # see existing channels
# add: register_channel("rollup", "L2 roll-up core: select/fold/supersede")
# add at the seam in session_store.rollup_summaries:
#   _dbg.log("rollup", f"folding {len(ids)} L1 -> L2 covers {lo}-{hi}")
search_file_content(query="register_channel", directory="src/dev_center/core")
end_skill("debug-instrumentation")
```

## Stop condition
You are done when the channel is registered, the `log()` calls sit at the seams,
the edited files `ast.parse` clean, and you have confirmed (by grep) the channel is
both registered and used. Call `end_skill("debug-instrumentation")` to release
write authority. Do NOT leave a raw `global_logs.append` debug line behind.

## What not to do
- Do not add a raw `global_logs.append("[TAG] ...")` debug line — that is the
  anti-pattern this skill exists to replace.
- Do not import `global_logs` at module top in `core/` — keep it lazy inside `log()`
  (headless-safe).
- Do not let a `log()` call raise — the sink is crash-safe by design; do not add a
  code path that can throw into the instrumented code.
- Do not add a second on/off mechanism beside `_ENABLED` / `debug_channels`.
- Do not use this for a throwaway single-bug probe — that stays a probe.

## Path conventions
All path arguments to tools (`read_file`, `search_file_content`, `list_directory`,
`write_file`, etc.) are relative to the **project root** — the directory opened in
the picker — never relative to your previous listing, never to wherever skill files
live on disk, and never absolute (except built-in skill paths from the catalog).
When `list_directory("src")` returns `src/dev_center`, the next call is
`list_directory("src/dev_center")`, NOT `list_directory("src/src/dev_center")`.
