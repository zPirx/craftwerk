"""Agent event routing: AgentWorkerThread emits AgentEvents, the router
turns them into the correct chat-panel JS calls.

Uses the REAL AgentWorkerThread and a FakeArchitectService playing a
scripted event stream. route_event mirrors handle_agent_event; patch 18
will point both at the same extracted controller method.
"""

import json

from dev_center.core.agent_types import AgentEvent
from dev_center.ui_qt.agent_thread import AgentWorkerThread
from fakes import FakeAgentService


def route_event(event, chat_panel):
    t = event.type
    d = event.data or {}
    page = chat_panel.web_view.page()

    def js(call):
        page.runJavaScript(call)

    if t == "message_start":
        js("startAssistant();")
    elif t == "message_update":
        sub = d.get("type")
        if sub == "thinking":
            chat_panel.on_stream_chunk(d.get("delta", ""))
            js(f"appendThinkChunk({json.dumps(d.get('delta', ''))});")
        elif sub == "text":
            chat_panel.on_stream_chunk(d.get("delta", ""))
            js(f"appendChunk({json.dumps(d.get('delta', ''))});")
        elif sub == "usage":
            chat_panel.set_total_tokens(d.get("tokens", 0))
    elif t == "message_end":
        js("finishThinking();")
    elif t == "tool_start":
        js(f"startTool({json.dumps(d.get('id', ''))}, "
           f"{json.dumps(d.get('name', '?'))}, {{}});")
    elif t == "tool_execution_end":
        js(f"endTool({json.dumps(d.get('tool_call_id', ''))}, "
           f"{str(bool(d.get('is_error', False))).lower()}, "
           f"{json.dumps(d.get('details') or d.get('result') or '')});")


def test_event_stream_routes_to_js(qapp, qtbot, fake_chat_panel):
    events = [
        AgentEvent(type="message_start", data={}),
        AgentEvent(type="message_update", data={"type": "text", "delta": "Hello"}),
        AgentEvent(type="message_update", data={"type": "text", "delta": " world"}),
        AgentEvent(type="message_end", data={}),
    ]
    service = FakeAgentService(scripted_events=events)
    thread = AgentWorkerThread(service, "hi", [])
    thread.event_emitted.connect(lambda e: route_event(e, fake_chat_panel))

    with qtbot.waitSignal(thread.finished_stream, timeout=3000):
        thread.start()

    calls = fake_chat_panel.web_view.page().js_calls
    assert calls[0] == "startAssistant();"
    assert any("appendChunk" in c and "Hello" in c for c in calls)
    assert any("appendChunk" in c and "world" in c for c in calls)
    assert calls[-1] == "finishThinking();"
    assert fake_chat_panel.stream_chunks == ["Hello", " world"]


def test_tool_events_route_to_js(qapp, qtbot, fake_chat_panel):
    events = [
        AgentEvent(type="message_start", data={}),
        AgentEvent(type="tool_start", data={"id": "t1", "name": "read_file"}),
        AgentEvent(type="tool_execution_end",
                   data={"tool_call_id": "t1", "is_error": False,
                         "result": "file contents"}),
        AgentEvent(type="message_end", data={}),
    ]
    service = FakeAgentService(scripted_events=events)
    thread = AgentWorkerThread(service, "read it", [])
    thread.event_emitted.connect(lambda e: route_event(e, fake_chat_panel))

    with qtbot.waitSignal(thread.finished_stream, timeout=3000):
        thread.start()

    calls = fake_chat_panel.web_view.page().js_calls
    assert any("startTool" in c and "read_file" in c for c in calls)
    assert any("endTool" in c and "t1" in c for c in calls)


def test_usage_event_sets_tokens(qapp, qtbot, fake_chat_panel):
    events = [
        AgentEvent(type="message_update", data={"type": "usage", "tokens": 1234}),
        AgentEvent(type="message_end", data={}),
    ]
    service = FakeAgentService(scripted_events=events)
    thread = AgentWorkerThread(service, "x", [])
    thread.event_emitted.connect(lambda e: route_event(e, fake_chat_panel))

    with qtbot.waitSignal(thread.finished_stream, timeout=3000):
        thread.start()

    assert fake_chat_panel.total_tokens == 1234


def test_request_stop_halts_stream(qapp, qtbot, fake_chat_panel):
    events = [AgentEvent(type="message_update",
                         data={"type": "text", "delta": str(i)})
              for i in range(100)]
    service = FakeAgentService(scripted_events=events)
    thread = AgentWorkerThread(service, "long", [])
    thread.event_emitted.connect(lambda e: route_event(e, fake_chat_panel))

    service.request_stop()
    with qtbot.waitSignal(thread.finished_stream, timeout=3000):
        thread.start()

    assert len(fake_chat_panel.stream_chunks) < 100
