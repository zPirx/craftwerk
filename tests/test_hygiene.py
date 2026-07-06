"""Headless test for agentkern/hygiene.py (patch803). Stubs store fns; no DB."""
from types import SimpleNamespace as NS
import agentkern.hygiene as hy


def _msgs():
    call = NS(tool_calls=[NS(id="c1", name="context_manifest"),
                          NS(id="c2", name="read_file")], tool_call_id=None, content="")
    r1 = NS(tool_calls=None, tool_call_id="c1", content="manifest dump")
    r2 = NS(tool_calls=None, tool_call_id="c2", content="x" * 50)
    return [call, r1, r2]


def test_ephemeral_sweep_targets_only_ephemeral(monkeypatch):
    got = {}
    monkeypatch.setattr(hy.ContextHygiene, "_evict",
                        lambda self, cids, stub: got.setdefault("cids", cids) and 0 or len(cids))
    h = hy.ContextHygiene("s1")
    n = h.sweep_ephemeral_results(_msgs())
    assert got["cids"] == ["c1"] and n == 1


def test_keep_latest_spares_newest(monkeypatch):
    monkeypatch.setattr(hy.ContextHygiene, "_evict", lambda self, cids, stub: len(cids))
    h = hy.ContextHygiene("s1")
    assert h.sweep_ephemeral_results(_msgs(), keep_latest=True) == 0


def test_cap_skips_below_pressure(monkeypatch):
    monkeypatch.setattr("agentkern.compaction.compute_context_tokens", lambda m, options=None: 10)
    h = hy.ContextHygiene("s1", options={"context_window": 96000})
    assert h.cap_oversized_results(_msgs()) == 0


def test_hygiene_report_emitted(monkeypatch):
    events = []
    monkeypatch.setattr(hy.ContextHygiene, "_evict", lambda self, cids, stub: len(cids))
    h = hy.ContextHygiene("s1", emit=events.append)
    h.sweep_ephemeral_results(_msgs())
    assert len(events) == 1 and events[0].type == "hygiene_report"
    assert events[0].data["action"] == "ephemeral_sweep"
