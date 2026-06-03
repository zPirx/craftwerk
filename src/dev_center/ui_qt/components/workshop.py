"""Workshop panel — the project's instrument bench.

A central-tab destination (distinct from the chat) where the developer works
WITH the project's accumulated state: recent activity now; the active-file /
context-eviction panel, KB browser, metrics, and the milestone todo board as
their data layers land. Thin shell: each instrument is a titled section mounted
via add_section(title, widget). Sections are plain reparented widgets, so a
panel built elsewhere drops in with one call and keeps its own signals/refresh.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QScrollArea, QFrame, QSizePolicy,
)
from PySide6.QtCore import Qt


class _Section(QFrame):
    """A titled container that hosts one instrument widget."""

    def __init__(self, title, widget, parent=None):
        super().__init__(parent)
        self.setObjectName("WorkshopSection")
        self.setStyleSheet(
            "QFrame#WorkshopSection { border: 1px solid #2d2d2d; "
            "border-radius: 6px; background: #0f1115; margin: 0; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        hdr = QLabel(title)
        hdr.setStyleSheet(
            "QLabel { color: #8b949e; font-size: 11px; font-weight: bold; "
            "padding: 6px 10px; background: #161b22; "
            "border-top-left-radius: 6px; border-top-right-radius: 6px; "
            "border-bottom: 1px solid #2d2d2d; }")
        lay.addWidget(hdr)
        widget.setParent(self)
        lay.addWidget(widget, 1)
        self._widget = widget
        self._header = hdr


class WorkshopPanel(QWidget):
    """Central-tab shell. Mount instruments with add_section()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet(
            "QScrollArea { background: #0d1117; border: none; }")

        self._body = QWidget()
        self._body.setStyleSheet("background: #0d1117;")
        self._vbox = QVBoxLayout(self._body)
        self._vbox.setContentsMargins(8, 8, 8, 8)
        self._vbox.setSpacing(8)
        self._vbox.addStretch(1)

        self._scroll.setWidget(self._body)
        outer.addWidget(self._scroll, 1)
        self._sections = {}

    def add_section(self, title, widget):
        """Mount an instrument widget under a titled section. Returns the
        section. Idempotent on title: replacing detaches the old widget."""
        if title in self._sections:
            old = self._sections.pop(title)
            old.setParent(None)
            old.deleteLater()
        sec = _Section(title, widget, self._body)
        self._vbox.insertWidget(self._vbox.count() - 1, sec)
        self._sections[title] = sec
        return sec

    def section(self, title):
        return self._sections.get(title)
