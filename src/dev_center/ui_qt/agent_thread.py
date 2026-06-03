from PySide6.QtCore import QThread, Signal
from dev_center.core.agent_types import AgentEvent
from dev_center.core.agent_service import AgentService

class AgentWorkerThread(QThread):
    event_emitted = Signal(object)
    error_emitted = Signal(str)
    finished_stream = Signal()

    def __init__(self, agent_service: AgentService, prompt: str, messages: list = None, parent=None):
        super().__init__(parent)
        self.service = agent_service
        self.prompt = prompt
        self.messages = messages if messages is not None else []
        self.service.subscribe(self._on_agent_event)

    def _on_agent_event(self, event: AgentEvent):
        self.event_emitted.emit(event)

    def run(self):
        try:
            self.service.run(self.prompt, session_id="qt_session", messages=self.messages, on_messages_replaced=lambda x: None)
        except Exception as e:
            self.error_emitted.emit(str(e))
        finally:
            self.finished_stream.emit()

    def request_stop(self):
        self.service.request_stop()
