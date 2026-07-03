"""ResponsiveHeader: collapse lowest-priority tree columns by width class.

Same priority vocabulary as ResponsiveBar: each column gets a priority (lower spills
first). On a narrowing width class, low-priority columns hide via setColumnHidden;
they return when width does. Column 0 (the name/primary) is never hidden."""
from dev_center.ui_qt.shared.qtcompat import QHeaderView  # noqa: F401 (binding pin)


class ResponsiveHeader:
    def __init__(self, tree_view, priorities=None):
        """tree_view: a QTreeView/QTreeWidget. priorities: {col:int}, lower hides first.
        Col 0 is always kept. Unlisted cols default priority 100."""
        self._tv = tree_view
        self._prio = dict(priorities or {})

    def _cols(self):
        m = self._tv.model()
        return m.columnCount() if m is not None else 0

    def apply(self, width_class):
        """width_class: 'full' | 'compact' | 'min'. Show all at full; hide the N
        lowest-priority (non-zero) cols at compact; more at min."""
        n = self._cols()
        if n <= 1:
            return
        for c in range(n):  # reset
            self._tv.setColumnHidden(c, False)
        if width_class == 'full':
            return
        hide_n = 1 if width_class == 'compact' else max(1, (n - 1) // 2 + 1)
        order = sorted(range(1, n), key=lambda c: self._prio.get(c, 100))
        for c in order[:hide_n]:
            self._tv.setColumnHidden(c, True)

    def subscribe_to(self, container):
        """Drive off a ResponsiveContainer's width class (concert with bars)."""
        container.width_class_changed.connect(self.apply)
        if container.width_class:
            self.apply(container.width_class)
