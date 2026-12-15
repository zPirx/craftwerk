"""The activity hub reads the spine through lenses; the economics lens prices each send against the previous one."""


def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from agentkern import session_store as s
    from agentkern.agent_types import AssistantMessage, UserMessage
    from agentkern.store_ledger import record_prompt

    s.save_turns([UserMessage(content="q"), AssistantMessage(content="a")], "act")
    record_prompt("act", 1000, 0)
    record_prompt("act", 1300, 1000)
    s.save_turns([UserMessage(content="other")], "elsewhere")


def test_lenses_read_one_session(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    from craftwerk.ui_qt.components.activity import LENSES, read_lens

    by = {x.name: x for x in LENSES}
    assert len(read_lens(by["chat"], "act")) == 2
    assert [r[3] for r in read_lens(by["session"], "act")] == ["prompt_processed"] * 2
    eco = read_lens(by["economics"], "act")
    assert [(r[2], r[3], r[4], r[5]) for r in eco] == [("1300", "+300", "1000", "300"), ("1000", "", "0", "1000")]
    assert eco[0][6] != "" and eco[1][6] == ""
    assert len(read_lens(by["all events"], "act", text="prompt")) == 2


def test_the_panel_switches_lens(qapp, tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    from craftwerk.ui_qt.components.activity import ActivityPanel

    p = ActivityPanel(tmp_path, session_fn=lambda: "act")
    p.lens.setCurrentText("economics")
    assert p.table.columnCount() == 7 and p.table.rowCount() == 2
    assert p.table.item(0, 3).text() == "+300"
    p.filter.setText("nothing matches this")
    assert p.table.rowCount() == 0 and p.count.text() == "0 rows"


def test_no_store_reads_as_no_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path / "empty"))
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from craftwerk.ui_qt.components.activity import LENSES, read_lens

    assert read_lens(LENSES[0], "x") == []
