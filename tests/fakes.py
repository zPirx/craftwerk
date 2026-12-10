"""Test doubles for the dev-center suite (patch 17)."""

import threading

from agentkern.agent_types import AgentEvent


class FakeAgentService:
    """Drop-in for AgentService that plays scripted events."""

    def __init__(self, scripted_events=None, review_request=None,
                 confirm_request=None):
        self.subscribers = []
        self.messages = []
        self._scripted = list(scripted_events or [])
        self._review_request = review_request
        self._confirm_request = confirm_request
        self._stop_requested = False
        self.confirm_ui_callback = None
        self.review_ui_callback = None

    def subscribe(self, callback):
        self.subscribers.append(callback)

    def _emit(self, event):
        for cb in self.subscribers:
            cb(event)

    def run(self, prompt, session_id, messages, on_messages_replaced, images=None):
        self.messages = list(messages)
        for event in self._scripted:
            if self._stop_requested:
                self._emit(AgentEvent(type="message_end", data={}))
                return
            self._emit(event)
        if self._confirm_request is not None and self.confirm_ui_callback:
            approved = self.confirm_ui_callback(self._confirm_request)
            self._emit(AgentEvent(type="message_update",
                                  data={"type": "text",
                                        "delta": f"[confirm={approved}]"}))
        if self._review_request is not None and self.review_ui_callback:
            r = self._review_request
            self.review_ui_callback(
                r["path"], r["orig"], r["prop"], r["tool_name"],
                r.get("resolve_cb", lambda v: None))

    def request_stop(self):
        self._stop_requested = True


class FakeWebPage:
    def __init__(self):
        self.js_calls = []

    def runJavaScript(self, call, *args, **kwargs):
        self.js_calls.append(call)


class FakeWebView:
    def __init__(self):
        self._page = FakeWebPage()

    def page(self):
        return self._page

    def reload(self):
        self._page.js_calls.append("__reload__")


class FakeChatPanel:
    def __init__(self):
        self.web_view = FakeWebView()
        self.running = None
        self.total_tokens = None
        self.stream_chunks = []

    def set_running(self, v):
        self.running = v

    def set_total_tokens(self, n):
        self.total_tokens = n

    def on_stream_chunk(self, delta):
        self.stream_chunks.append(delta)


class FakeDiffPanel:
    def __init__(self):
        self.enqueued = []
        self.enqueue_thread_ids = []

    def enqueue_diff(self, path, orig, prop, tool_name, resolve_cb):
        self.enqueued.append((path, orig, prop, tool_name))
        self.enqueue_thread_ids.append(threading.get_ident())
