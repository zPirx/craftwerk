"""Workshop panel - the project's instrument bench.

patch454: sections are rows of a vertical QSplitter (a row may nest a
horizontal QSplitter via add_section(..., beside=title)). Thin transparent
handles, hover-highlit; sizes persisted (debounced) to app_config under
'workshop_splitters'. Shell stays thin: instruments keep their own signals.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QScrollArea, QFrame, QSizePolicy, QSplitter,
)
from PySide6.QtCore import Qt, QTimer
from craftwerk.ui_qt.shared import theme

_HANDLE_QSS = (
    "QSplitter::handle { background: transparent; }"
    "QSplitter::handle:hover { background: " + theme.HAIRLINE + "; }"
    "QSplitter::handle:pressed { background: #3d444d; }"
)


class _Section(QFrame):
    """A titled container that hosts one instrument widget."""

    def __init__(self, title, widget, parent=None):
        super().__init__(parent)
        self.setObjectName("WorkshopSection")
        self.setStyleSheet(
            "QFrame#WorkshopSection { border: 1px solid " + theme.HAIRLINE + "; "
            "border-radius: 6px; background: " + theme.BG + "; margin: 0; }")
        self.setMinimumHeight(90)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        hdr = QLabel(title)
        hdr.setStyleSheet(
            "QLabel { color: " + theme.FG_MUTE + "; font-size: 11px; font-weight: bold; "
            "padding: 6px 10px; background: " + theme.BG_HEADER + "; "
            "border-top-left-radius: 6px; border-top-right-radius: 6px; "
            "border-bottom: 1px solid " + theme.HAIRLINE + "; }")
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
            "QScrollArea { background: " + theme.BG + "; border: none; }")

        self._body = QWidget()
        self._body.setStyleSheet("background: " + theme.BG + ";")
        vbox = QVBoxLayout(self._body)
        vbox.setContentsMargins(8, 8, 8, 8)
        vbox.setSpacing(0)

        # patch454: rows live in a vertical splitter inside the scroll body.
        self._split = QSplitter(Qt.Vertical)
        self._split.setChildrenCollapsible(False)
        self._split.setHandleWidth(7)
        self._split.setStyleSheet(_HANDLE_QSS)
        self._split.splitterMoved.connect(lambda *_: self._save_timer.start())
        vbox.addWidget(self._split, 1)

        self._scroll.setWidget(self._body)
        outer.addWidget(self._scroll, 1)
        self._sections = {}

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._persist_sizes)

    # --- persistence (best-effort, skill_panel pattern) ---
    def _cfg(self):
        try:
            return self.window().app_config
        except Exception:
            return None

    def _persist_sizes(self):
        ac = self._cfg()
        if ac is None:
            return
        state = {"v": self._split.sizes(), "h": {}}
        for i in range(self._split.count()):
            w = self._split.widget(i)
            if isinstance(w, QSplitter):
                state["h"][str(i)] = w.sizes()
        try:
            ac.settings["workshop_splitters"] = state
            ac.save()
        except Exception:
            pass  # persistence is best-effort; never break the panel.

    def _restore_sizes(self):
        ac = self._cfg()
        if ac is None:
            return
        state = ac.settings.get("workshop_splitters") or {}
        v = state.get("v") or []
        if len(v) == self._split.count():
            self._split.setSizes([int(x) for x in v])
        for i_str, sizes in (state.get("h") or {}).items():
            try:
                w = self._split.widget(int(i_str))
            except Exception:
                continue
            if isinstance(w, QSplitter) and len(sizes) == w.count():
                w.setSizes([int(x) for x in sizes])

    # --- mounting ---
    def add_section(self, title, widget, beside=None):
        """Mount an instrument under a titled section. Idempotent on title.
        beside=<existing title>: mount in a horizontal splitter NEXT TO that
        section (creates the h-splitter on first use). Returns the section."""
        if title in self._sections:
            old = self._sections.pop(title)
            par = old.parentWidget()
            old.setParent(None)
            old.deleteLater()
            if isinstance(par, QSplitter) and par is not self._split and par.count() == 1:
                lone = par.widget(0)
                idx = self._split.indexOf(par)
                self._split.insertWidget(idx, lone)
                par.setParent(None)
                par.deleteLater()
        sec = _Section(title, widget, self._body)
        anchor = self._sections.get(beside) if beside else None
        if anchor is not None:
            par = anchor.parentWidget()
            if isinstance(par, QSplitter) and par is not self._split:
                par.addWidget(sec)          # row already horizontal
            else:
                idx = self._split.indexOf(anchor)
                h = QSplitter(Qt.Horizontal)
                h.setChildrenCollapsible(False)
                h.setHandleWidth(7)
                h.setStyleSheet(_HANDLE_QSS)
                h.splitterMoved.connect(lambda *_: self._save_timer.start())
                h.addWidget(sec)            # beside-widget LEFT of anchor
                h.addWidget(anchor)
                self._split.insertWidget(idx, h)
        else:
            self._split.addWidget(sec)
        self._sections[title] = sec
        QTimer.singleShot(0, self._restore_sizes)
        return sec

    def section(self, title):
        return self._sections.get(title)
