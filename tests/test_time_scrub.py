"""The time scrub shows the context as it stood at any seq: raw turns before a fold, the summary after."""

import pytest


@pytest.fixture
def folded(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from agentkern import session_store as s
    from agentkern.agent_types import UserMessage, AssistantMessage, CompactionMessage

    raw = [
        UserMessage(content="first question"),
        AssistantMessage(content="first answer"),
        UserMessage(content="later question"),
    ]
    s.save_turns(raw, "scrub")
    c = s.connect()
    seqs = [c.execute("SELECT seq FROM events WHERE id=?", (m.id,)).fetchone()[0] for m in raw]
    c.close()
    s.mark_out_of_context([raw[0].id, raw[1].id], "scrub")
    fold = s.save_compaction_summary(
        CompactionMessage(summary="the first exchange", id="f1"), seqs[0], seqs[1], "scrub", level=1
    )
    return seqs, fold


def test_scrub_walks_back_before_the_fold(qapp, folded):
    from craftwerk.ui_qt.components.token_inspector import TimeScrub

    seqs, fold = folded
    t = TimeScrub(lambda: "scrub")
    t.toggle.setChecked(True)
    assert (t.slider.minimum(), t.slider.maximum()) == (seqs[0], fold)
    assert "the first exchange" in t.view.toPlainText() and "(now)" in t.label.text()
    assert "first question" not in t.view.toPlainText()
    t.slider.setValue(fold - 1)
    t.render_now()
    shown = t.view.toPlainText()
    assert "first question" in shown and "first answer" in shown and "the first exchange" not in shown
    assert "0 summaries" in t.label.text()


def test_an_empty_session_says_so(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from craftwerk.ui_qt.components.token_inspector import TimeScrub

    t = TimeScrub(lambda: "nobody")
    t.toggle.setChecked(True)
    assert t.label.text() == "no turns yet"
