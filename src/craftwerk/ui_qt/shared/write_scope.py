"""Which files the agent may write in a project: the whole project, the sandbox folders, or folders the user names.

Stored as jail_roots in the project's .agentkern/agent.json - a file the agent can never write, so only the user
widens the scope. Unset, agentkern keeps the agent to the sandbox folders; [] opens the whole project (0.1.7)."""

import json
import os
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from craftwerk.ui_qt.shared import theme

WHOLE, SANDBOX, FOLDERS = "whole", "sandbox", "folders"
SANDBOX_FOLDERS = ("test_agent", ".agentkern")
CHOICES = (
    (WHOLE, "Whole project", "The agent may change any file in the project, except its own policy files."),
    (
        SANDBOX,
        "Sandbox folders only",
        "The agent may change files only in test_agent/ and .agentkern/; the rest of the project is read-only to it.",
    ),
    (FOLDERS, "Chosen folders", "The agent may change files only in the folders you list."),
)


def project_root():
    return Path(os.environ.get("AGENTKERN_PROJECT_ROOT") or ".").resolve()


def _file(root):
    from agentkern.config import project_data_dir

    return project_data_dir(root) / "agent.json"


def read_scope(root):
    """(mode, folders, chosen) - chosen is False where agent.json names no scope, which the engine reads as sandbox."""
    try:
        data = json.loads(_file(root).read_text(encoding="utf-8"))
    except Exception:
        data = {}
    roots = data.get("jail_roots")
    if roots is None:
        return SANDBOX, list(SANDBOX_FOLDERS), False
    roots = [str(r) for r in roots]
    if not roots:
        return WHOLE, [], True
    if sorted(roots) == sorted(SANDBOX_FOLDERS):
        return SANDBOX, roots, True
    return FOLDERS, roots, True


def parse_folders(text):
    """Folders inside the project from a comma-separated line; absolute paths and .. parts are dropped."""
    out = []
    for part in (text or "").replace(";", ",").split(","):
        p = part.strip()
        if not p or os.path.isabs(p) or ".." in Path(p).parts:
            continue
        p = p.strip("/")
        if p and p not in out:
            out.append(p)
    return out


def write_scope(root, mode, folders=()):
    """Save the scope in agent.json, keeping its other keys -> the jail_roots written."""
    if mode == FOLDERS and not folders:
        raise ValueError("name at least one folder")
    roots = [] if mode == WHOLE else list(SANDBOX_FOLDERS) if mode == SANDBOX else list(folders)
    f = _file(root)
    data = {}
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            raise ValueError(f"{f} is not readable JSON ({e}) - fix it by hand first") from e
    f.parent.mkdir(parents=True, exist_ok=True)
    data["jail_roots"] = roots
    f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return roots


class WriteScopeEditor(QWidget):
    """The three choices, a folder line for the third, and one line saying what the choice allows."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.combo = QComboBox()
        for mode, label, _desc in CHOICES:
            self.combo.addItem(label, mode)
        self.folders = QLineEdit()
        self.folders.setPlaceholderText("folders, comma separated - e.g. src, tests")
        row.addWidget(self.combo)
        row.addWidget(self.folders, 1)
        lay.addLayout(row)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        lay.addWidget(self.note)
        self.combo.currentIndexChanged.connect(self._on_mode)
        self.folders.editingFinished.connect(self.changed.emit)
        self._sync()

    def _sync(self):
        mode = self.combo.currentData()
        self.folders.setVisible(mode == FOLDERS)
        self.note.setText(next(d for m, _l, d in CHOICES if m == mode))

    def _on_mode(self, _index):
        self._sync()
        self.changed.emit()

    def set_scope(self, mode, folders):
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(self.combo.findData(mode))
        self.combo.blockSignals(False)
        self.folders.setText(", ".join(folders) if mode == FOLDERS else "")
        self._sync()

    def value(self):
        mode = self.combo.currentData()
        return mode, (parse_folders(self.folders.text()) if mode == FOLDERS else [])
