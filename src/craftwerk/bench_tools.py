"""The agent's two benchmark tools: read the measurements of this machine, and queue a run for after the turn."""

from typing import Literal

from pydantic import BaseModel, Field

from agentkern.tool_registry import Tool, ToolResult, registry

from craftwerk import bench

MINUTES = {"measure": 3, "target": 8, "ladder": 12}


def _presets():
    from craftwerk.ui_qt.shared import model_overrides as mo

    return sorted(p.stem for p in mo.MODELS_DIR.glob("*.yaml"))


def _live():
    from craftwerk.ui_qt.shared.bench_runner import runner

    cp = runner().context_provider
    return cp() if cp else {}


class ReadLlmBenchmarksArgs(BaseModel):
    preset: str | None = Field(None, description="One preset name; omitted, the newest rows of every preset.")


class ReadLlmBenchmarksTool(Tool):
    name = "read_llm_benchmarks"
    description = (
        "The llama-server measurements of THIS machine (GPU, VRAM, RAM): per preset and settings the "
        "context --fit reached, prefill and decode tokens per second, and whether vision was on; with the "
        "active preset, its current Settings values, the presets on disk and any queued run. Read-only."
    )
    args_schema = ReadLlmBenchmarksArgs
    requires_confirmation = False

    def execute(self, args, context=None):
        preset = getattr(args, "preset", None)
        m = bench.machine()
        combos = bench.configs(bench.rows(preset, m["id"]))
        live = _live()
        from craftwerk.ui_qt.shared.bench_runner import runner

        out = [
            f"machine: {m['id']} ({m.get('cpu', '')})",
            f"active preset: {live.get('preset') or '-'}",
            f"its settings: {live.get('settings') or {}}",
            "presets: " + "; ".join(_presets()),
            f"queued runs: {len(runner().pending())}; a run in progress: {runner().busy()}",
            (
                f"measurements: {len(combos)} setting combination(s), {sum(len(c['runs']) for c in combos)} "
                "run(s), newest first; max context is the newest run's, with the range over its runs"
                if combos
                else "measurements: none on this machine yet"
            ),
        ]
        if combos:
            out.append(bench.table_text(combos))
        return ToolResult(content="\n".join(out))


class QueueLlmBenchmarkArgs(BaseModel):
    preset: str | None = Field(None, description="The preset to measure; omitted, the active one.")
    mode: Literal["measure", "target", "ladder"] = Field(
        "measure",
        description="measure: these settings once. target: the fewest expert layers in RAM reaching "
        "target_ctx. ladder: 0, 6, 12 and all expert layers in RAM.",
    )
    target_ctx: int | None = Field(None, description="Tokens of context to reach, for mode target.")
    settings: dict[str, str] = Field(
        default_factory=dict,
        description=(
            'Values over the preset\'s Settings for this run only, e.g. {"n_cpu_moe": "8", "vision": "off"}; '
            "keys: " + ", ".join(bench.SETTING_KEYS) + "."
        ),
    )
    apply: bool = Field(
        False,
        description="Save the measured settings and a safe context below the fitted one as "
        "the preset's Settings values; the server restarts with them.",
    )


class QueueLlmBenchmarkTool(Tool):
    name = "queue_llm_benchmark"
    description = (
        "Queue a llama-server benchmark that runs AFTER this turn ends: the app stops the server you are "
        "running on, measures, starts it again and sends the result to this chat as the next user message "
        "beginning [benchmark result]. End your turn right after queueing. Only on the user's request."
    )
    args_schema = QueueLlmBenchmarkArgs
    requires_confirmation = True

    def confirmation_message(self, args):
        a = args if isinstance(args, dict) else {}
        mode = a.get("mode") or "measure"
        what = a.get("preset") or _live().get("preset") or "the active preset"
        return (
            f"Benchmark {what} ({mode}) after this turn? The LLM server stops for about {MINUTES[mode]} "
            f"minutes or more and starts again" + (", with the measured settings saved" if a.get("apply") else "") + "."
        )

    def execute(self, args, context=None):
        from craftwerk.ui_qt.shared import model_overrides as mo
        from craftwerk.ui_qt.shared.bench_runner import runner

        preset = args.preset or _live().get("preset")
        if not preset or mo.load_base(preset) is None:
            return ToolResult(content=f"no preset named {preset!r}; presets: " + "; ".join(_presets()), is_error=True)
        bad = sorted(set(args.settings) - set(bench.SETTING_KEYS))
        if bad:
            return ToolResult(content=f"unknown settings {bad}; known: {', '.join(bench.SETTING_KEYS)}", is_error=True)
        if args.mode == "target" and not args.target_ctx:
            return ToolResult(content="mode target needs target_ctx", is_error=True)
        if args.mode in ("target", "ladder") and "{n_cpu_moe}" not in str(
            (mo.load_base(preset) or {}).get("server_command_template", "")
        ):
            return ToolResult(content=f"{preset} has no --n-cpu-moe {{n_cpu_moe}} in its template", is_error=True)
        if args.mode == "ladder" and args.apply:
            return ToolResult(
                content="a ladder measures four settings and applies none; set apply false", is_error=True
            )
        runner().queue(
            {
                "preset": preset,
                "mode": args.mode,
                "target": args.target_ctx,
                "settings": args.settings,
                "apply": args.apply,
                "source": "agent",
                "chat_session_id": (context or {}).get("chat_session_id"),
            }
        )
        return ToolResult(
            content=(
                f"queued: {args.mode} of {preset}; it starts when this turn ends and takes about "
                f"{MINUTES[args.mode]} minutes or more. End your turn now; the result arrives as "
                "the next user message beginning [benchmark result]."
            )
        )


def register():
    """Give the engine's agent the two benchmark tools."""
    registry.register(ReadLlmBenchmarksTool)
    registry.register(QueueLlmBenchmarkTool)
