"""Responsive action bar: compress spacing first, then demote widest button's
label tier (longest-first), on resize. One algorithm, N panels (READ_FIRST s6)."""
from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QSizePolicy
from PySide6.QtCore import Qt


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

    def add_button(self, tiers, tooltip=None, on_click=None,
                   style=None, cursor=True):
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
        w = sum(x.sizeHint().width() for x in widgets)
        m = self._lay.contentsMargins()
        return w + m.left() + m.right() + spacing * max(0, len(widgets) - 1)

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

    def resizeEvent(self, e):
        super().resizeEvent(e)
        avail = self.width()
        if avail <= 0:
            return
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
