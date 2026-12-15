"""Favorites panel — quick-access list of files/scripts/presets.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QAction
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem, QMenu,
    QSizePolicy,
)
from craftwerk.ui_qt.shared import theme

class FavoritesPanel(QWidget):
    """Favorites grouped by type: a file or script opens, a preset JSON loads, a dir: entry loads its folder preset.
    Stored as a flat list of absolute paths under settings['favorites'], a folder favorite prefixed dir:.
    Section headers are not clickable; right-click offers Open in Editor and Remove from Favorites."""
    open_requested              = Signal(Path)
    load_preset_requested       = Signal(str)   # absolute path to a .json
    load_preset_dir_requested   = Signal(str)   # absolute path to a folder

    def __init__(self, project_path, app_config):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.project_path = project_path
        self.app_config = app_config
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.list = QListWidget()
        self.list.setStyleSheet(
            f'QListWidget {{ background: {theme.EDITOR_BG}; border: none; font-size: 11px; }} QListWidget::item {{ padding: 2px 4px; }} QListWidget::item:selected {{ background: {theme.HAIRLINE}; }}'
        )
        self.list.itemDoubleClicked.connect(self._on_double_click)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.show_menu)
        layout.addWidget(self.list)
        self.refresh()

    # ── Classification ────────────────────────────────────────────────

    def _classify(self, entry):
        """Returns ('file' | 'script' | 'preset' | 'preset_dir', path_str)."""
        if entry.startswith("dir:"):
            return "preset_dir", entry[4:]
        from pathlib import Path as _P
        p = _P(entry)
        # Preset = .json under .craftwerk/context/
        try:
            p.relative_to(
                _P(self.project_path) / ".craftwerk" / "context")
            if p.suffix == ".json":
                return "preset", entry
        except ValueError:
            pass
        # Script = anything under .craftwerk/scripts/
        try:
            p.relative_to(_P(self.project_path) / ".craftwerk" / "scripts")
            return "script", entry
        except ValueError:
            pass
        return "file", entry

    def _exists(self, entry):
        """Does the path a favorite names exist - relative to the project, or absolute?"""
        p = Path(entry[4:] if entry.startswith("dir:") else entry)
        return (p if p.is_absolute() else Path(self.project_path) / p).exists()

    # ── Render ────────────────────────────────────────────────────────

    def refresh(self):
        self.list.clear()
        favs = self.app_config.settings.get("favorites", [])
        groups = {"file": [], "script": [], "preset": [], "preset_dir": []}
        for f in favs:
            kind, p = self._classify(f)
            groups[kind].append((p, f))

        labels = [
            ("file",       "── files ──"),
            ("script",     "── scripts ──"),
            ("preset",     "── presets ──"),
            ("preset_dir", "── preset folders ──"),
        ]
        for kind, header in labels:
            entries = groups[kind]
            if not entries:
                continue
            hdr_item = QListWidgetItem(header)
            hdr_item.setFlags(Qt.ItemFlag.NoItemFlags)
            hdr_item.setForeground(QColor(theme.FG_FAINT))
            f = hdr_item.font(); f.setBold(True); hdr_item.setFont(f)
            self.list.addItem(hdr_item)
            for display_path, raw_entry in sorted(entries, key=lambda x: x[0].lower()):
                from pathlib import Path as _P
                name = _P(display_path).name
                icon_prefix = {
                    "file":       "  ",
                    "script":     "  📜 ",
                    "preset":     "  📌 ",
                    "preset_dir": "  📁 ",
                }[kind]
                item = QListWidgetItem(icon_prefix + name)
                if not self._exists(raw_entry):  # a renamed or deleted path stays listed, marked, until removed
                    item.setText(icon_prefix + name + "  (missing)")
                    item.setForeground(QColor(theme.FG_DISABLED))
                    item.setToolTip(display_path + " does not exist - right-click to remove it")
                item.setData(Qt.UserRole, raw_entry)
                item.setData(Qt.UserRole + 1, kind)
                self.list.addItem(item)

    def _on_double_click(self, item):
        kind = item.data(Qt.UserRole + 1)
        raw = item.data(Qt.UserRole)
        if not kind or not raw:
            return
        if kind in ("file", "script"):
            self.open_requested.emit(Path(raw))
        elif kind == "preset":
            self.load_preset_requested.emit(raw)
        elif kind == "preset_dir":
            # raw starts with "dir:" — strip it
            self.load_preset_dir_requested.emit(raw[4:])

    def show_menu(self, pos):
        item = self.list.itemAt(pos)
        if not item or item.flags() == Qt.ItemFlag.NoItemFlags:
            return
        kind = item.data(Qt.UserRole + 1)
        raw = item.data(Qt.UserRole)
        menu = QMenu(self)
        menu.setStyleSheet(
            f'background-color: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};')

        # "Open in Editor" override — works for every type, including
        # presets (opens the JSON) and preset folders (no-op for now).
        if kind != "preset_dir":
            act_open = QAction("Open in Editor", self)
            act_open.triggered.connect(
                lambda: self.open_requested.emit(Path(raw)))
            menu.addAction(act_open)

        if kind == "preset":
            act_load = QAction("Load preset (select files)", self)
            act_load.triggered.connect(
                lambda: self.load_preset_requested.emit(raw))
            menu.addAction(act_load)
        elif kind == "preset_dir":
            act_load = QAction("Load all presets in folder", self)
            act_load.triggered.connect(
                lambda: self.load_preset_dir_requested.emit(raw[4:]))
            menu.addAction(act_load)

        act_rem = QAction("Remove from Favorites", self)
        act_rem.triggered.connect(lambda: self.remove_fav(raw))
        menu.addAction(act_rem)
        menu.exec(self.list.mapToGlobal(pos))

    def remove_fav(self, raw_entry):
        favs = self.app_config.settings.get("favorites", [])
        if raw_entry in favs:
            favs.remove(raw_entry)
            self.app_config.settings["favorites"] = favs
            self.app_config.save()
            self.refresh()

    def add_favs(self, paths):
        favs = self.app_config.settings.get("favorites", [])
        added = False
        for p in paths:
            s = str(p)
            if s not in favs:
                favs.append(s)
                added = True
        if added:
            self.app_config.settings["favorites"] = favs
            self.app_config.save()
            self.refresh()
