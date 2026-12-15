"""Snapshots panel — state-navigation tab.

Thin grey-blue handle, persisted split sizes. Restore routes through confirm()
(checkbox + Learn-more link). app_config passed in from main_window."""

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QComboBox,
    QPushButton,
    QLabel,
    QInputDialog,
    QMessageBox,
    QSizePolicy,
    QSplitter,
)
from PySide6.QtCore import Qt

from craftwerk.ui_qt.components.workshop import WorkshopPanel
from craftwerk.ui_qt.shared import theme

_HANDLE = f"QSplitter::handle {{ background:{theme.HAIRLINE}; }} QSplitter::handle:hover {{ background:{theme.ACCENT_BLUE}; }}"
_SELECT = f"background:{theme.SELECT_BG}; color:{theme.FG};"


class _SnapshotSection(QWidget):
    def __init__(self, controller, app_config=None, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._cfg = app_config
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_create = QPushButton("+  Create snapshot")
        self.btn_restore = QPushButton(">  Restore")
        self.btn_restore.setEnabled(False)
        self.btn_create.setStyleSheet(
            f"QPushButton {{ background:{theme.BG_HEADER}; color:{theme.FG}; border:1px solid {theme.HAIRLINE};   border-radius:5px; padding:6px 14px; }} QPushButton:hover {{ border-color:{theme.ACCENT_BLUE}; }}"
        )
        self.btn_restore.setStyleSheet(
            f"QPushButton {{ background:{theme.GOOD_DIM}; color:{theme.GOOD}; border:1px solid {theme.GOOD};   border-radius:5px; padding:6px 16px; font-weight:600; }} QPushButton:hover:enabled {{ border-color:{theme.GOOD}; }} QPushButton:disabled {{ color:{theme.FG_FAINT}; border-color:{theme.BG_RAISED}; background:{theme.BG_HEADER}; }}"
        )
        bar.addWidget(self.btn_create)
        bar.addWidget(self.btn_restore)
        bar.addStretch(1)
        # sort + active marker
        self.sort_box = QComboBox()
        self.sort_box.addItems(["created", "name"])
        self.sort_box.setStyleSheet(
            f"QComboBox {{ background:{theme.BG_HEADER}; color:{theme.FG_MUTE}; border:1px solid {theme.BG_RAISED};   border-radius:5px; padding:4px 8px; }}"
        )
        _saved = self._cfg.settings.get("snapshot_sort") if self._cfg else None
        if _saved in ("created", "name"):
            self.sort_box.setCurrentText(_saved)
        self.sort_box.currentTextChanged.connect(self._on_sort_changed)
        bar.addWidget(self.sort_box)
        root.addLayout(bar)

        self.split = QSplitter(Qt.Horizontal)
        self.split.setHandleWidth(3)
        self.split.setChildrenCollapsible(False)
        self.split.setStyleSheet(_HANDLE)

        self.list = QListWidget()
        self.list.setMinimumWidth(120)
        self.list.setStyleSheet(
            f"QListWidget {{ background:{theme.BG}; color:{theme.FG}; border:1px solid {theme.BG_HEADER};   border-radius:5px; padding:4px; outline:none; }} QListWidget::item {{ padding:7px 8px; border-radius:4px; }} QListWidget::item:selected {{ "
            + _SELECT
            + " }"
        )

        self.detail = QLabel("Select a snapshot to see its details.")
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.RichText)
        self.detail.setMinimumWidth(180)
        self.detail.setStyleSheet(
            f"QLabel {{ color:{theme.FG}; background:{theme.BG}; border:1px solid {theme.BG_HEADER};   border-radius:5px; padding:12px 16px; }}"
        )

        self.split.addWidget(self.list)
        self.split.addWidget(self.detail)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 2)
        root.addWidget(self.split, 1)

        self.btn_create.clicked.connect(self._on_create)
        self.btn_restore.clicked.connect(self._on_restore)
        self.list.currentItemChanged.connect(self._on_select)
        if hasattr(controller, "spine_changed"):
            controller.spine_changed.connect(self._on_spine_changed)
        self.split.splitterMoved.connect(lambda *_: self._save_sizes())
        self.refresh()
        self._restore_sizes()

    def _save_sizes(self):
        if self._cfg is None:
            return
        self._cfg.settings.update({"snapshot_split_sizes": self.split.sizes()})
        self._cfg.save()

    def _restore_sizes(self):
        sizes = self._cfg.settings.get("snapshot_split_sizes") if self._cfg else None
        self.split.setSizes(sizes if sizes else [260, 460])

    def _on_sort_changed(self, _txt):
        if self._cfg is not None:
            self._cfg.settings.update({"snapshot_sort": self.sort_box.currentText()})
            self._cfg.save()
        self.refresh()

    def refresh(self):
        from agentkern import session_store as _store

        self.list.clear()
        self.detail.setText("Select a snapshot to see its details.")
        self.btn_restore.setEnabled(False)
        try:
            sid = self._controller.chat_session_id
            snaps = _store.list_snapshots(sid) or []
        except Exception as _e:
            self.detail.setText("Could not load snapshots: " + str(_e))
            return
        if self.sort_box.currentText() == "name":
            snaps = sorted(snaps, key=lambda s: (s["name"] or "").lower())
        # else: store order = newest-created first (e.seq DESC)
        from agentkern import store_compaction

        try:
            _active = store_compaction.active_restore_snapshot_id(sid)
        except Exception:
            _active = None
        from PySide6.QtGui import QColor, QFont

        _sel_row = None
        for i, s in enumerate(snaps):
            it = QListWidgetItem(s["name"])
            it.setData(Qt.UserRole, s)
            if _active and s["event_id"] == _active:
                it.setForeground(QColor(theme.GOOD))
                f = QFont()
                f.setBold(True)
                it.setFont(f)
                it.setToolTip("active - the chat view is restored to this snapshot")
                _sel_row = i
            self.list.addItem(it)
        if _sel_row is not None:
            self.list.setCurrentRow(_sel_row)
        if not snaps:
            self.detail.setText(
                f"No snapshots yet.<br><br><span style='color:{theme.FG_MUTE}'>Create one to capture this instant of your project &mdash; code and conversation together.</span>"
            )

    def _on_select(self, cur, _prev):
        if cur is None:
            self.btn_restore.setEnabled(False)
            self.detail.setText("Select a snapshot to see its details.")
            return
        s = cur.data(Qt.UserRole)
        self.btn_restore.setEnabled(True)
        sha = (s.get("fs_sha") or "")[:8] or "(none)"
        mono = f"font-family:Consolas,Menlo,monospace; color:{theme.LINK_ALT};"
        dim = f"color:{theme.FG_MUTE};"
        self.detail.setText(
            f"<div style='font-size:14px; color:{theme.FG_BRIGHT}; margin-bottom:10px;'>" + s["name"] + "</div>"
            "<div style='" + dim + "'>chat ceiling</div>"
            "<div style='" + mono + " margin-bottom:8px;'>seq &le; " + str(s["chat_until_seq"]) + "</div>"
            "<div style='" + dim + "'>git sha</div>"
            "<div style='" + mono + " margin-bottom:8px;'>" + sha + "</div>"
            "<div style='" + dim + "'>event seq</div>"
            "<div style='" + mono + " margin-bottom:8px;'>" + str(s.get("seq")) + "</div>"
            "<div style='" + dim + "'>created</div>"
            "<div style='" + mono + "'>" + str(s.get("ts")) + "</div>"
        )

    def _on_spine_changed(self, *_):
        """The chat's rows changed: re-read now if shown, else at the next show."""
        if self.isVisible():
            self.refresh()
        else:
            self._stale = True

    def showEvent(self, ev):
        super().showEvent(ev)
        if getattr(self, "_stale", False):
            self._stale = False
            self.refresh()

    def _on_create(self):
        name, ok = QInputDialog.getText(self, "Create snapshot", "Snapshot name:")
        if not ok or not name.strip():
            return
        eid = self._controller.create_snapshot_now(name.strip())
        if eid is None:
            QMessageBox.warning(self, "Snapshot", "Create failed - see System Log.")
        self.refresh()

    def _on_restore(self):
        it = self.list.currentItem()
        if it is None:
            return
        s = it.data(Qt.UserRole)
        from craftwerk.ui_qt.shared.confirm import confirm

        body = (
            "Restore <b>" + s["name"] + "</b>?<br><br>"
            "This checks out the snapshot's git sha (dirty edits are stashed "
            "first) and truncates the chat view to its ceiling. The current "
            "state stays in history (append-only)."
        )
        if self._cfg is not None:
            ok = confirm(
                self, self._cfg, "snapshot.restore", "Restore snapshot", body, help_anchor="snapshots.md#git-sha"
            )
        else:
            ok = (
                QMessageBox.question(self, "Restore snapshot", body.replace("<b>", "").replace("</b>", ""))
                == QMessageBox.Yes
            )
        if not ok:
            return
        if not self._controller.do_restore_snapshot(s["event_id"]):
            QMessageBox.warning(self, "Restore", "Restore failed - see System Log.")
        self.refresh()


class SnapshotsPanel(WorkshopPanel):
    def __init__(self, controller, app_config=None, parent=None):
        super().__init__(parent)
        self._controller = controller
        self.snapshot_section = _SnapshotSection(controller, app_config, self)
        self.add_section("Snapshots", self.snapshot_section)

    def refresh(self):
        self.snapshot_section.refresh()
