"""Approval queue panel — pending agent confirmation requests.

Extracted from components/__init__.py in patch 11.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme

class ApprovalQueuePanel(QWidget):
    """Pending Approvals — PySide6 port of the old approval_queue.py.
    The agent calls enqueue_confirmation(message, resolve_cb) from the main
    thread; this panel renders the item and resolves to True/False when the
    user picks Allow or Deny. resolve_cb is invoked exactly once.
    """
    count_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pending = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.hdr = QLabel("PENDING APPROVALS (0)")
        self.hdr.setStyleSheet("color: " + theme.FG_FAINT + "; font-size: 11px; font-weight: bold;")
        root.addWidget(self.hdr)
        self.hdr.setVisible(False)  # patch454: dock title carries the count

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea { border: none; background: " + theme.EDITOR_BG + "; }")

        self.container = QWidget()
        self.container.setStyleSheet("background: " + theme.EDITOR_BG + ";")
        self.items_layout = QVBoxLayout(self.container)
        self.items_layout.setContentsMargins(4, 4, 4, 4)
        self.items_layout.setSpacing(4)
        self.items_layout.addStretch()

        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.empty_lbl = QLabel("No pending actions.")
        self.empty_lbl.setStyleSheet("color: " + theme.FG_FAINT + "; font-size: 11px; padding: 8px;")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.items_layout.insertWidget(0, self.empty_lbl)

    def enqueue_confirmation(self, message: str, resolve_callback):
        """Add a row. resolve_callback(bool) is invoked when the user decides
        (or with False if cancel() is called). Returns a cancel function."""
        self._pending += 1
        self._update_header()
        self.empty_lbl.setVisible(False)

        row = QWidget()
        row.setStyleSheet(
            "QWidget { background: " + theme.BG_DEEP + "; border: 1px solid " + theme.HAIRLINE + "; border-radius: 3px; }"
        )
        rl = QVBoxLayout(row)
        rl.setContentsMargins(8, 6, 8, 6)
        rl.setSpacing(4)

        short = " ".join(message.split())
        if len(short) > 240:
            short = short[:237] + "..."
        msg_lbl = QLabel(short)
        msg_lbl.setStyleSheet("color: " + theme.EDITOR_FG + "; font-size: 11px; background: transparent; border: none;")
        msg_lbl.setWordWrap(True)
        rl.addWidget(msg_lbl)

        btns = QHBoxLayout()
        btns.setContentsMargins(0, 0, 0, 0)
        btns.setSpacing(12)

        btn_allow = QPushButton("✓ Allow")
        btn_allow.setStyleSheet(
            "QPushButton { background: transparent; color: " + theme.GOOD + "; "
            "font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; } "
            "QPushButton:hover { color: " + theme.GOOD_HOVER + "; }"
        )
        btn_allow.setCursor(Qt.CursorShape.PointingHandCursor)

        btn_deny = QPushButton("✗ Deny")
        btn_deny.setStyleSheet(
            "QPushButton { background: transparent; color: " + theme.BAD + "; "
            "font-weight: bold; font-size: 11px; border: none; padding: 2px 4px; } "
            "QPushButton:hover { color: " + theme.BAD_HOVER + "; }"
        )
        btn_deny.setCursor(Qt.CursorShape.PointingHandCursor)

        btns.addWidget(btn_allow)
        btns.addWidget(btn_deny)
        btns.addStretch()
        rl.addLayout(btns)

        # Insert above the stretch
        self.items_layout.insertWidget(self.items_layout.count() - 1, row)

        resolved = {"done": False}
        def _resolve(value: bool):
            if resolved["done"]:
                return
            resolved["done"] = True
            self._pending = max(0, self._pending - 1)
            self._update_header()
            row.setParent(None)
            row.deleteLater()
            if self._pending == 0:
                self.empty_lbl.setVisible(True)
            try:
                resolve_callback(bool(value))
            except Exception as e:
                global_logs.append("System Log", f"[APPROVAL] callback error: {e}")

        btn_allow.clicked.connect(lambda: _resolve(True))
        btn_deny.clicked.connect(lambda: _resolve(False))
        return lambda: _resolve(False)

    def _update_header(self):
        self.hdr.setText(f"PENDING APPROVALS ({self._pending})")
        # Amber when non-zero, dim grey when empty.
        color = "" + theme.WARN + "" if self._pending > 0 else "" + theme.FG_FAINT + ""
        self.hdr.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold;")
        self.count_changed.emit(self._pending)
