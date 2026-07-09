"""E2: eval report CLI. Spec: eval-harness.md s9 (verbatim commands).
--validate <jsonl>: every line through validate_record; exit 1 on any error.
--passk <jsonl>:    group by (scenario_id, arm); pass^k = ALL k pass; table."""
from __future__ import annotations
import argparse
import json
import sys
from collections import defaultdict

from agentkern.harness.eval.record import validate_record


def cmd_validate(path: str) -> int:
    n, bad = 0, 0
    with open(path) as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            n += 1
            try:
                d = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"line {i}: invalid JSON: {e}")
                bad += 1
                continue
            errs = validate_record(d)
            for e in errs:
                print(f"line {i}: {e}")
            bad += 1 if errs else 0
    print(f"{'INVALID' if bad else 'VALID'}: {n} records, {bad} bad")
    return 1 if bad else 0


def cmd_passk(path: str) -> int:
    cells = defaultdict(list)
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            cells[(d["scenario_id"], d["arm"])].append(bool(d["pass"]))
    if not cells:
        print("no records")
        return 1
    w = max(len(s) for s, _ in cells) + 2
    print(f"{'scenario_id':<{w}}{'arm':<10}{'k':<4}{'pass^k'}")
    for (sid, arm), passes in sorted(cells.items()):
        pk = all(passes)
        print(f"{sid:<{w}}{arm:<10}{len(passes):<4}{'true' if pk else 'FALSE'}")
    return 0


def cmd_capture_baseline(path: str) -> int:
    """E7: deliberate baseline capture (eval-harness s4.2). Refuses unless
    ALL records pass and share one (model, config_hash). Copy only - the
    git commit of the baseline file is the human's own step, never chained."""
    import shutil as _sh
    from pathlib import Path as _P
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    if not rows:
        print("REFUSED: no records")
        return 1
    fails = [r for r in rows if not r["pass"]]
    if fails:
        print(f"REFUSED: {len(fails)} failed record(s) - a baseline is captured "
              f"only from an all-green run (s4.2). First: "
              f"{fails[0]['scenario_id']}/{fails[0]['arm']}")
        return 1
    models = {r["model"] for r in rows}
    hashes = {r["config_hash"] for r in rows}
    if len(models) != 1 or len(hashes) != 1:
        print(f"REFUSED: mixed provenance (models={models}, hashes={hashes})")
        return 1
    model, ch = models.pop(), hashes.pop()
    dst = _P(__file__).resolve().parent / "results" / f"baseline-{model}-{ch}.jsonl"
    if dst.exists():
        print(f"REFUSED: {dst.name} exists - a baseline is never auto-overwritten; "
              f"remove it deliberately first")
        return 1
    _sh.copy2(path, dst)
    print(f"CAPTURED: {len(rows)} records -> {dst}")
    print("Now COMMIT the baseline file with its own message (human step).")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agentkern.harness.eval.report")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--validate", metavar="JSONL")
    g.add_argument("--passk", metavar="JSONL")
    g.add_argument("--capture-baseline", metavar="JSONL", dest="capture")
    a = p.parse_args(argv)
    if a.validate:
        return cmd_validate(a.validate)
    if a.capture:
        return cmd_capture_baseline(a.capture)
    return cmd_passk(a.passk)


if __name__ == "__main__":
    sys.exit(main())
