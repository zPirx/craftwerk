"""Snapshots panel (patch349) — the state-navigation tab.
Sections: Snapshots (live). Scenarios + Tutorials are future tenants (§F1/§F5),
not built. A lens over the snapshots table; never touches the store directly —
reads via session_store, acts via the controller (create/restore live there)."""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QLabel, QInputDialog, QMessageBox, QSizePolicy)
from PySide6.QtCore import Qt

from dev_center.ui_qt.components.workshop import WorkshopPanel


class _SnapshotSection(QWidget):
    """List + detail + Create/Restore. controller owns create/restore;
    this widget is a projection + button surface only."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._controller = controller
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        bar = QHBoxLayout()
        self.btn_create = QPushButton("+ Create snapshot")
        self.btn_restore = QPushButton("Restore selected")
        self.btn_refresh = QPushButton("Refresh")
        self.btn_restore.setEnabled(False)
        for b in (self.btn_create, self.btn_restore, self.btn_refresh):
            bar.addWidget(b)
        bar.addStretch(1)
        root.addLayout(bar)

        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(220)
        self.detail = QLabel("No snapshot selected.")
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet("color:#c9d1d9; padding:6px;")
        body.addWidget(self.list, 1)
        body.addWidget(self.detail, 1)
        root.addLayout(body, 1)

        self.btn_create.clicked.connect(self._on_create)
        self.btn_restore.clicked.connect(self._on_restore)
        self.btn_refresh.clicked.connect(self.refresh)
        self.list.currentItemChanged.connect(self._on_select)

        self.refresh()

    def refresh(self):
        """Pull snapshots via session_store (shim -> store_compaction). Newest first."""
        from dev_center.core import session_store as _store
        self.list.clear()
        self.detail.setText("No snapshot selected.")
        self.btn_restore.setEnabled(False)
        try:
            sid = self._controller.chat_session_id
            snaps = _store.list_snapshots(sid) or []
        except Exception as _e:
            self.detail.setText(f"Could not load snapshots: {_e}")
            return
        for s in snaps:
            label = f"{s['name']}  (seq<={s['chat_until_seq']})"
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, s)
            self.list.addItem(it)
        if not snaps:
            self.detail.setText("No snapshots yet. Create one to capture this instant.")

    def _on_select(self, cur, _prev):
        if cur is None:
            self.btn_restore.setEnabled(False)
            self.detail.setText("No snapshot selected.")
            return
        s = cur.data(Qt.UserRole)
        self.btn_restore.setEnabled(True)
        sha = (s.get("fs_sha") or "")[:8] or "(none)"
        self.detail.setText(
            f"Name:  {s['name']}\n"
            f"Chat ceiling (seq):  {s['chat_until_seq']}\n"
            f"Git sha:  {sha}\n"
            f"Event seq:  {s.get('seq')}\n"
            f"Created:  {s.get('ts')}")

    def _on_create(self):
        name, ok = QInputDialog.getText(self, "Create snapshot", "Snapshot name:")
        if not ok or not name.strip():
            return
        eid = self._controller.create_snapshot_now(name.strip())
        if eid is None:
            QMessageBox.warning(self, "Snapshot", "Create failed — see System Log.")
        self.refresh()

    def _on_restore(self):
        it = self.list.currentItem()
        if it is None:
            return
        s = it.data(Qt.UserRole)
        msg = (f"Restore '{s['name']}'?\n\n"
               "This checks out the snapshot's git sha (dirty edits are stashed "
               "first) and truncates the chat view to its ceiling. The current "
               "state stays in history (append-only).")
        if QMessageBox.question(self, "Restore snapshot", msg) != QMessageBox.Yes:
            return
        ok = self._controller.do_restore_snapshot(s["event_id"])
        if not ok:
            QMessageBox.warning(self, "Restore", "Restore failed — see System Log.")
        self.refresh()


class SnapshotsPanel(WorkshopPanel):
    """Central-tab shell reusing WorkshopPanel's section mechanism.
    v1: one live section (Snapshots). Scenarios/Tutorials are future sections."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._controller = controller
        self.snapshot_section = _SnapshotSection(controller, self)
        self.add_section("Snapshots", self.snapshot_section)

    def refresh(self):
        self.snapshot_section.refresh()
