---
name: debug-instrumentation
description: Add or extend debug instrumentation the right way — a registered, toggleable channel of agentkern.debug with log() calls at the seams, NOT an ad-hoc global_logs.append or a one-shot probe. Use when a subsystem needs repeated, switchable tracing over time (the refactor seams, the skill lifecycle), or when migrating stray [TAG] debug lines onto the channel system.
metadata:
  requires_confirmation: "false"
  write_authority: write
---

# Debug Instrumentation — channels, not scattered prints

Goal: instrument a subsystem so its tracing is permanent, named, and
toggleable from Settings — never a print you add and delete, never a raw
`global_logs.append("[TAG] ...")`. A channel's tag lives WITH the code; its
on/off lives in `app_config['debug_channels']` and the `_ENABLED` set.

## The governing decisions (roadmap §2.5 / §3B — do not relitigate)
- **Debugging is a permanent CHANNEL system, not one-shot inject/remove probes.**
  One `agentkern.debug` module in the engine, named channels, each independently on/off.
- **Granularity is the CHANNEL, not the line.** To silence one line without a code
  edit, give it a finer channel. One channel per independently-toggleable concern.
- **Two sinks per line:** the System Log (tagged `[channel]`, live) and a per-session
  file `.agentkern/logs/debug/session_<ts>.log`.
- **Crash-safe is non-negotiable.** A logging failure NEVER raises into instrumented
  code (read_first §4a: a diagnostic must not perturb what it measures).
- **The engine stays headless-safe** — `log()` never imports the Qt host; on/off
  lives in `agentkern.debug`, mirrored from `app_config['debug_channels']` by Settings.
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

1. **Read the current channel registry.** The engine registers its channels at the
   bottom of the installed `agentkern/debug.py` (skill, compaction, render, monaco,
   selection, fs_commit, bridge, watchdog, cleanup); a craftwerk panel registers its
   own in its module, as `src/craftwerk/ui_qt/components/skill_store.py` does.
   `search_file_content(query="register_channel", directory="src/craftwerk")`.
   The surface is `register_channel`, `registered_channels`, `log`, `is_enabled`,
   `set_enabled` and `set_all_enabled`. Reuse an existing channel if one fits —
   do not mint a duplicate.

2. **Decide: new channel, or an existing one?** One channel per independently-
   toggleable concern. If the new line would always be wanted/unwanted together
   with an existing channel's lines, reuse it. If it must toggle separately, add one.

3. **Register a new channel** (if needed) — ONE `_dbg.register_channel` line at the
   top of the craftwerk module that logs to it, inside a `try`, with a one-phrase
   description (it becomes the Settings checkbox label):
   `_dbg.register_channel("mychannel", "What this traces")`. An engine channel is an
   agentkern change and ships in an agentkern release, not from here.

4. **Add `log()` calls at the seams** — never a raw append:
   `from agentkern import debug as _dbg` then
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
   iterates `registered_channels()` — no extra wiring needed).
   `search_file_content(query="register_channel", directory="src/craftwerk")`

7. **Confirm.** One sentence: channel name, the seams instrumented, default off.

## Example invocation
```
use_skill("debug-instrumentation")
search_file_content(query="register_channel", directory="src/craftwerk")  # host channels
# add at the top of src/craftwerk/ui_qt/components/library.py:
#   _dbg.register_channel("library", "Library panel: nav load/select")
# add at the seam in LibraryPanel:
#   _dbg.log("library", f"opened {path}")
search_file_content(query="register_channel", directory="src/craftwerk")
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
- Do not import Qt or craftwerk from `agentkern.debug` — the engine stays headless.
- Do not let a `log()` call raise — the sink is crash-safe by design; do not add a
  code path that can throw into the instrumented code.
- Do not add a second on/off mechanism beside `_ENABLED` / `debug_channels`.
- Do not use this for a throwaway single-bug probe — that stays a probe.

## Path conventions

See the global "Path conventions" section in your core instructions —
all tool paths are project-root-relative, never listing-relative, never absolute.
