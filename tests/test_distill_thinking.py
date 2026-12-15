"""The Distill thread passes the Thinking switch of the curation settings to the engine, and leaves it off by default."""

from agentkern import store_compaction

from craftwerk.ui_qt.shared.threads import _DistillThread


def _run(monkeypatch, **kw):
    seen = {}

    def fake_distill(event_ids, model_config, session_id, on_delta=None, on_pp=None, thinking=False):
        seen["thinking"] = thinking
        return {"distilled_count": 1}

    monkeypatch.setattr(store_compaction, "distill_span", fake_distill)
    _DistillThread([1, 2], {"host": "127.0.0.1", "port": 1}, "s1", **kw).run()
    return seen


def test_the_switch_reaches_distill_span(monkeypatch):
    assert _run(monkeypatch, thinking=True) == {"thinking": True}


def test_thinking_stays_off_by_default(monkeypatch):
    assert _run(monkeypatch) == {"thinking": False}
