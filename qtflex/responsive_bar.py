"""Responsive action bar: compress spacing first, then demote widest button's
label tier (longest-first), on resize. One algorithm, N panels (READ_FIRST s6)."""
from qtflex.qtcompat import (
    QWidget, QHBoxLayout, QPushButton, QSizePolicy, QMenu, Qt)


class ResponsiveBar(QWidget):
    def __init__(self, parent=None, min_spacing=1, max_spacing=6,
                 margins=(5, 0, 5, 5), spill=True, demote="staged", compact_counts=False):
        super().__init__(parent)
        self._min_sp = min_spacing
        self._max_sp = max_spacing
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(*margins)
        self._lay.setSpacing(max_spacing)
        self._lay.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        # tiered buttons: {btn: [tier0(widest)..tierN(shortest)]}
        self._tiers = {}
        self._passthrough = []  # fixed widgets (dropdowns/LEDs), never demoted
        self._driven = False        # WHY: container-driven vs self-measure
        self._spill = spill  # WHY: False = no overflow menu
        self._demote_mode = demote  # WHY: staged | uniform (uniform TODO)
        self._compact_counts = compact_counts  # WHY: 1082 -> 1.1k
        self._tier_i = {}  # WHY: btn -> tier index, STATE not text-derived
        self._prio = {}             # WHY: btn -> priority (lower spills first)
        self._overflow = None       # WHY: lazy '»' spill button
        self._labels = {}           # WHY: btn -> menu label
        self._onclick = {}          # WHY: btn -> handler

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
        btn.setMinimumWidth(0)
        btn.setMinimumSize(0, 0)  # WHY: kill text-derived min hint
        self._tiers[btn] = list(tiers)
        self._prio[btn] = priority
        self._labels[btn] = tiers[-1]  # WHY: shortest tier = menu label
        self._onclick[btn] = on_click
        self._counts[btn] = 0
        self._tier_i[btn] = 0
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
        w = sum(x.sizeHint().width() for x in widgets if x.isVisibleTo(self))
        m = self._lay.contentsMargins()
        vis = sum(1 for x in widgets if x.isVisibleTo(self))
        return w + m.left() + m.right() + spacing * max(0, vis - 1)

    def _fmt_n(self, n):
        if not self._compact_counts or n < 1000:
            return str(n)
        if n < 1000000:
            return f"{n/1000:.1f}k".replace(".0k", "k")
        return f"{n/1000000:.1f}M".replace(".0M", "M")
    def _render(self, tmpl, n):
        return tmpl.format(n=self._fmt_n(n)) if "{n}" in tmpl else tmpl

    def _tier_index(self, btn):
        return self._tier_i.get(btn, 0)  # WHY: state, not text-derived

    def set_count(self, btn, n):
        self._counts[btn] = n
        i = self._tier_index(btn)
        btn.setText(self._render(self._tiers[btn][i], n))
        if getattr(self, '_last_avail', 0) > 0:  # WHY: count growth = width change
            self._apply_layout(self._last_avail + self._lay.contentsMargins().left() + self._lay.contentsMargins().right())

    def subscribe_to(self, container):
        """Drive layout off a ResponsiveContainer's width, not our own.
        Bars sharing one container demote in concert. Each maps class->own depth."""
        self._driven = True
        container.width_changed.connect(self._apply_layout)  # WHY: every resize, avail width direct
        self._apply_layout(container.width())

    def _spill_floor(self, avail):
        if not self._spill:
            need = self._natural_width(self._min_sp)
            if need > avail:  # WHY: floor clamp - never paint past edges
                vis = [b for b in self._tiers if b.isVisibleTo(self)]
                total = sum(b.sizeHint().width() for b in vis) or 1
                fixed = need - total
                budget = max(avail - fixed, len(vis) * 12)
                for b in vis:
                    b.setMaximumWidth(max(12, int(budget * b.sizeHint().width() / total)))
            return
        """At shortest-tier floor and still overflowing: hide lowest-priority
        buttons into a '»' menu. Reversible - shown again when width returns."""
        order = sorted(self._tiers, key=lambda b: self._prio.get(b, 100))
        for b in order[:-1]:  # WHY: keep the highest-priority one, never empty
            if b.isVisible() and self._natural_width(self._min_sp) > avail:
                b.setVisible(False)
        hidden = [b for b in self._tiers if not b.isVisible()]
        for b in order:  # restore highest-priority-first while it fits
            if not b.isVisible():
                b.setVisible(True)
                if self._natural_width(self._min_sp) > avail:
                    b.setVisible(False)
        if self._tiers and not any(b.isVisibleTo(self) for b in self._tiers):
            order[-1].setVisible(True)  # never fully empty: keep highest-priority
        self._sync_overflow()

    def _sync_overflow(self):  # WHY: spilled buttons -> '»' menu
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

    def _apply_layout(self, avail):  # WHY: was resizeEvent body
        _m = self._lay.contentsMargins()
        avail = avail - _m.left() - _m.right()  # WHY: callers pass OUTER width
        if avail <= 0:
            return
        self._last_avail = avail
        for b in self._tiers:
            b.setMaximumWidth(16777215)  # WHY: undo floor clamp
        if self._overflow is not None:  # WHY: reset BEFORE any early return
            self._overflow.setVisible(False)
        for b in self._tiers:
            b.setVisible(True)
        # 0. promote NARROWEST-tier buttons back up while the WIDER tier still fits
        guard_up = 0
        while guard_up < 64:
            guard_up += 1
            cand = None
            _order = sorted(self._tiers.items(), key=lambda kv: -(self._tier_index(kv[0]) / max(len(kv[1]) - 1, 1)))  # WHY: deepest FRACTION promotes first
            for btn, tiers in _order:
                if self._tier_index(btn) > 0:
                    i = self._tier_index(btn)
                    up = self._render(tiers[i - 1], self._counts.get(btn, 0)) if hasattr(self, '_render') else tiers[i - 1]
                    cur = btn.text()
                    btn.setText(up)
                    if self._natural_width(self._min_sp) + 24 <= avail:  # WHY: hysteresis band > one demote step
                        cand = btn  # promotion fits - keep it
                        self._tier_i[btn] = i - 1
                        break
                    btn.setText(cur)  # revert; doesn't fit
                    break  # WHY: deepest-fraction gets first refusal - no fall-through
            if cand is None:
                break
        # 1. try max spacing; compress toward min if needed
        if self._natural_width(self._max_sp) <= avail:
            self._lay.setSpacing(self._max_sp)
            self._sync_overflow()  # WHY: clear menu on the fits path
            return
        self._lay.setSpacing(self._min_sp)
        # 2. still overflow at min spacing -> demote WIDEST demotable btn (policy B)
        guard = 0
        while self._natural_width(self._min_sp) > avail and guard < 64:
            guard += 1
            # widest button that still has a shorter tier
            cand = None
            cand_key = None
            for btn, tiers in self._tiers.items():
                if self._tier_index(btn) < len(tiers) - 1:
                    frac = (self._tier_index(btn) + 1) / (len(tiers) - 1)  # WHY: TARGET fraction after step
                    key = (frac, -btn.sizeHint().width())  # lowest target first
                    if cand_key is None or key < cand_key:
                        cand_key, cand = key, btn
            if cand is None:
                break  # all at shortest tier - floor reached
            nxt = self._tier_index(cand) + 1
            cand.setText(self._render(self._tiers[cand][nxt], self._counts.get(cand, 0)))
            self._tier_i[cand] = nxt
        self._spill_floor(avail)

    def resizeEvent(self, e):  # WHY: self-measure unless container-driven
        super().resizeEvent(e)
        if not self._driven:
            self._apply_layout(self.width())
