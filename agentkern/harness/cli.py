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
        got = s.get(key)
        if isinstance(want, dict) and isinstance(got, dict):
            ok = all(got.get(k) == v for k, v in want.items())
        else:
            ok = (got == want)
        fails += (not ok)
        print(f"  {'OK ' if ok else '!! '} {key}: want={want} got={got}")
    print(f"trace: {s}")
    return fails


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("usage: python -m agentkern.harness.cli <scenario.json> [--live]")
        return 2
    return run_scenario(Path(args[0]), live="--live" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
