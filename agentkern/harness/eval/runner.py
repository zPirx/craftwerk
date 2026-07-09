"""E3: suite runner - discover (glob suites/*/*.py + SUITE_META, mirrors
discover_skills), run k times per allowed arm, append JSONL.

    PYTHONPATH=src python -m agentkern.harness.eval.runner --suite curation -k 2
"""
from __future__ import annotations
import argparse
import importlib
import json
import sys
from pathlib import Path

from agentkern.harness.eval.record import config_hash, validate_record

EVAL_DIR = Path(__file__).resolve().parent


def discover(suite_filter: str | None = None) -> list:
    mods = []
    for p in sorted((EVAL_DIR / "suites").glob("*/*.py")):
        if p.name == "__init__.py":
            continue
        modname = f"agentkern.harness.eval.suites.{p.parent.name}.{p.stem}"
        m = importlib.import_module(modname)
        meta = getattr(m, "SUITE_META", None)
        if not meta:
            continue
        if suite_filter and meta["suite"] != suite_filter:
            continue
        mods.append(m)
    return mods


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="agentkern.harness.eval.runner")
    ap.add_argument("--suite", default=None)
    ap.add_argument("-k", type=int, default=1)
    ap.add_argument("--out", default=str(EVAL_DIR / "results" / "latest.jsonl"))
    ap.add_argument("--model", default="scripted")
    a = ap.parse_args(argv)

    mods = discover(a.suite)
    if not mods:
        print(f"no suites discovered (filter={a.suite!r})")
        return 1
    ch = config_hash({"name": a.model}, {})
    n, bad = 0, 0
    with open(a.out, "w") as f:
        for m in mods:
            for arm in m.SUITE_META["arm_flags"]:
                for ki in range(a.k):
                    try:
                        rec = m.run(arm=arm, k_index=ki, model=a.model, config_hash=ch)
                    except Exception as e:  # 1036b: a broken suite = a RED row, not a dead batch
                        import traceback
                        from agentkern.harness.eval.record import make_record
                        rec = make_record(
                            scenario_id=m.SUITE_META["scenario_id"],
                            suite=m.SUITE_META["suite"], tier=m.SUITE_META["tier"],
                            model=a.model, config_hash=ch, arm=arm, k_index=ki,
                            passed=False,
                            asserts=[{"name": "suite_crashed", "pass": False,
                                      "detail": traceback.format_exc()[-400:]}],
                            artifacts=None)
                    errs = validate_record(rec)
                    if errs:
                        print(f"INVALID record from {m.SUITE_META['scenario_id']}: {errs}")
                        bad += 1
                    f.write(json.dumps(rec, sort_keys=True) + "\n")
                    n += 1
    print(f"{'INVALID' if bad else 'OK'}: {n} records -> {a.out} ({bad} schema-bad)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
