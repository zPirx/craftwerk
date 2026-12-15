"""Library panel — read-only product help over assets/help/.

QSplitter(nav | reader) with a thin grey-blue handle; its size and the tree's expand state persist in app_config.
The nav is grouped from the headers of index.md."""

import re
from pathlib import Path
from PySide6.QtWidgets import QWidget, QHBoxLayout, QTreeWidget, QTreeWidgetItem, QTextBrowser, QSizePolicy, QSplitter
from PySide6.QtCore import Qt
from craftwerk.ui_qt.shared import theme

_HANDLE = (
    f"QSplitter::handle {{ background:{theme.SCROLL}; }} QSplitter::handle:hover {{ background:{theme.SCROLL_HOVER}; }}"
)
_SELECT = f"background:{theme.SELECT_BG}; color:{theme.FG_BRIGHT};"


# the help pages ship inside the package, beside the other UI assets
_HELP_DIR = Path(__file__).resolve().parents[1] / "assets" / "help"


def _parse_index_groups(text):
    groups, cur = [], None
    link = re.compile(r"\[([^\]]+)\]\(([^)]+\.md)\)")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            cur = (s[3:].strip(), [])
            groups.append(cur)
        elif s.startswith("- ") and cur is not None:
            m = link.search(s)
            if m:
                cur[1].append((m.group(1), m.group(2)))
    return groups


class LibraryPanel(QWidget):
    def __init__(self, app_config=None, parent=None):
        super().__init__(parent)
        self._cfg = app_config
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root = QHBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(0)

        self.split = QSplitter(Qt.Horizontal)
        self.split.setHandleWidth(3)
        self.split.setChildrenCollapsible(False)
        self.split.setStyleSheet(_HANDLE)

        self.nav = QTreeWidget()
        self.nav.setHeaderHidden(True)
        self.nav.setIndentation(14)
        self.nav.setMinimumWidth(140)
        self.nav.setStyleSheet(
            f"QTreeWidget {{ background:{theme.BG}; color:{theme.FG}; border:1px solid {theme.HAIRLINE};   border-radius:4px; outline:none; padding:4px; }} QTreeWidget::item {{ padding:3px 2px; }} QTreeWidget::item:selected {{ "
            + _SELECT
            + " }"
        )

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setMinimumWidth(240)
        self.view.setStyleSheet(
            f"QTextBrowser {{ background:{theme.BG}; color:{theme.FG}; border:1px solid {theme.HAIRLINE};   border-radius:4px; padding:10px 14px; }}"
        )

        self.split.addWidget(self.nav)
        self.split.addWidget(self.view)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 3)
        root.addWidget(self.split)

        self.nav.currentItemChanged.connect(self._on_nav)
        self.nav.itemExpanded.connect(lambda _i: self._save_expanded())
        self.nav.itemCollapsed.connect(lambda _i: self._save_expanded())
        self.view.anchorClicked.connect(self._on_anchor)
        self.split.splitterMoved.connect(lambda *_: self._save_sizes())
        self._populate()
        self._restore_sizes()

    def _save_sizes(self):
        if self._cfg is None:
            return
        self._cfg.settings.update({"library_split_sizes": self.split.sizes()})
        self._cfg.save()

    def _restore_sizes(self):
        sizes = self._cfg.settings.get("library_split_sizes") if self._cfg else None
        self.split.setSizes(sizes if sizes else [220, 620])

    def _save_expanded(self):
        if self._cfg is None:
            return
        state = {}
        for i in range(self.nav.topLevelItemCount()):
            it = self.nav.topLevelItem(i)
            state[it.text(0)] = it.isExpanded()
        self._cfg.settings.update({"library_nav_expanded": state})
        self._cfg.save()

    def _populate(self):
        self.nav.clear()
        d = _HELP_DIR
        idx = d / "index.md"
        groups = _parse_index_groups(idx.read_text()) if idx.exists() else []
        saved = (self._cfg.settings.get("library_nav_expanded", {}) if self._cfg else {}) or {}
        if groups:
            for gtitle, topics in groups:
                ghead = QTreeWidgetItem([gtitle])
                ghead.setData(0, Qt.UserRole, None)
                f = ghead.font(0)
                f.setBold(True)
                ghead.setFont(0, f)
                ghead.setForeground(0, Qt.gray)
                self.nav.addTopLevelItem(ghead)
                for label, fname in topics:
                    child = QTreeWidgetItem(["  " + label])
                    child.setData(0, Qt.UserRole, fname)
                    ghead.addChild(child)
                ghead.setExpanded(saved.get(gtitle, True))
        else:
            for f in sorted(d.glob("*.md")) if d.exists() else []:
                it = QTreeWidgetItem([f.stem.replace("_", " ").title()])
                it.setData(0, Qt.UserRole, f.name)
                self.nav.addTopLevelItem(it)
        first = self._first_loadable()
        if first is not None:
            self.nav.setCurrentItem(first)

    def _first_loadable(self):
        it = self.nav.topLevelItem(0)
        while it is not None:
            if it.data(0, Qt.UserRole):
                return it
            if it.childCount():
                return it.child(0)
            it = self.nav.itemBelow(it)
        return None

    def _load(self, filename):
        f = _HELP_DIR / filename
        if not f.exists():
            self.view.setMarkdown("# Not found\n\n`" + filename + "` is missing.")
            return
        try:
            self.view.setMarkdown(f.read_text())
        except Exception as e:
            self.view.setPlainText("Could not render " + filename + ": " + str(e))

    def _on_nav(self, cur, _prev):
        if cur is None:
            return
        fname = cur.data(0, Qt.UserRole)
        if fname:
            self._load(fname)

    def _on_anchor(self, url):
        name = url.fileName() or url.toString()
        if name.endswith(".md"):
            self.open_topic(name)

    def open_topic(self, target):
        if "#" in target:
            fname, anchor = target.split("#", 1)
        else:
            fname, anchor = target, None
        if not fname.endswith(".md"):
            fname += ".md"
        it = self.nav.topLevelItem(0)
        while it is not None:
            if it.data(0, Qt.UserRole) == fname:
                self.nav.setCurrentItem(it)
                break
            it = self.nav.itemBelow(it)
        else:
            self._load(fname)
        if anchor:
            self.view.scrollToAnchor(anchor)
