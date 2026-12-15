"""The measurement table: runs grouped by preset and settings, the newest values, the range, and its text."""

from craftwerk import bench


def _row(ts, settings, fit, fills=(), preset="p", error=None):
    return {
        "ts": ts,
        "preset": preset,
        "settings": settings,
        "n_ctx_fit": fit,
        "error": error,
        "build": "13180",
        "fills": [{"tokens": t, "pp_tps": pp, "tg_tps": tg} for t, pp, tg in fills],
    }


def test_runs_of_one_setting_combination_make_one_row():
    rows = [
        _row(
            "2026-12-10T23:40:00+01:00",
            {"n_cpu_moe": "0", "vision": "off"},
            121088,
            [(8011, 1600.0, 120.0), (100011, 1500.0, 110.0)],
        ),
        _row("2026-12-11T00:43:00+01:00", {"n_cpu_moe": "0", "vision": "off"}, 109056, [(8010, 1650.4, 125.25)]),
        _row(
            "2026-12-11T00:10:00+01:00",
            {"n_cpu_moe": "99", "vision": "on", "moe_cache_mib": "6144"},
            700672,
            [(200011, 900.0, 60.0)],
        ),
        _row("2026-12-11T00:20:00+01:00", {"n_cpu_moe": "6"}, None, error="the server did not start"),
    ]
    cs = bench.configs(rows)
    assert [c["settings"].get("n_cpu_moe") for c in cs] == ["0", "6", "99"]  # newest first
    first = cs[0]
    assert len(first["runs"]) == 2 and first["fit"] == 109056 and first["fit_range"] == (109056, 121088)
    assert first["short"]["pp_tps"] == 1650.4 and first["long"]["tokens"] == 100011  # newest of each size
    assert bench.cells(first)[1:8] == [
        "0",
        "off",
        "-",
        "-",
        "106k (106k-118k)",
        "1650 / 125.2*",
        "1500 / 110.0 @100k*",
    ]  # no prompt field: the old repeated prompt
    assert bench.cells(cs[2])[1] == "all" and bench.cells(cs[2])[4] == "expert cache MiB 6144"
    assert bench.cells(cs[1])[5] == "error" and cs[1]["row"] is None
    fresh = bench.configs(
        [dict(_row("2026-12-12T00:00:00+01:00", {}, 9000, [(8000, 900.0, 120.0)]), prompt=bench.PROMPT)]
    )
    fresh[0]["short"]["draft"] = [64, 100]
    assert bench.cells(fresh[0])[6] == "900 / 120.0 64%"
    text = bench.table_text(cs)
    assert text.splitlines()[0].startswith("| preset | experts in RAM |") and "| 109056 (109056-121088) |" in text
    assert text.splitlines()[0].endswith("| measured | build |") and text.splitlines()[2].endswith("| 13180 |")
