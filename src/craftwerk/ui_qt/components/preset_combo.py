"""The server preset dropdown of the agent titlebar.

It shares the titlebar row with start, stop and restart: it takes the room the row has free, shrinks with the
panel and elides the selected name in the middle, so the model and the part that tells two presets apart both stay
visible; its list always opens wide enough for every full name."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QSizePolicy, QStyle, QStyleOptionComboBox, QStylePainter

from craftwerk.ui_qt.shared import theme


class PresetCombo(QComboBox):
    """names_fn returns the preset names; the list is re-read each time it opens, so a new preset file shows."""

    def __init__(self, names_fn, parent=None):
        super().__init__(parent)
        self._names_fn = names_fn
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(4)  # the server buttons keep their short tier before this shrinks further
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"QComboBox {{ font-size: 11px; padding: 1px 4px; color: {theme.FG_MUTE}; "
                           f"background: transparent; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; }}")

    def refresh(self, current=None):
        """Re-read the names and select current - by default the shown one - without emitting a change."""
        cur = self.currentText() if current is None else current
        names = list(self._names_fn() or [])
        self.blockSignals(True)
        self.clear()
        self.addItems(names)
        self.setCurrentIndex(names.index(cur) if cur in names else -1)
        self.blockSignals(False)
        widest = max((self.fontMetrics().horizontalAdvance(n) for n in names), default=0)
        self.setMaximumWidth(max(widest + 36, 80))  # never wider than its longest name needs
        self.setToolTip((cur + "\n" if cur else "") + "Server preset - start or restart runs it")

    def full_list_width(self):
        """The popup width that shows every name whole."""
        fm = self.view().fontMetrics()
        return max((fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0) + 40

    def showPopup(self):
        self.refresh()
        self.view().setMinimumWidth(max(self.full_list_width(), self.width()))
        super().showPopup()

    def elided_text(self):
        """The selected name as the closed box shows it, elided in the middle to the room its edit field has."""
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        r = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, opt,
                                        QStyle.SubControl.SC_ComboBoxEditField, self)
        return self.fontMetrics().elidedText(opt.currentText, Qt.TextElideMode.ElideMiddle, max(r.width(), 0))

    def paintEvent(self, e):
        p = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        opt.currentText = self.elided_text()
        p.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)
