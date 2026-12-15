from PySide6.QtCore import QThread, Signal
from agentkern.agent_types import AgentEvent
from agentkern.agent_service import AgentService


class AgentWorkerThread(QThread):
    event_emitted = Signal(object)
    error_emitted = Signal(str)
    finished_stream = Signal()

    def __init__(
        self,
        agent_service: AgentService,
        prompt: str,
        messages: list = None,
        parent=None,
        session_id: str = "qt_session",
        images=None,
    ):
        super().__init__(parent)
        self.images = list(images or [])  # agentkern image_ref dicts sent with the prompt
        self.session_id = session_id  # the chat this turn belongs to
        self.service = agent_service
        self.prompt = prompt
        self.messages = messages if messages is not None else []
        self.service.subscribe(self._on_agent_event)

    def _on_agent_event(self, event: AgentEvent):
        self.event_emitted.emit(event)

    def run(self):
        try:
            self.service.run(
                self.prompt,
                session_id=self.session_id,
                messages=self.messages,
                on_messages_replaced=lambda x: None,
                images=self.images,
            )
        except Exception as e:
            self.error_emitted.emit(str(e))
        finally:
            self.finished_stream.emit()

    def request_stop(self):
        self.service.request_stop()
