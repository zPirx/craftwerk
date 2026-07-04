"""ResponsiveContainer: a width-broadcasting parent (CSS-media-query for Qt).

One resizeEvent computes a width-CLASS from CONTENT (children natural width vs
available), emits width_class_changed(str). Children subscribe and self-adapt:
ResponsiveBar demotes tiers, a dropdown goes icon-only, a tree hides columns.

Classes are content-driven, not magic px: 'full' (everything fits at max),
'compact' (fits only when children shrink), 'min' (floor). Consumers decide what
each class means for them - the container only measures and announces.
"""
from qtflex.qtcompat import (
    QWidget, QHBoxLayout, QSizePolicy, Signal)


class ResponsiveContainer(QWidget):
    width_class_changed = Signal(str)  # 'full' | 'compact' | 'min'
    width_changed = Signal(int)  # WHY: EVERY resize, not just class transitions

    def __init__(self, parent=None, margins=(0, 0, 0, 0), spacing=4):
        super().__init__(parent)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(*margins)
        self._lay.setSpacing(spacing)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._members = []      # widgets whose natural width defines the classes
        self._cls = None

    def layout_box(self):
        return self._lay

    def add(self, w, member=True):
        """Add a child. member=True -> its width counts toward class breakpoints."""
        self._lay.addWidget(w)
        if member:
            self._members.append(w)
        return w

    def add_layout(self, l):
        self._lay.addLayout(l)

    def add_stretch(self):
        self._lay.addStretch()

    def _natural(self):
        m = self._lay.contentsMargins()
        sp = self._lay.spacing() * max(0, len(self._members) - 1)
        return sum(w.sizeHint().width() for w in self._members) + m.left() + m.right() + sp

    def _classify(self, avail):
        nat = self._natural()
        if avail >= nat:
            return 'full'
        if avail >= nat * 0.6:
            return 'compact'
        return 'min'

    def resizeEvent(self, e):
        super().resizeEvent(e)
        avail = e.size().width()  # WHY: event width, not clamped self.width()
        if avail <= 0:
            return
        self.width_changed.emit(avail)  # WHY: drive relayout on every resize
        cls = self._classify(avail)
        if cls != self._cls:
            self._cls = cls
            self.width_class_changed.emit(cls)

    @property
    def width_class(self):
        return self._cls


class FloorCap:
    """Mixin: cap minimumSizeHint so a widget's children cannot hard-floor
    its parent layout or the whole QMainWindow.

    WHY: Qt sums every child's minimumSizeHint into the window's hard minimum;
    a multi-pane panel can silently block window-edge resize at ~window width.
    setSizePolicy(Ignored) does NOT shrink the hint - only this override does.

        class MyPanel(FloorCap, QWidget):
            FLOOR_W = 200   # optional; defaults below
            FLOOR_H = 0     # 0 = keep natural height

    Or wrap an existing widget class: `Capped = floor_cap(SomePanel, w=200)`.
    """
    FLOOR_W = 120
    FLOOR_H = 0

    def minimumSizeHint(self):
        from .qtcompat import QSize
        base = super().minimumSizeHint()
        return QSize(min(base.width(), self.FLOOR_W),
                     base.height() if not self.FLOOR_H else min(base.height(), self.FLOOR_H))


def floor_cap(cls, w=120, h=0):
    """Return a subclass of cls whose minimumSizeHint width is capped at w
    (and height at h if h > 0). Non-invasive alternative to the mixin."""
    return type(cls.__name__ + "Capped", (FloorCap, cls), {"FLOOR_W": w, "FLOOR_H": h})
