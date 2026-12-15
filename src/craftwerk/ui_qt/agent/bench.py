"""The benchmark run an agent queued: started after its turn, its result sent back to the chat."""

import json

from craftwerk.ui_qt.shared import global_logs


class BenchMixin:
    """The bench part of AgentSessionController."""

    # --- r-052: a chat is a session - start a new one, list them, switch between them ---------------
    def _bench_context(self):
        """The active preset and its benchmark-relevant Settings values, for the agent's benchmark tools."""
        from craftwerk import bench
        from craftwerk.ui_qt.shared import model_overrides as _mo
        name = self.window.app_config.settings.get("llm_model") or ""
        return {"preset": name, "settings": bench.settings_of(_mo.merged_params(name)) if name else {}}

    def _start_queued_bench(self):
        """Start a run the agent queued during the turn that just ended; it restarts the active model after."""
        from craftwerk.ui_qt.shared.bench_runner import runner
        r = runner()
        if r.busy():
            return
        req = r.take_pending()
        if req is not None:
            req["restart_model"] = self.window.app_config.settings.get("llm_model")
            r.start(req)

    def _bench_system(self, text):
        self.window.chat_panel.web_view.page().runJavaScript(f"appendSystem({json.dumps(text)});")

    def _on_bench_line(self, ln):
        global_logs.append("System Log", "[BENCH] " + ln)

    def _on_bench_started(self, req):
        self.window.chat_panel.set_running(True)
        self._bench_system(f"Benchmark of {req.get('preset')} ({req.get('mode') or 'measure'}) is running; "
                           "the LLM server is stopped until it ends.")

    def _on_bench_finished(self, out):
        """Show the result; an agent's run whose chat is open and idle goes back to the agent as the next message."""
        from craftwerk.ui_qt.shared.bench_runner import summary
        self.window.chat_panel.set_running(False)
        text = summary(out)
        self._bench_system(text)
        req = out.get("request") or {}
        if (req.get("source") == "agent" and req.get("chat_session_id") in (None, self.chat_session_id)
                and out.get("server_ready") is not False and not self._turn_running()
                and not self.window.chat_panel.input_box.toPlainText().strip()):
            self.window.chat_panel.input_box.setPlainText("[benchmark result]\n" + text)
            self.send_message()
