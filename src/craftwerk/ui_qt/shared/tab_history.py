"""Mouse thumb buttons step back and forward through the tabs a tab widget showed, like browser history."""
from PySide6.QtCore import QObject, QEvent, Qt


class TabHistory:
    """Visited tab indexes with a cursor; back and forward return the index to show, or None at either end."""

    def __init__(self, limit=50):
        self._stack, self._pos, self._limit = [], -1, limit

    def visit(self, index):
        if 0 <= self._pos < len(self._stack) and self._stack[self._pos] == index:
            return
        self._stack = self._stack[:self._pos + 1] + [index]
        self._stack = self._stack[-self._limit:]
        self._pos = len(self._stack) - 1

    def back(self):
        if self._pos <= 0:
            return None
        self._pos -= 1
        return self._stack[self._pos]

    def forward(self):
        if self._pos >= len(self._stack) - 1:
            return None
        self._pos += 1
        return self._stack[self._pos]


class ThumbNav(QObject):
    """Application event filter: a thumb-button press anywhere in the window steps the tab widget's history."""

    def __init__(self, window, tabs):
        super().__init__(window)
        self._window, self._tabs = window, tabs
        self.history = TabHistory()
        self._stepping = False
        self.history.visit(tabs.currentIndex())
        tabs.currentChanged.connect(self._on_changed)

    def _on_changed(self, index):
        if not self._stepping:
            self.history.visit(index)

    def step(self, forward):
        index = self.history.forward() if forward else self.history.back()
        if index is None or not (0 <= index < self._tabs.count()):
            return False
        self._stepping = True
        try:
            self._tabs.setCurrentIndex(index)
        finally:
            self._stepping = False
        return True

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress:
            button = event.button()
            if button in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
                w = obj if hasattr(obj, "window") else None
                if w is not None and w.window() is self._window:
                    self.step(button == Qt.MouseButton.ForwardButton)
                    return True
        return False
