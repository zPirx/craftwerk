"""The context ledger lists each send's cache reuse and its cause, newest first."""


def test_the_ledger_shows_sends_and_causes(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from agentkern import session_store as s
    from agentkern.agent_types import ToolResultMessage
    from agentkern.store_files import evict_turns
    from agentkern.store_ledger import record_prompt
    from craftwerk.ui_qt.components.token_inspector import ContextLedger

    r = ToolResultMessage(tool_call_id="c1", content="bytes")
    s.save_turns([r], "led")
    record_prompt("led", 1000, 900)
    evict_turns([r.id], "led", stub="[evicted x]")
    record_prompt("led", 800, 100)
    led = ContextLedger(lambda: "led")
    led.toggle.setChecked(True)
    t = led.table
    assert t.rowCount() == 2
    assert [t.item(0, c).text() for c in (1, 2, 3, 4)] == ["800", "100", "700", "context_evict"]
    assert t.item(1, 4).text() == "\u2014"
    assert led.label.text().startswith("2 sends")


def test_an_empty_ledger_says_so(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from craftwerk.ui_qt.components.token_inspector import ContextLedger

    led = ContextLedger(lambda: "none")
    led.toggle.setChecked(True)
    assert led.table.rowCount() == 0 and led.label.text() == "no sends recorded yet"
