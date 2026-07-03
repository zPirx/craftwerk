"""Responsive action bar: compress spacing first, then demote widest button's
label tier (longest-first), on resize. One algorithm, N panels (READ_FIRST s6)."""
from dev_center.ui_qt.shared.qtcompat import (
    QWidget, QHBoxLayout, QPushButton, QSizePolicy, QMenu, Qt)


class ResponsiveBar(QWidget):
    def __init__(self, parent=None, min_spacing=1, max_spacing=6,
                 margins=(5, 0, 5, 5)):
        super().__init__(parent)
        self._min_sp = min_spacing
        self._max_sp = max_spacing
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(*margins)
        self._lay.setSpacing(max_spacing)
        self._lay.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)  # patch630
        self.setMinimumWidth(0)  # patch630
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # patch632
        # tiered buttons: {btn: [tier0(widest)..tierN(shortest)]}
        self._tiers = {}
        self._passthrough = []  # fixed widgets (dropdowns/LEDs), never demoted
        self._driven = False        # patch642: container-driven vs self-measure
        self._prio = {}             # patch642: btn -> priority (lower spills first)
        self._overflow = None       # patch642: lazy '»' spill button
        self._labels = {}           # patch647: btn -> menu label
        self._onclick = {}          # patch647: btn -> handler

    def add_button(self, tiers, tooltip=None, on_click=None,
                   style=None, cursor=True, priority=100):
        """tiers: list widest->shortest. Returns the QPushButton."""
        self._counts = getattr(self, "_counts", {})
        btn = QPushButton(tiers[0].format(n=0) if "{n}" in tiers[0] else tiers[0])
        if style:
            btn.setStyleSheet(style)
        if tooltip:
            btn.setToolTip(tooltip)
        if cursor:
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if on_click:
            btn.clicked.connect(on_click)
        btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        btn.setMinimumWidth(0)  # patch631
        btn.setMinimumSize(0, 0)  # patch632: kill text-derived min hint
        self._tiers[btn] = list(tiers)
        self._prio[btn] = priority  # patch642
        self._labels[btn] = tiers[-1]  # patch647: shortest tier = menu label
        self._onclick[btn] = on_click  # patch647
        self._counts[btn] = 0
        self._lay.addWidget(btn)
        return btn

    def add_widget(self, w):
        """A fixed pass-through widget (dropdown, LED); spacing still responds."""
        self._passthrough.append(w)
        self._lay.addWidget(w)
        return w

    def add_stretch(self):
        self._lay.addStretch()

    def _natural_width(self, spacing):
        # width if every tiered btn at its CURRENT tier + passthrough + spacing
        widgets = list(self._tiers.keys()) + self._passthrough
        w = sum(x.sizeHint().width() for x in widgets if x.isVisibleTo(self))  # patch643
        m = self._lay.contentsMargins()
        vis = sum(1 for x in widgets if x.isVisibleTo(self))  # patch643
        return w + m.left() + m.right() + spacing * max(0, vis - 1)

    def _render(self, tmpl, n):
        return tmpl.format(n=n) if "{n}" in tmpl else tmpl

    def _tier_index(self, btn):
        n = self._counts.get(btn, 0)
        rendered = [self._render(t, n) for t in self._tiers[btn]]
        try:
            return rendered.index(btn.text())
        except ValueError:
            return 0

    def set_count(self, btn, n):
        self._counts[btn] = n
        i = self._tier_index(btn)
        btn.setText(self._render(self._tiers[btn][i], n))

    def subscribe_to(self, container):  # patch642 item1 UNIFY
        """Drive layout off a ResponsiveContainer's width, not our own.
        Bars sharing one container demote in concert. Each maps class->own depth."""
        self._driven = True
        container.width_class_changed.connect(lambda _cls: self._apply_layout(container.width()))
        self._apply_layout(container.width())

    def _spill_floor(self, avail):  # patch642 item3 substrate
        """At shortest-tier floor and still overflowing: hide lowest-priority
        buttons into a '»' menu. Reversible - shown again when width returns."""
        order = sorted(self._tiers, key=lambda b: self._prio.get(b, 100))
        for b in order[:-1]:  # patch644: keep the highest-priority one, never empty
            if b.isVisible() and self._natural_width(self._min_sp) > avail:
                b.setVisible(False)
        hidden = [b for b in self._tiers if not b.isVisible()]
        for b in order:  # restore highest-priority-first while it fits
            if not b.isVisible():
                b.setVisible(True)
                if self._natural_width(self._min_sp) > avail:
                    b.setVisible(False)
        if self._tiers and not any(b.isVisibleTo(self) for b in self._tiers):  # patch645
            order[-1].setVisible(True)  # never fully empty: keep highest-priority
        self._sync_overflow()  # patch647

    def _sync_overflow(self):  # patch647 item3: spilled buttons -> '»' menu
        hidden = [b for b in self._tiers if not b.isVisibleTo(self)]
        if not hidden:
            if self._overflow is not None:
                self._overflow.setVisible(False)
            return
        if self._overflow is None:
            self._overflow = QPushButton("»", self)
            self._overflow.setCursor(Qt.CursorShape.PointingHandCursor)
            self._overflow.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            self._menu = QMenu(self._overflow)
            self._overflow.clicked.connect(
                lambda: self._menu.exec(self._overflow.mapToGlobal(self._overflow.rect().bottomLeft())))
            self._lay.addWidget(self._overflow)
        self._menu.clear()
        for b in sorted(hidden, key=lambda x: -self._prio.get(x, 100)):
            act = self._menu.addAction(self._labels.get(b, b.text()))
            cb = self._onclick.get(b)
            if cb:
                act.triggered.connect(cb)
        self._overflow.setVisible(True)

    def _apply_layout(self, avail):  # patch642: was resizeEvent body
        if avail <= 0:
            return
        if self._overflow is not None:  # patch650: reset BEFORE any early return
            self._overflow.setVisible(False)
        for b in self._tiers:
            b.setVisible(True)
        # 0. promote NARROWEST-tier buttons back up while the WIDER tier still fits
        guard_up = 0
        while guard_up < 64:
            guard_up += 1
            cand = None
            for btn, tiers in self._tiers.items():
                if self._tier_index(btn) > 0:
                    i = self._tier_index(btn)
                    up = self._render(tiers[i - 1], self._counts.get(btn, 0)) if hasattr(self, '_render') else tiers[i - 1]
                    cur = btn.text()
                    btn.setText(up)
                    if self._natural_width(self._min_sp) <= avail:
                        cand = btn  # promotion fits - keep it
                        break
                    btn.setText(cur)  # revert; doesn't fit
            if cand is None:
                break
        # 1. try max spacing; compress toward min if needed
        if self._natural_width(self._max_sp) <= avail:
            self._lay.setSpacing(self._max_sp)
            self._sync_overflow()  # patch650: clear menu on the fits path
            return
        self._lay.setSpacing(self._min_sp)
        # 2. still overflow at min spacing -> demote WIDEST demotable btn (policy B)
        guard = 0
        while self._natural_width(self._min_sp) > avail and guard < 64:
            guard += 1
            # widest button that still has a shorter tier
            cand = None
            cand_w = -1
            for btn, tiers in self._tiers.items():
                if self._tier_index(btn) < len(tiers) - 1:
                    bw = btn.sizeHint().width()
                    if bw > cand_w:
                        cand_w, cand = bw, btn
            if cand is None:
                break  # all at shortest tier - floor reached
            nxt = self._tier_index(cand) + 1
            cand.setText(self._render(self._tiers[cand][nxt], self._counts.get(cand, 0)))
        self._spill_floor(avail)  # patch642

    def resizeEvent(self, e):  # patch642: self-measure unless container-driven
        super().resizeEvent(e)
        if not self._driven:
            self._apply_layout(self.width())
