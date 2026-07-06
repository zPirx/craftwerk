"""Human-CLI: run a scenario data file headless. Agent-facing tool = follow-up.

    PYTHONPATH=src python -m agentkern.harness.cli scenarios/<name>.json [--live]

Scenario = DATA (H5): {"name", "prompt", "script": [turns], "expect": {...}}.
Verdicts are GRADED per expectation, not one binary.
"""
import json, sys
from pathlib import Path


def run_scenario(path: Path, live: bool = False) -> int:
    from agentkern.harness.driver import HarnessRun, ScriptedLLM
    spec = json.loads(path.read_text())
    turns = [[tuple(ev) for ev in turn] for turn in spec.get("script", [])]
    script = None if live else ScriptedLLM(turns)
    with HarnessRun(script=script, live=live, copy_store=spec.get("copy_store", False),
                    options=spec.get("options"), files=spec.get("files"),
                    keep_from_answer=spec.get("keep_from_answer")) as h:
        trace = h.run(spec["prompt"])
    s = trace.summary()
    fails = 0
    print(f"== scenario: {spec.get('name', path.stem)} ==")
    for key, want in spec.get("expect", {}).items():
        if key == "hygiene_min":  # patch809: graded as >=, not ==
            got = len(trace.hygiene_actions())
            ok = got >= want
            print(f"  {'OK ' if ok else '!! '} hygiene_min: want>={want} got={got}")
            continue
        got = s.get(key)
        if isinstance(want, dict) and isinstance(got, dict):
            ok = all(got.get(k) == v for k, v in want.items())
        else:
            ok = (got == want)
        fails += (not ok)
        print(f"  {'OK ' if ok else '!! '} {key}: want={want} got={got}")
    print(f"trace: {s}")
    return fails


def run_task(task: str) -> int:
    """684 sub-agent entry: live child AgentLoop, opts via HARNESS_CHILD_OPTS env
    (exclude_tools guards grandchildren at schema level). Prints ONLY the final
    assistant message - the parent tool captures stdout."""
    import os
    from agentkern.harness.driver import HarnessRun
    opts = json.loads(os.environ.get("HARNESS_CHILD_OPTS") or "{}")
    with HarnessRun(live=True, options=opts) as h:
        h.run(task)
        final = ""
        for m in reversed(h.loop.messages):
            c = getattr(m, "content", None)
            if type(m).__name__ == "AssistantMessage" and c:
                final = c
                break
    print(final or "[sub-agent produced no final message]")
    return 0


def main():
    if "--replay" in sys.argv:  # patch690: replay_session self-calibration
        i = sys.argv.index("--replay")
        sid = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith("--") else "qt_session"
        from agentkern.harness.replay import replay_session
        rb = "--rebaseline" in sys.argv
        s = replay_session(sid, rebaseline=rb)
        d = s.get("baseline_diff")
        st = s.get("baseline_status")
        if st in ("written", "rebaselined"):
            print("BASELINE %s for session %r" % (st.upper(), sid))
        elif d == {}:
            print("REPLAY-DIFF CLEAN (matches baseline)")
        elif d:
            print("REPLAY-DIFF DELTAS:")
            for k, v in d.items():
                print("  %s: %r -> %r" % (k, v["baseline"], v["current"]))
        if "--verbose" in sys.argv:  # patch691b: verdict-first, dump opt-in
            print(json.dumps(s, indent=2, default=str))
        return 1 if s.get("error") else 0
    if "--task" in sys.argv:
        i = sys.argv.index("--task")
        if i + 1 >= len(sys.argv):
            print("usage: ... --task \"<prompt>\" --live")
            return 2
        return run_task(sys.argv[i + 1])
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("usage: python -m agentkern.harness.cli <scenario.json> [--live] | --task \"<prompt>\" --live")
        return 2
    return run_scenario(Path(args[0]), live="--live" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
