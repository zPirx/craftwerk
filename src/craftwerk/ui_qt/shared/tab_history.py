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
    """A thumb-button press anywhere in the window steps the tab widget's history.

    It filters the window's native QWindow, which every mouse press of the window passes before any widget, and
    never the application: for a Python application filter PySide wraps the object of every event, and wrapping
    an object sets a property whose event re-enters the same filter mid-wrap and segfaults (w1-h1-g53)."""

    def __init__(self, window, tabs):
        super().__init__(window)
        self._window, self._tabs = window, tabs
        self.history = TabHistory()
        self._stepping = False
        self._handle = None
        self.history.visit(tabs.currentIndex())
        tabs.currentChanged.connect(self._on_changed)
        window.installEventFilter(self)  # the window's own events only: its Show arms the native window
        self.attach()

    def attach(self):
        """Filter the window's native QWindow once it exists. Returns whether one is filtered."""
        handle = self._window.windowHandle()
        if handle is None or handle is self._handle:
            return handle is not None
        if self._handle is not None:
            self._handle.removeEventFilter(self)
        handle.installEventFilter(self)
        self._handle = handle
        return True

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
        window = getattr(self, "_window", None)  # unset while a closing window collects this filter
        if window is None:
            return False
        kind = event.type()
        if obj is window:
            if kind in (QEvent.Type.Show, QEvent.Type.WinIdChange):
                self.attach()
            return False
        if kind == QEvent.Type.MouseButtonPress and obj is self._handle:
            button = event.button()
            if button in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
                self.step(button == Qt.MouseButton.ForwardButton)
                return True
        return False
