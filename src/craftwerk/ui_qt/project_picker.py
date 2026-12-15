from pathlib import Path
from PySide6.QtCore import Qt, Slot, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QFileDialog,
    QInputDialog,
    QMessageBox,
    QWidget,
    QCheckBox,
    QGridLayout,
    QFrame,
    QSplitter,
    QPlainTextEdit,
)
from craftwerk.ui_qt.shared import load_projects
from craftwerk.ui_qt.shared.swallowed import swallowed
from craftwerk.ui_qt.shared import theme, save_project, remove_project_from_list, scaffold_craftwerk

ONBOARD_PREFLIGHT_PROMPT = (
    "Onboard this project — phase 0 (Pre-Flight Analysis). Check your 'Available skills' "
    "list in the system prompt to find the exact file path for the `onboard-preflight` "
    "skill. Use `read_file` to read it, then execute its instructions. "
    "When done, suggest I run the Generate Project Map phase next."
)

from datetime import datetime as _dt_picker

ONBOARD_MAP_PROMPT = (
    "Onboard this project — phase 1 (Project Map). Check your 'Available skills' "
    "list in the system prompt to find the exact file path for the `onboard-map` "
    "skill. Use `read_file` to read it, then execute its instructions. "
    "When done, suggest I run the Generate Knowledge phase next."
)
ONBOARD_KNOWLEDGE_PROMPT = (
    "Onboard this project — phase 2 (Knowledge Base). Check your 'Available skills' "
    "list for the `onboard-knowledge` skill. Read it via `read_file` and follow it. "
    "When done, suggest I run the Generate Presets phase next."
)
ONBOARD_PRESETS_PROMPT = (
    "Onboard this project — phase 3 (Context Presets). Check your 'Available skills' "
    "list for the `onboard-presets` skill. Read it via `read_file` and follow it. "
    "Propose the preset list to me before writing any files."
)


def _is_unonboarded(project_path):
    """True if agent_instructions.md still contains the scaffold
    template's italic placeholder (i.e. the user has not run the map
    phase or edited the file yet)."""
    from agentkern.config import project_data_dir, resolve_instructions_path

    inst = resolve_instructions_path(project_data_dir(Path(project_path)))
    if not inst.exists():
        return False
    try:
        text = inst.read_text(encoding="utf-8")
    except Exception:
        return False
    return "_Fill in the top-level structure of this project" in text


def _link_qss(color_idle, color_hover, size=12, weight="bold"):
    return (
        f"QPushButton {{ background: transparent; border: none; "
        f"font-size: {size}px; font-weight: {weight}; "
        f"padding: 4px 8px; color: {color_idle}; }} "
        f"QPushButton:hover  {{ color: {color_hover}; }} "
        f"QPushButton:pressed{{ padding-top: 5px; padding-bottom: 3px; }} "
        f"QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}"
    )


def _format_size(n_bytes):
    n = float(n_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} {unit}"
        n /= 1024.0
    return f"{n:.1f} PB"


def _format_age(ts):
    import time

    if not ts:
        return "—"
    delta = time.time() - ts
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)} min ago"
    if delta < 86400:
        return f"{int(delta // 3600)} hr ago"
    if delta < 86400 * 30:
        return f"{int(delta // 86400)} days ago"
    if delta < 86400 * 365:
        return f"{int(delta // (86400 * 30))} months ago"
    return f"{int(delta // (86400 * 365))} years ago"


def _scan_project_metrics(project_path):
    import os
    from agentkern.scanner import scan_files

    old_cwd = os.getcwd()
    try:
        os.chdir(project_path)
        files = list(scan_files(apply_excludes=True))
    except Exception:
        files = []
    finally:
        try:
            os.chdir(old_cwd)
        except Exception:
            pass

    total_files = len(files)
    total_bytes = 0
    most_recent_mtime = 0.0
    ext_counts = {}

    for rel in files:
        full = project_path / rel
        try:
            st = full.stat()
        except Exception:
            continue
        total_bytes += st.st_size
        if st.st_mtime > most_recent_mtime:
            most_recent_mtime = st.st_mtime
        ext = rel.suffix.lower() or "(no ext)"
        ext_counts[ext] = ext_counts.get(ext, 0) + 1

    top_exts = sorted(ext_counts.items(), key=lambda kv: kv[1], reverse=True)[:3]

    return {
        "scanned_at": _dt_picker.now().isoformat(),
        "total_files": total_files,
        "total_bytes": total_bytes,
        "most_recent_mtime": most_recent_mtime,
        "top_exts": top_exts,
    }


def _load_cached_metrics(project_path):
    import json

    f = Path(project_path) / ".craftwerk" / "metrics.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_metrics(project_path, metrics):
    import json

    dc = Path(project_path) / ".craftwerk"
    dc.mkdir(parents=True, exist_ok=True)
    (dc / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")


def _project_modified_ts(project_path, cached_metrics):
    if cached_metrics and cached_metrics.get("most_recent_mtime"):
        return cached_metrics["most_recent_mtime"]
    try:
        return Path(project_path).stat().st_mtime
    except Exception:
        return 0.0


# [polish-r2] LLM pre-flight dialog
class LLMPreflightDialog(QDialog):
    """Shown before an onboarding phase fires if no LLM server is reachable.
    Offers a model dropdown and a Yes/No choice. On Yes, starts the LLM
    server and waits briefly for it to come up before returning."""

    def __init__(self, app_config, parent=None):
        super().__init__(parent)
        self.app_config = app_config
        self.setWindowTitle("Start LLM Server?")
        self.setStyleSheet(f"background-color: {theme.BG_DEEP}; color: {theme.EDITOR_FG};")
        self.resize(440, 210)
        self.user_chose_start = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        msg = QLabel(
            "No LLM server is reachable on the configured host/port.\n\n"
            "Onboarding requires a running model. Start one now?"
        )
        msg.setWordWrap(True)
        msg.setStyleSheet(f"color: {theme.EDITOR_FG}; font-size: 12px;")
        layout.addWidget(msg)

        row = QHBoxLayout()
        row.setSpacing(8)
        lbl = QLabel("Model:")
        lbl.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        row.addWidget(lbl)

        self.cmb = QComboBox()
        self.cmb.setStyleSheet(
            f"QComboBox {{ background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; border: 1px solid {theme.BORDER_RAISED}; padding: 2px 6px; font-size: 11px; }}"
        )
        import yaml
        from pathlib import Path as _P

        models_dir = _P.home() / ".config" / "craftwerk" / "models"
        names = []
        if models_dir.exists():
            for f in models_dir.glob("*.yaml"):
                try:
                    data = yaml.safe_load(f.read_text()) or {}
                    if "model_name" in data:
                        names.append(data["model_name"])
                except Exception:
                    pass
        self.cmb.addItems(names)
        saved = self.app_config.settings.get("llm_model", "")
        if saved in names:
            self.cmb.setCurrentText(saved)
        row.addWidget(self.cmb, 1)
        layout.addLayout(row)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet(f"color: {theme.LINK_ALT}; font-weight: bold; font-size: 12px;")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_status.setVisible(False)
        layout.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_no = QPushButton("No, cancel onboarding")
        self.btn_no.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_no.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme.FG_MUTE}; font-size: 11px; border: none; padding: 6px 10px; }} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}"
        )
        self.btn_no.clicked.connect(self.reject)

        self.btn_yes = QPushButton("Yes, start server")
        self.btn_yes.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_yes.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme.GOOD}; font-weight: bold; font-size: 11px; border: none; padding: 6px 10px; }} QPushButton:hover {{ color: {theme.GOOD_HOVER}; }}"
        )
        self.btn_yes.clicked.connect(self._on_yes)

        btn_row.addWidget(self.btn_no)
        btn_row.addWidget(self.btn_yes)
        layout.addLayout(btn_row)

    def _on_yes(self):
        model = self.cmb.currentText().strip()
        if not model:
            return
        self.app_config.settings["llm_model"] = model
        self.app_config.save()
        self.user_chose_start = True

        # Disable UI to prevent duplicate clicks
        self.cmb.setEnabled(False)
        self.btn_no.setEnabled(False)
        self.btn_yes.setEnabled(False)
        self.lbl_status.setVisible(True)

        try:
            from craftwerk.ui_qt.shared import llm_manager

            llm_manager.start_server(model)
        except Exception:
            pass

        # Start the async polling loop
        from PySide6.QtCore import QTimer

        self.poll_attempts = 0
        self.max_attempts = 300  # Up to 60 seconds (at 200ms intervals)
        self.spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._poll_server)
        self.poll_timer.start(200)
        self._poll_server()

    def _poll_server(self):
        frame = self.spinner_frames[self.poll_attempts % len(self.spinner_frames)]
        self.lbl_status.setText(f"{frame} Server starting... please be patient.")
        self.poll_attempts += 1

        # Give it a tiny bit of breathing room before doing heavy network pings
        if self.poll_attempts > 2 and _llm_is_up(self.app_config, timeout=0.05):
            self.poll_timer.stop()
            self.lbl_status.setText("✓ Server is online!")
            self.lbl_status.setStyleSheet(f"color: {theme.GOOD}; font-weight: bold; font-size: 12px;")
            from PySide6.QtCore import QTimer

            QTimer.singleShot(800, self.accept)
            return

        if self.poll_attempts >= self.max_attempts:
            self.poll_timer.stop()
            self.lbl_status.setText("⚠ Timed out waiting. Proceeding anyway.")
            self.lbl_status.setStyleSheet(f"color: {theme.WARN}; font-weight: bold; font-size: 12px;")
            from PySide6.QtCore import QTimer

            QTimer.singleShot(2000, self.accept)


def _llm_is_up(app_config, timeout=0.6):
    """True HTTP probe of the active model's host/port. Returns True only if
    the server responds to /v1/models (meaning weights are loaded)."""
    import urllib.request
    import urllib.error
    import yaml
    from pathlib import Path as _P

    host, port = "127.0.0.1", 8080
    model = app_config.settings.get("llm_model", "")
    models_dir = _P.home() / ".config" / "craftwerk" / "models"
    if model and models_dir.exists():
        for f in models_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(f.read_text()) or {}
            except Exception:
                continue
            if data.get("model_name") != model:
                continue
            sp = data.get("server_parameters", {}) or {}
            host = (sp.get("host", {}) or {}).get("default", "127.0.0.1")
            port = int((sp.get("port", {}) or {}).get("default", 8080))
            break
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"

    url = f"http://{host}:{port}/v1/models"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "craftwerk-probe"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return 200 <= r.status < 500
    except Exception:
        return False


# [/polish-r2]


class WelcomeWindow(QDialog):
    """Project picker. After accept() it exposes selected_path (Path or None), initial_prompt (str) and
    initial_agent_mode ("review" or "")."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Craftwerk | Projects")
        self.resize(980, 620)
        # Scoped styling. Use objectName selectors and only target widgets
        # we explicitly want decorated — no inherited borders or backgrounds
        # leaking onto QLabel.
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.BG_DEEP}; color: {theme.EDITOR_FG}; }}QLabel {{ color: {theme.EDITOR_FG}; background: transparent; border: none; }}QCheckBox {{ color: {theme.EDITOR_FG}; background: transparent; border: none; }}QCheckBox:hover {{ color: {theme.FG_BRIGHT}; }}#projectList {{ background-color: {theme.EDITOR_BG}; border: 1px solid {theme.HAIRLINE};   color: {theme.EDITOR_FG}; font-size: 13px; padding: 4px; }}#projectList::item {{ padding: 3px 8px; }}#projectList::item:hover {{ background-color: {theme.HAIRLINE}; }}#projectList::item:selected {{ background-color: {theme.SELECT_BG}; color: {theme.FG_BRIGHT}; }}#detailsPanel {{ background-color: {theme.EDITOR_BG}; border: 1px solid {theme.HAIRLINE};   border-radius: 6px; }}QSplitter::handle:horizontal {{ background: {theme.HAIRLINE}; width: 4px; }}QSplitter::handle:horizontal:hover {{ background: {theme.LINK_ALT}; }}"
        )
        self.selected_path = None
        self.initial_prompt = ""
        self.initial_agent_mode = ""

        self._sort_key = "modified"
        self._sort_dir = "desc"

        # ── Outer splitter ───────────────────────────────────────────
        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        outer.addWidget(self.splitter)
        self._build_project_list()
        dlay = self._build_details()
        self._build_llm_server(dlay)
        self._build_environment(dlay)
        self._build_onboarding(dlay)
        self._install_wheel_filter()

    def _build_project_list(self):
        """The left pane: the sorted project list, its header and the add and create buttons."""
        # ── Left pane ────────────────────────────────────────────────
        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 8, 0)
        left_lay.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Projects")
        title.setStyleSheet(f"color: {theme.LINK_ALT}; font-size: 14px; font-weight: bold;")
        hdr.addWidget(title)
        hdr.addStretch()

        self.btn_sort_name = QPushButton("by name ▲")
        self.btn_sort_name.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sort_name.clicked.connect(lambda: self._toggle_sort("name"))
        hdr.addWidget(self.btn_sort_name)

        sep_lbl = QLabel("·")
        sep_lbl.setStyleSheet(f"color: {theme.FG_DISABLED};")
        hdr.addWidget(sep_lbl)

        self.btn_sort_mod = QPushButton("modified ▼")
        self.btn_sort_mod.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sort_mod.clicked.connect(lambda: self._toggle_sort("modified"))
        hdr.addWidget(self.btn_sort_mod)

        self._refresh_sort_button_styles()
        left_lay.addLayout(hdr)

        self.project_list = QListWidget()
        self.project_list.setObjectName("projectList")
        self.project_list.itemSelectionChanged.connect(self.on_project_selected)
        self.project_list.itemDoubleClicked.connect(self.open_selected_project)
        self.project_list.itemActivated.connect(self.open_selected_project)  # Enter opens
        left_lay.addWidget(self.project_list, 1)

        # Add / Create row
        add_row = QVBoxLayout()
        add_row.setContentsMargins(0, 4, 0, 0)
        add_row.setSpacing(2)

        self.btn_add = QPushButton("➕ Add existing codebase")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet(_link_qss("{theme.LINK_ALT}", "{theme.HIGHLIGHT}"))
        self.btn_add.clicked.connect(self.add_existing)
        add_row.addWidget(self.btn_add, alignment=Qt.AlignmentFlag.AlignLeft)

        self.btn_create = QPushButton("➕ Create new project")
        self.btn_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create.setStyleSheet(_link_qss("{theme.LINK_ALT}", "{theme.HIGHLIGHT}"))
        self.btn_create.clicked.connect(self.create_empty)
        add_row.addWidget(self.btn_create, alignment=Qt.AlignmentFlag.AlignLeft)
        left_lay.addLayout(add_row)

        self.splitter.addWidget(left)

    def _build_details(self):
        """The right pane's details: the project's name, metrics and the open and start actions."""
        # ── Right pane ───────────────────────────────────────────────
        self.right = QWidget()
        self.right.setObjectName("detailsPanel")
        self.right_layout = QVBoxLayout(self.right)
        self.right_layout.setContentsMargins(20, 18, 20, 18)
        self.right_layout.setSpacing(12)

        self.lbl_empty = QLabel("No projects yet — add or create one on the left.")
        self.lbl_empty.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 13px;")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.right_layout.addWidget(self.lbl_empty)

        self.details = QWidget()
        dlay = QVBoxLayout(self.details)
        dlay.setContentsMargins(0, 0, 0, 0)
        dlay.setSpacing(10)

        self.lbl_det_name = QLabel()
        self.lbl_det_name.setStyleSheet(f"color: {theme.LINK_ALT}; font-size: 20px; font-weight: bold;")
        dlay.addWidget(self.lbl_det_name)

        self.lbl_det_path = QLabel()
        self.lbl_det_path.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        self.lbl_det_path.setWordWrap(True)
        dlay.addWidget(self.lbl_det_path)

        # ── Metrics row: 2x2 grid, label and value sit close, two pairs
        # ── separated by a fixed gap. No column stretch — no pill frames.
        metrics_box = QWidget()
        mlay = QGridLayout(metrics_box)
        mlay.setContentsMargins(0, 6, 0, 6)
        mlay.setHorizontalSpacing(8)
        mlay.setVerticalSpacing(4)

        def _mk_label(text):
            l = QLabel(text)
            l.setStyleSheet(
                f"color: {theme.FG_FAINT}; font-size: 11px; background: transparent; border: none; padding: 0;"
            )
            return l

        def _mk_value():
            l = QLabel("—")
            l.setStyleSheet(
                f"color: {theme.EDITOR_FG}; font-size: 13px; background: transparent; border: none; padding: 0;"
            )
            return l

        # Row 0: Files | <value>     [gap]     Last opened | <value>
        mlay.addWidget(_mk_label("Files"), 0, 0)
        self.val_files = _mk_value()
        mlay.addWidget(self.val_files, 0, 1)
        mlay.addWidget(_mk_label("Last opened"), 0, 3)
        self.val_opened = _mk_value()
        mlay.addWidget(self.val_opened, 0, 4)
        # Row 1: Size  | <value>     [gap]     Top types   | <value>
        mlay.addWidget(_mk_label("Size"), 1, 0)
        self.val_size = _mk_value()
        mlay.addWidget(self.val_size, 1, 1)
        mlay.addWidget(_mk_label("Top types"), 1, 3)
        self.val_types = _mk_value()
        mlay.addWidget(self.val_types, 1, 4)

        # Gap column between the two pairs (col 2). Push everything left
        # by setting trailing-column stretch.
        mlay.setColumnMinimumWidth(2, 40)
        mlay.setColumnStretch(5, 1)
        dlay.addWidget(metrics_box)

        # Refresh metrics line
        refresh_row = QHBoxLayout()
        refresh_row.setContentsMargins(0, 0, 0, 0)
        self.lbl_metrics_stamp = QLabel()
        self.lbl_metrics_stamp.setStyleSheet(
            f"color: {theme.FG_FAINT}; font-size: 10px; background: transparent; border: none; padding: 0;"
        )
        refresh_row.addWidget(self.lbl_metrics_stamp)
        self.btn_refresh_metrics = QPushButton("↻ refresh metrics")
        self.btn_refresh_metrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_metrics.setStyleSheet(_link_qss(theme.FG_MUTE, theme.EDITOR_FG, size=11))
        self.btn_refresh_metrics.clicked.connect(self._refresh_current_metrics)
        refresh_row.addWidget(self.btn_refresh_metrics)
        refresh_row.addSpacing(10)
        refresh_row.addStretch()
        dlay.addLayout(refresh_row)

        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.HLine)
        sep1.setStyleSheet(f"color: {theme.HAIRLINE};")
        dlay.addWidget(sep1)

        # ── Action row — all together on the left, no stretch ────────
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)

        self.btn_open = QPushButton("▶ Open Project")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.setStyleSheet(_link_qss(theme.GOOD, theme.GOOD_HOVER, size=13))
        self.btn_open.clicked.connect(self.open_selected_project)
        actions.addWidget(self.btn_open)
        # open without keeping the chat store
        from craftwerk.ui_qt.shared import incognito as _incog

        self.cb_incognito = QCheckBox("incognito")
        self.cb_incognito.setToolTip(_incog.CAVEATS)
        actions.addWidget(self.cb_incognito)
        # per-project start flag ('cw' -> launch via --p-cw)
        from PySide6.QtWidgets import QLineEdit

        self.ed_flag = QLineEdit()
        self.ed_flag.setPlaceholderText("start flag (--p-...)")
        self.ed_flag.setFixedWidth(140)
        self.ed_flag.editingFinished.connect(self._save_flag)
        actions.addWidget(self.ed_flag)

        self.btn_rename = QPushButton("✎ Rename")
        self.btn_rename.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rename.setStyleSheet(_link_qss(theme.FG_MUTE, theme.EDITOR_FG))
        self.btn_rename.clicked.connect(self.rename_project)
        actions.addWidget(self.btn_rename)

        self.btn_remove = QPushButton("✕ Remove from list")
        self.btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_remove.setStyleSheet(_link_qss(theme.BAD, theme.BAD_HOVER))
        self.btn_remove.clicked.connect(self.remove_project)
        actions.addWidget(self.btn_remove)

        actions.addStretch()
        dlay.addLayout(actions)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"color: {theme.HAIRLINE};")
        dlay.addWidget(sep2)
        return dlay

    def _build_llm_server(self, dlay):
        """The LLM server row: model, start and stop controls, and the mini terminal following its log."""
        # ── LLM Server ───────────────────────────────────────────────
        llm_main_row = QHBoxLayout()
        llm_main_row.setContentsMargins(0, 0, 0, 0)
        llm_main_row.setSpacing(12)

        # Left Column: Title + Controls
        llm_left_col = QVBoxLayout()
        llm_left_col.setContentsMargins(0, 0, 0, 0)
        llm_left_col.setSpacing(8)

        llm_title = QLabel(
            f"LLM Server <span style='color: {theme.FG_FAINT}; font-size: 11px; font-weight: normal;'>(start before onboarding)</span>"
        )
        llm_title.setStyleSheet(
            f"color: {theme.LINK_ALT}; font-size: 13px; font-weight: bold; background: transparent; border: none;"
        )
        llm_title.setTextFormat(Qt.TextFormat.RichText)
        llm_left_col.addWidget(llm_title)

        llm_controls_row = QHBoxLayout()
        llm_controls_row.setContentsMargins(0, 0, 0, 0)
        llm_controls_row.setSpacing(8)

        self.cmb_model = QComboBox()
        self.cmb_model.setStyleSheet(
            f"QComboBox {{ background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; font-size: 11px; border: 1px solid {theme.BORDER_RAISED}; padding: 2px 4px; }}"
        )

        import yaml
        from agentkern.config import AppConfig

        self.temp_cfg = AppConfig()
        models_dir = Path.home() / ".config" / "craftwerk" / "models"
        model_names = []
        for f in models_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(f.read_text())
                if data and "model_name" in data:
                    model_names.append(data["model_name"])
            except Exception as e:
                swallowed(f"preset {f.name}", e)
        self.cmb_model.addItems(model_names)
        saved_model = self.temp_cfg.settings.get("llm_model", "")
        if saved_model in model_names:
            self.cmb_model.setCurrentText(saved_model)
        self.cmb_model.currentTextChanged.connect(
            lambda t: [self.temp_cfg.settings.update({"llm_model": t}), self.temp_cfg.save()]
        )

        llm_controls_row.addWidget(self.cmb_model)

        self.btn_llm_start = QPushButton("▶ Start")
        self.btn_llm_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_llm_start.setStyleSheet(_link_qss(theme.GOOD, theme.GOOD_HOVER, size=11))

        self.btn_llm_stop = QPushButton("⏹ Stop")
        self.btn_llm_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_llm_stop.setStyleSheet(_link_qss(theme.BAD, theme.BAD_HOVER, size=11))

        self.lbl_llm_status = QLabel("● off")
        self.lbl_llm_status.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 11px; padding: 0;")

        llm_controls_row.addWidget(self.btn_llm_start)
        llm_controls_row.addWidget(self.btn_llm_stop)
        llm_controls_row.addWidget(self.lbl_llm_status)
        llm_controls_row.addStretch()

        llm_left_col.addLayout(llm_controls_row)
        llm_left_col.addStretch()  # Push everything up to align perfectly

        llm_main_row.addLayout(llm_left_col)

        # Right Column: Tiny terminal

        mini_term_layout = QVBoxLayout()
        mini_term_layout.setContentsMargins(0, 0, 0, 0)
        mini_term_layout.setSpacing(2)

        mini_term_hdr = QHBoxLayout()
        mini_term_hdr.addStretch()
        self.btn_enlarge_term = QPushButton("⤢")
        self.btn_enlarge_term.setToolTip("Pop out logs")
        self.btn_enlarge_term.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_enlarge_term.setStyleSheet(
            f"QPushButton {{ color: {theme.FG_MUTE}; font-size: 13px; background: transparent; border: none; padding: 0; }} QPushButton:hover {{ color: {theme.EDITOR_FG}; }}"
        )

        def _pop_out_terminal():
            from PySide6.QtWidgets import QDialog, QVBoxLayout, QPushButton, QHBoxLayout, QApplication

            dlg = QDialog(self)
            dlg.setWindowTitle("LLM Server Logs")
            dlg.resize(800, 600)
            dlg.setStyleSheet(f"background-color: {theme.BG_DEEP}; color: {theme.EDITOR_FG};")
            lay = QVBoxLayout(dlg)

            txt = QPlainTextEdit()
            txt.setReadOnly(True)
            txt.setStyleSheet(
                f"font-family: 'DejaVu Sans Mono', monospace; font-size: 12px; background: {theme.BG}; color: {theme.HIGHLIGHT}; border: 1px solid {theme.HAIRLINE};"
            )
            txt.setPlainText(self.mini_term.toPlainText())
            sb = txt.verticalScrollBar()
            sb.setValue(sb.maximum())
            lay.addWidget(txt)

            btn_row = QHBoxLayout()
            btn_copy = QPushButton("📋 Copy All")
            btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_copy.setStyleSheet(
                f"QPushButton {{ background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; border: 1px solid {theme.BORDER_RAISED}; padding: 6px 12px; border-radius: 4px; font-weight: bold;}} QPushButton:hover {{ background: {theme.BORDER_RAISED}; }}"
            )
            btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(txt.toPlainText()))
            btn_row.addWidget(btn_copy)

            btn_close = QPushButton("Close")
            btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_close.setStyleSheet(
                f"QPushButton {{ background: {theme.HAIRLINE}; color: {theme.EDITOR_FG}; border: 1px solid {theme.BORDER_RAISED}; padding: 6px 12px; border-radius: 4px; font-weight: bold;}} QPushButton:hover {{ background: {theme.BORDER_RAISED}; }}"
            )
            btn_close.clicked.connect(dlg.accept)
            btn_row.addStretch()
            btn_row.addWidget(btn_close)
            lay.addLayout(btn_row)

            def _append(msg):
                txt.appendPlainText(msg.strip())
                sb = txt.verticalScrollBar()
                sb.setValue(sb.maximum())

            from craftwerk.ui_qt.shared import llm_manager

            llm_manager.log_emitted.connect(_append)
            dlg.exec()
            llm_manager.log_emitted.disconnect(_append)

        self.btn_enlarge_term.clicked.connect(_pop_out_terminal)
        from PySide6.QtWidgets import QLabel as _QL

        self.lbl_term_src = _QL("")
        self.lbl_term_src.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 9px; padding: 0 4px;")
        mini_term_hdr.addWidget(self.lbl_term_src)
        mini_term_hdr.addWidget(self.btn_enlarge_term)

        self.mini_term = QPlainTextEdit()
        self.mini_term.setReadOnly(True)
        self.mini_term.setFixedHeight(75)
        self.mini_term.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mini_term.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mini_term.setStyleSheet(
            f"font-family: 'DejaVu Sans Mono', monospace; font-size: 6px; background: {theme.BG}; color: {theme.HIGHLIGHT}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; padding: 2px;"
        )

        mini_term_layout.addLayout(mini_term_hdr)
        mini_term_layout.addWidget(self.mini_term)
        llm_main_row.addLayout(mini_term_layout, 1)

        dlay.addLayout(llm_main_row)

        from craftwerk.ui_qt.shared import llm_manager

        def _poll_llm_readiness():
            self._startup_tick += 1
            frame = self._startup_frames[self._startup_tick % len(self._startup_frames)]
            self.lbl_llm_status.setText(f"{frame} starting...")

            # Check socket readiness every 1 second (10 ticks * 100ms)
            if self._startup_tick % 10 == 0 and _llm_is_up(self.temp_cfg, timeout=0.1):
                self._startup_timer.stop()
                self.lbl_llm_status.setText("● running")
                self.lbl_llm_status.setStyleSheet(f"color: {theme.GOOD}; font-size: 11px; padding: 0;")
                if hasattr(self, "lbl_ob_llm_status"):
                    self.lbl_ob_llm_status.setText("● LLM: Ready")
                    self.lbl_ob_llm_status.setStyleSheet(
                        f"color: {theme.GOOD}; font-size: 11px; margin-left: 10px; font-weight: bold;"
                    )
                if hasattr(self, "_ob_btn_list"):
                    for b in self._ob_btn_list:
                        b.setEnabled(True)

        self._poll_llm_readiness = _poll_llm_readiness

        def _update_llm_ui(running):
            try:
                if not running:
                    self.lbl_llm_status.setText("● off")
                    self.lbl_llm_status.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 11px; padding: 0;")
                    self.btn_llm_start.setVisible(True)
                    self.btn_llm_stop.setVisible(False)
                    if hasattr(self, "lbl_ob_llm_status"):
                        self.lbl_ob_llm_status.setText("● LLM: Offline")
                        self.lbl_ob_llm_status.setStyleSheet(
                            f"color: {theme.BAD}; font-size: 11px; margin-left: 10px; font-weight: bold;"
                        )
                    if hasattr(self, "_ob_btn_list"):
                        for b in self._ob_btn_list:
                            b.setEnabled(False)
                    if hasattr(self, "_startup_timer"):
                        self._startup_timer.stop()
                else:
                    self.btn_llm_start.setVisible(False)
                    self.btn_llm_stop.setVisible(True)
                    self.lbl_llm_status.setText("⠋ starting...")
                    self.lbl_llm_status.setStyleSheet(f"color: {theme.WARN}; font-size: 11px; padding: 0;")
                    if hasattr(self, "lbl_ob_llm_status"):
                        self.lbl_ob_llm_status.setText("● LLM: Starting")
                        self.lbl_ob_llm_status.setStyleSheet(
                            f"color: {theme.WARN}; font-size: 11px; margin-left: 10px; font-weight: bold;"
                        )
                    if hasattr(self, "_ob_btn_list"):
                        for b in self._ob_btn_list:
                            b.setEnabled(False)

                    from PySide6.QtCore import QTimer

                    if not hasattr(self, "_startup_timer"):
                        self._startup_timer = QTimer(self)
                        self._startup_timer.timeout.connect(self._poll_llm_readiness)
                    self._startup_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
                    self._startup_tick = 0
                    self._startup_timer.start(100)

            except RuntimeError:
                try:
                    llm_manager.status_changed.disconnect(_update_llm_ui)
                except Exception:
                    pass

        llm_manager.status_changed.connect(_update_llm_ui)

        # Connect log stream to mini terminal
        def _append_and_scroll(msg):
            try:
                self.mini_term.appendPlainText(msg.strip())
            except RuntimeError:
                return  # C++ widget deleted (picker closed); source outlives pane
            sb = self.mini_term.verticalScrollBar()
            sb.setValue(sb.maximum())

        llm_manager.log_emitted.connect(_append_and_scroll)

        # live-vs-file source indicator (green = attached QProcess
        # stdout; blue = tailing llama-server.log from a detached server).
        def _update_term_src(*_a):
            try:
                _st = llm_manager.tail_source_state()
                if _st == "live":
                    self.lbl_term_src.setText("live stream")
                    self.lbl_term_src.setStyleSheet(f"color: {theme.GOOD}; font-size: 9px; padding: 0 4px;")
                elif _st == "file":
                    self.lbl_term_src.setText("streaming from log file")
                    self.lbl_term_src.setStyleSheet(f"color: {theme.LINK_ALT}; font-size: 9px; padding: 0 4px;")
                else:
                    self.lbl_term_src.setText("no log source yet")
                    self.lbl_term_src.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 9px; padding: 0 4px;")
            except RuntimeError:
                try:
                    llm_manager.status_changed.disconnect(_update_term_src)
                except Exception:
                    pass

        llm_manager.status_changed.connect(_update_term_src)
        _update_term_src()
        llm_manager.ensure_tail()  # GUI side = app exists, timer can start

        # Check initial state
        from PySide6.QtCore import QProcess

        is_running = llm_manager.process is not None and llm_manager.process.state() == QProcess.ProcessState.Running
        _update_llm_ui(is_running)

        self.btn_llm_start.clicked.connect(lambda: llm_manager.start_server(self.cmb_model.currentText()))
        self.btn_llm_stop.clicked.connect(llm_manager.stop_server)

        sep3 = QFrame()
        sep3.setFrameShape(QFrame.Shape.HLine)
        sep3.setStyleSheet(f"color: {theme.HAIRLINE};")
        dlay.addWidget(sep3)

    def _build_environment(self, dlay):
        """The environment row: the GPU power limit and the Docker sandbox controls."""
        # ── Environment ──────────────────────────────────────────────
        env_title = QLabel("Environment")
        env_title.setStyleSheet(
            f"color: {theme.LINK_ALT}; font-size: 13px; font-weight: bold; background: transparent; border: none;"
        )
        dlay.addWidget(env_title)

        env_row1 = QHBoxLayout()
        env_row1.setContentsMargins(0, 0, 0, 0)
        env_row1.setSpacing(12)

        self.cb_picker_docker = QCheckBox("Use Docker Sandbox")
        self.cb_picker_docker.setChecked(self.temp_cfg.settings.get("sandbox_use_docker", False))
        self.cb_picker_docker.toggled.connect(
            lambda v: [self.temp_cfg.settings.update({"sandbox_use_docker": v}), self.temp_cfg.save()]
        )
        env_row1.addWidget(self.cb_picker_docker)

        self.lbl_docker_status = QLabel("● Docker: checking...")
        self.lbl_docker_status.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 11px;")
        env_row1.addWidget(self.lbl_docker_status)

        self.btn_docker_start = QPushButton("▶ Start Daemon")
        self.btn_docker_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_docker_start.setStyleSheet(_link_qss(theme.GOOD, theme.GOOD_HOVER, size=11))
        self.btn_docker_start.setVisible(False)
        env_row1.addWidget(self.btn_docker_start)

        self.btn_docker_stop = QPushButton("⏹ Stop Daemon")
        self.btn_docker_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_docker_stop.setStyleSheet(_link_qss(theme.BAD, theme.BAD_HOVER, size=11))
        self.btn_docker_stop.setVisible(False)
        env_row1.addWidget(self.btn_docker_stop)

        self.btn_docker_build = QPushButton("🔨 Build Image")
        self.btn_docker_build.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_docker_build.setStyleSheet(_link_qss(theme.WARN, theme.WARN_HOVER, size=11))
        self.btn_docker_build.setToolTip(
            "Builds the 'craftwerk-sandbox' docker image required for execution.\nRebuild this if project requirements change or you need fresh dependencies."
        )
        self.btn_docker_build.setVisible(False)
        env_row1.addWidget(self.btn_docker_build)

        self.btn_docker_remove = QPushButton("🗑 Remove Image")
        self.btn_docker_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_docker_remove.setStyleSheet(_link_qss(theme.BAD, theme.BAD_HOVER, size=11))
        self.btn_docker_remove.setToolTip("Removes the 'craftwerk-sandbox' docker image.")
        self.btn_docker_remove.setVisible(False)
        env_row1.addWidget(self.btn_docker_remove)

        env_row1.addStretch()
        dlay.addLayout(env_row1)

        env_row2 = QHBoxLayout()
        env_row2.setContentsMargins(0, 0, 0, 0)
        env_row2.setSpacing(12)

        self.btn_picker_gpu_now = QPushButton("⚡ Apply GPU")
        self.btn_picker_gpu_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_picker_gpu_now.setStyleSheet(_link_qss(theme.WARN, theme.WARN_HOVER, size=11))

        self.lbl_gpu_status = QLabel("● GPU: checking...")
        self.lbl_gpu_status.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 11px;")
        env_row2.addWidget(self.lbl_gpu_status)

        def _apply_gpu_from_picker():
            import threading
            from craftwerk.main import _apply_gpu_limit
            from PySide6.QtCore import QTimer

            self.btn_picker_gpu_now.setText("Applying...")
            self.btn_picker_gpu_now.setEnabled(False)

            def task():
                ok, msg = _apply_gpu_limit(force=True)

                def _update_ui():
                    if ok:
                        self.btn_picker_gpu_now.setText("✓ Applied")
                        self.btn_picker_gpu_now.setStyleSheet(_link_qss(theme.GOOD, theme.GOOD_HOVER, size=11))
                    else:
                        self.btn_picker_gpu_now.setText("✗ Failed")
                        self.btn_picker_gpu_now.setStyleSheet(_link_qss(theme.BAD, theme.BAD_HOVER, size=11))

                    QTimer.singleShot(
                        2000,
                        lambda: [
                            self.btn_picker_gpu_now.setText("⚡ Apply GPU"),
                            self.btn_picker_gpu_now.setStyleSheet(_link_qss(theme.WARN, theme.WARN_HOVER, size=11)),
                            self.btn_picker_gpu_now.setEnabled(True),
                        ],
                    )

                QTimer.singleShot(0, self, _update_ui)

            threading.Thread(target=task, daemon=True).start()

        def _refresh_gpu_picker():
            from craftwerk.main import _read_current_gpu_state

            state = _read_current_gpu_state()
            if isinstance(state, dict):
                cur_power = state.get("power_w")
                cur_fan = state.get("fan_pct")
            else:
                cur_power = state[0] if state else None
                cur_fan = None

            if cur_power is None:
                self.lbl_gpu_status.setText("● GPU: nvidia-smi not available")
                self.lbl_gpu_status.setStyleSheet(f"color: {theme.BAD}; font-size: 11px;")
                self.btn_picker_gpu_now.setEnabled(False)
                return

            want_power = int(self.temp_cfg.settings.get("gpu_power_limit_w", 350))
            want_fan = int(self.temp_cfg.settings.get("gpu_fan_speed_pct", 33))

            parts = []
            color_ok = True
            if cur_power == want_power:
                parts.append(f"{cur_power}W ✓")
            else:
                parts.append(f"{cur_power}W (target {want_power}W)")
                color_ok = False

            if cur_fan is not None:
                if cur_fan == want_fan:
                    parts.append(f"{cur_fan}% ✓")
                else:
                    parts.append(f"{cur_fan}% (target {want_fan}%)")
                    color_ok = False
            else:
                parts.append("fan ?")

            self.lbl_gpu_status.setText(f"● GPU: {' · '.join(parts)}")
            self.lbl_gpu_status.setStyleSheet(f"color: {theme.GOOD if color_ok else theme.WARN}; font-size: 11px;")

        self.btn_picker_gpu_now.clicked.connect(_apply_gpu_from_picker)
        env_row2.addWidget(self.btn_picker_gpu_now)
        env_row2.addStretch()
        dlay.addLayout(env_row2)

        from craftwerk.ui_qt.shared import system_ops as _so

        def _apply_docker_picker(state):
            if state == "running":
                self.lbl_docker_status.setText("● Docker: running")
                self.lbl_docker_status.setStyleSheet(f"color: {theme.GOOD}; font-size: 11px;")
                self.btn_docker_start.setVisible(False)
                self.btn_docker_stop.setVisible(True)
                self.btn_docker_build.setVisible(True)
                self.btn_docker_remove.setVisible(True)
            elif state == "down":
                self.lbl_docker_status.setText("● Docker: down")
                self.lbl_docker_status.setStyleSheet(f"color: {theme.WARN}; font-size: 11px;")
                self.btn_docker_start.setVisible(True)
                self.btn_docker_stop.setVisible(False)
                self.btn_docker_build.setVisible(False)
                self.btn_docker_remove.setVisible(False)
            else:
                self.lbl_docker_status.setText("● Docker: missing")
                self.lbl_docker_status.setStyleSheet(f"color: {theme.BAD}; font-size: 11px;")
                self.btn_docker_start.setVisible(False)
                self.btn_docker_stop.setVisible(False)
                self.btn_docker_build.setVisible(False)
                self.btn_docker_remove.setVisible(False)

        def _refresh_docker_picker():
            _so.check_docker_state(_apply_docker_picker)

        def _daemon_picker(action):
            def _done(res):
                if res.ok:
                    self.lbl_docker_status.setText(f"● {action}ing...")
                    QTimer.singleShot(1500, _refresh_docker_picker)
                else:
                    self.lbl_docker_status.setText(f"● Error: {res.message()}")

            self.lbl_docker_status.setText(f"● asking to {action}...")
            _so.run_system_op(_so.docker_daemon_argv(action), _so.DAEMON_TIMEOUT_S, _done)

        def _start_docker_picker():
            _daemon_picker("start")

        def _stop_docker_picker():
            _daemon_picker("stop")

        def _shown(btn, ok_text, idle_text):
            return lambda res: _so.show_op_result(btn, res, ok_text, idle_text)

        def _build_docker_image():
            self.btn_docker_build.setText("Building...")
            self.btn_docker_build.setEnabled(False)
            _so.run_system_op(
                _so.docker_build_argv(),
                _so.BUILD_TIMEOUT_S,
                _shown(self.btn_docker_build, "✓ Built", "🔨 Build Image"),
                stdin=_so.DOCKERFILE,
            )

        def _remove_docker_picker():
            self.btn_docker_remove.setText("Removing...")
            self.btn_docker_remove.setEnabled(False)
            _so.run_system_op(
                _so.docker_remove_argv(),
                _so.REMOVE_TIMEOUT_S,
                _shown(self.btn_docker_remove, "✓ Removed", "🗑 Remove Image"),
            )

        self.btn_docker_start.clicked.connect(_start_docker_picker)
        self.btn_docker_stop.clicked.connect(_stop_docker_picker)
        self.btn_docker_build.clicked.connect(_build_docker_image)
        self.btn_docker_remove.clicked.connect(_remove_docker_picker)

        QTimer.singleShot(100, _refresh_docker_picker)
        QTimer.singleShot(100, _refresh_gpu_picker)

        sep_env = QFrame()
        sep_env.setFrameShape(QFrame.Shape.HLine)
        sep_env.setStyleSheet(f"color: {theme.HAIRLINE};")
        dlay.addWidget(sep_env)

    def _build_onboarding(self, dlay):
        """The onboarding section: one button per onboarding phase, each sending its prompt."""
        # ── Onboarding section ───────────────────────────────────────
        ob_hdr_row = QHBoxLayout()
        ob_hdr_row.setContentsMargins(0, 0, 0, 0)

        ob_title = QLabel("Onboarding")
        ob_title.setStyleSheet(
            f"color: {theme.LINK_ALT}; font-size: 13px; font-weight: bold; background: transparent; border: none;"
        )
        ob_hdr_row.addWidget(ob_title)

        self.lbl_ob_llm_status = QLabel("● LLM: Offline")
        self.lbl_ob_llm_status.setStyleSheet(
            f"color: {theme.BAD}; font-size: 11px; margin-left: 10px; font-weight: bold;"
        )
        ob_hdr_row.addWidget(self.lbl_ob_llm_status)
        ob_hdr_row.addStretch()
        dlay.addLayout(ob_hdr_row)

        ob_blurb = QLabel(
            "Let the agent populate this project's documentation in three phases. Each is independently re-runnable."
        )
        ob_blurb.setStyleSheet(
            f"color: {theme.FG_MUTE}; font-size: 11px; background: transparent; border: none; padding-bottom: 2px;"
        )
        ob_blurb.setWordWrap(True)
        dlay.addWidget(ob_blurb)

        self.lbl_onboard_status = QLabel()
        self.lbl_onboard_status.setStyleSheet(
            f"color: {theme.WARN}; font-size: 11px; background: transparent; border: none; padding-bottom: 4px;"
        )
        self.lbl_onboard_status.setWordWrap(True)
        dlay.addWidget(self.lbl_onboard_status)

        self.cb_review = QCheckBox("Use review mode for onboarding")
        self.cb_review.setChecked(True)
        self.cb_review.setStyleSheet(f"color: {theme.EDITOR_FG}; font-size: 13px; font-weight: bold; padding-top: 6px;")
        dlay.addWidget(self.cb_review)

        lbl_review_desc = QLabel(
            "Intercepts the agent's file writes and shows a side-by-side diff so you can <b>Apply</b> or <b>Discard</b> changes. Highly recommended."
        )
        lbl_review_desc.setStyleSheet(
            f"color: {theme.FG_MUTE}; font-size: 11px; margin-left: 22px; padding-bottom: 6px;"
        )
        lbl_review_desc.setWordWrap(True)
        dlay.addWidget(lbl_review_desc)

        self.cb_ob_thinking = QCheckBox("Enable agent thinking (reasoning)")
        self.cb_ob_thinking.setChecked(self.temp_cfg.settings.get("enable_thinking", True))
        self.cb_ob_thinking.setStyleSheet(f"color: {theme.EDITOR_FG}; font-size: 13px; font-weight: bold;")
        dlay.addWidget(self.cb_ob_thinking)

        lbl_thinking_desc = QLabel(
            "Lets the agent use a private reasoning channel before responding. Disabling saves tokens but reduces planning quality. This choice only applies to the upcoming onboarding session."
        )
        lbl_thinking_desc.setTextFormat(Qt.TextFormat.PlainText)
        lbl_thinking_desc.setStyleSheet(
            f"color: {theme.FG_MUTE}; font-size: 11px; margin-left: 22px; padding-bottom: 6px;"
        )
        lbl_thinking_desc.setWordWrap(True)
        dlay.addWidget(lbl_thinking_desc)

        self.txt_extra_instructions = QPlainTextEdit()
        self.txt_extra_instructions.setPlaceholderText("Additional instructions for the agent (optional)...")
        self.txt_extra_instructions.setMaximumHeight(60)
        self.txt_extra_instructions.setStyleSheet(
            f"background: {theme.BG_DEEP}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; padding: 4px; font-size: 11px;"
        )
        dlay.addWidget(self.txt_extra_instructions)

        # Blue buttons — match the rest of the nav. Color is no longer
        # the carrier of meaning; the subheader and prerequisite note are.
        ob_btns = QVBoxLayout()
        ob_btns.setSpacing(0)
        ob_btns.setContentsMargins(0, 2, 0, 0)

        def _make_ob_btn(phase_lbl, btn_text, prompt):
            row = QHBoxLayout()
            row.setSpacing(6)
            row.setContentsMargins(0, 0, 0, 0)
            lbl = QLabel(phase_lbl)
            lbl.setStyleSheet(f"color: {theme.FG_FAINT}; font-size: 11px; font-weight: bold;")
            btn = QPushButton(btn_text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(_link_qss("{theme.LINK_ALT}", "{theme.HIGHLIGHT}"))
            btn.clicked.connect(lambda: self._open_with_onboard(prompt))
            btn.setEnabled(False)  # Disabled by default until LLM is ready
            row.addWidget(lbl)
            row.addWidget(btn)
            row.addStretch()
            ob_btns.addLayout(row)
            return btn

        self.btn_gen_preflight = _make_ob_btn("Phase 0:", "🔍 Pre-flight codebase analysis", ONBOARD_PREFLIGHT_PROMPT)
        self.btn_gen_map = _make_ob_btn("Phase 1:", "📋 Generate project map", ONBOARD_MAP_PROMPT)
        self.btn_gen_kb = _make_ob_btn("Phase 2:", "📚 Generate findings", ONBOARD_KNOWLEDGE_PROMPT)
        self.btn_gen_presets = _make_ob_btn("Phase 3:", "📌 Generate context presets", ONBOARD_PRESETS_PROMPT)

        self._ob_btn_list = [self.btn_gen_preflight, self.btn_gen_map, self.btn_gen_kb, self.btn_gen_presets]
        dlay.addLayout(ob_btns)

        prereq = QLabel(
            "Requires an active LLM connection (local or API). "
            "The project should contain source files for the agent to analyze."
        )
        prereq.setStyleSheet(
            f"color: {theme.FG_FAINT}; font-size: 10px; background: transparent; border: none; padding-top: 6px;"
        )
        prereq.setWordWrap(True)
        dlay.addWidget(prereq)

        dlay.addStretch()
        self.details.setVisible(False)
        self.right_layout.addWidget(self.details, 1)

        self.splitter.addWidget(self.right)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([320, 640])

        self.refresh_list()
        self._restore_picker_state()

    def _install_wheel_filter(self):
        """Install the wheel filter over the finished window."""
        # [polish-r3-wheel-pk]
        try:
            from craftwerk.ui_qt.shared.wheel_filter import _install_wheel_filter_globally

            _install_wheel_filter_globally(self, self.temp_cfg)
        except Exception:
            pass  # [polish-r3-picker-state]

    # ── Sort handling ───────────────────────────────────────────────
    def _toggle_sort(self, key):
        if self._sort_key == key:
            self._sort_dir = "asc" if self._sort_dir == "desc" else "desc"
        else:
            self._sort_key = key
            self._sort_dir = "asc" if key == "name" else "desc"
        self._refresh_sort_button_styles()
        self.refresh_list(preserve_selection=True)

    def _refresh_sort_button_styles(self):
        arrow_n = "▲" if self._sort_dir == "asc" else "▼"
        arrow_m = "▲" if self._sort_dir == "asc" else "▼"

        active_qss = _link_qss("{theme.LINK_ALT}", "{theme.HIGHLIGHT}", size=11)
        muted_qss = _link_qss(theme.FG_FAINT, theme.EDITOR_FG, size=11, weight="normal")

        self.btn_sort_name.setText(f"by name {arrow_n}")
        self.btn_sort_name.setStyleSheet(active_qss if self._sort_key == "name" else muted_qss)

        self.btn_sort_mod.setText(f"modified {arrow_m}")
        self.btn_sort_mod.setStyleSheet(active_qss if self._sort_key == "modified" else muted_qss)

    def _sorted_projects(self):
        raw = list(self.projects_data)
        reverse = self._sort_dir == "desc"
        if self._sort_key == "name":
            raw.sort(key=lambda p: p["name"].lower(), reverse=reverse)
        else:

            def _mod_key(p):
                cached = _load_cached_metrics(Path(p["path"]))
                return _project_modified_ts(Path(p["path"]), cached)

            raw.sort(key=_mod_key, reverse=reverse)
        return raw

    # ── List management ─────────────────────────────────────────────
    def refresh_list(self, preserve_selection=False):
        keep_name = None
        if preserve_selection:
            items = self.project_list.selectedItems()
            if items:
                keep_name = items[0].data(Qt.UserRole)["name"]

        self.project_list.clear()
        self.projects_data = load_projects()

        if not self.projects_data:
            self.lbl_empty.setVisible(True)
            self.details.setVisible(False)
            return

        for p in self._sorted_projects():
            item = QListWidgetItem(p["name"])
            item.setData(Qt.UserRole, p)
            self.project_list.addItem(item)

        self.lbl_empty.setVisible(False)

        target_row = 0
        # default = most recently opened project (auto-mark on startup)
        _lo = [
            (self.project_list.item(i).data(Qt.UserRole).get("last_opened", ""), i)
            for i in range(self.project_list.count())
        ]
        if _lo:
            target_row = max(_lo)[1]
        if keep_name:
            for i in range(self.project_list.count()):
                if self.project_list.item(i).data(Qt.UserRole)["name"] == keep_name:
                    target_row = i
                    break
        self.project_list.setCurrentRow(target_row)
        self.project_list.setFocus()  # arrow keys browse the list, not the header

    @Slot()
    def on_project_selected(self):
        items = self.project_list.selectedItems()
        if not items:
            return
        data = items[0].data(Qt.UserRole)
        path = Path(data["path"])
        self.lbl_det_name.setText(data["name"])
        self.lbl_det_path.setText(str(path))

        last = data.get("last_opened", "")
        try:
            ts = _dt_picker.fromisoformat(last).timestamp()
            self.val_opened.setText(_format_age(ts))
        except Exception:
            self.val_opened.setText(last[:10] if last else "—")
        if hasattr(self, "ed_flag"):
            self.ed_flag.setText(data.get("flag", ""))
            self._flag_path = data.get("path", "")

        cached = _load_cached_metrics(path)
        if cached is None and path.exists():
            try:
                cached = _scan_project_metrics(path)
                _save_metrics(path, cached)
            except Exception as e:
                self.lbl_metrics_stamp.setText(f"scan failed: {e}")
                cached = None

        if cached:
            self._render_metrics(cached, freshly_scanned=False)
        else:
            self.val_files.setText("—")
            self.val_size.setText("—")
            self.val_types.setText("—")
            if not self.lbl_metrics_stamp.text():
                self.lbl_metrics_stamp.setText("(unavailable)")

        if _is_unonboarded(path):
            self.lbl_onboard_status.setText("⚠ Not onboarded yet — start with Generate project map.")
            self.lbl_onboard_status.setVisible(True)
        else:
            self.lbl_onboard_status.setVisible(False)

        self.details.setVisible(True)

    def _render_metrics(self, m, freshly_scanned):
        self.val_files.setText(f"{m.get('total_files', 0):,}")
        self.val_size.setText(_format_size(m.get("total_bytes", 0)))
        top = m.get("top_exts", [])
        if top:
            self.val_types.setText(" · ".join(f"{ext} {n}" for ext, n in top))
        else:
            self.val_types.setText("—")

        scanned_at = m.get("scanned_at", "")
        try:
            ts = _dt_picker.fromisoformat(scanned_at).timestamp()
            age = _format_age(ts)
        except Exception:
            age = "?"
        if freshly_scanned:
            self.lbl_metrics_stamp.setText("just refreshed")
        else:
            self.lbl_metrics_stamp.setText(f"metrics from {age}")

    @Slot()
    def _refresh_current_metrics(self):
        items = self.project_list.selectedItems()
        if not items:
            return
        path = Path(items[0].data(Qt.UserRole)["path"])
        try:
            m = _scan_project_metrics(path)
            _save_metrics(path, m)
            self._render_metrics(m, freshly_scanned=True)
        except Exception as e:
            self.lbl_metrics_stamp.setText(f"scan failed: {e}")

    # ── Add / create actions ───────────────────────────────────────
    def _prompt_agent_name(self):
        """Ask what to call this project's agent. Blank/cancel -> 'Agent'.
        Stored in .agentkern/agent.json; shown on the chat panel."""
        name, ok = QInputDialog.getText(
            self,
            "Name your agent",
            "What would you like to call your agent?\n"
            '(Leave blank for the default "Agent". This name is shown on the '
            "chat panel.)",
            text="Agent",
        )
        if not ok:
            return "Agent"
        return name.strip() or "Agent"

    def _prompt_write_scope(self, path):
        """Ask which files the agent may change in this project; cancel leaves the sandbox folders."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout as _VBox, QLabel as _Label
        from craftwerk.ui_qt.shared import write_scope as ws

        dlg = QDialog(self)
        dlg.setWindowTitle("Where may the agent write?")
        lay = _VBox(dlg)
        intro = _Label(
            "Choose which files the agent may change in this project. You can change it later in Settings \u2192 Agent."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)
        ed = ws.WriteScopeEditor(dlg)
        mode, folders, _chosen = ws.read_scope(path)
        ed.set_scope(mode, folders)
        lay.addWidget(ed)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._write_scope_dialog = (dlg, ed)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        mode, folders = ed.value()
        try:
            ws.write_scope(path, mode, folders)
        except ValueError as e:
            QMessageBox.warning(
                self, "Write scope", f"{e}. The sandbox folders apply until you choose in Settings \u2192 Agent."
            )

    @Slot()
    def add_existing(self):
        target_dir = QFileDialog.getExistingDirectory(self, "Add existing codebase")
        if not target_dir:
            return
        path = Path(target_dir)
        name, ok = QInputDialog.getText(self, "Project Name", "Name this project:", text=path.name)
        if ok and name:
            agent_name = self._prompt_agent_name()
            scaffold_craftwerk(path, agent_name=agent_name)
            self._prompt_write_scope(path)
            save_project(name, str(path))
            self.refresh_list()

    @Slot()
    def create_empty(self):
        target_dir = QFileDialog.getExistingDirectory(self, "Select Parent Folder for New Project")
        if not target_dir:
            return
        name, ok = QInputDialog.getText(self, "New Project", "Enter new project name:")
        if ok and name:
            path = Path(target_dir) / name
            path.mkdir(parents=True, exist_ok=True)
            agent_name = self._prompt_agent_name()
            scaffold_craftwerk(path, agent_name=agent_name)
            self._prompt_write_scope(path)
            save_project(name, str(path))
            self.refresh_list()

    # ── Open / onboard ─────────────────────────────────────────────
    @Slot()
    def _save_flag(self):
        p = getattr(self, "_flag_path", "")
        if p:
            from craftwerk.ui_qt.shared.projects import set_project_flag

            set_project_flag(p, self.ed_flag.text().strip())

    def open_selected_project(self):
        items = self.project_list.selectedItems()
        if not items:
            return
        data = items[0].data(Qt.UserRole)
        self.selected_path = Path(data["path"])
        self.initial_prompt = ""
        self.initial_agent_mode = ""
        self.incognito = self.cb_incognito.isChecked()
        save_project(data["name"], data["path"])
        self.accept()

    def _open_with_onboard(self, prompt):
        # [polish-r2] LLM preflight
        if not _llm_is_up(self.temp_cfg):
            dlg = LLMPreflightDialog(self.temp_cfg, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
        return self._do_open_with_onboard(prompt)

    def _do_open_with_onboard(self, prompt):
        items = self.project_list.selectedItems()
        if not items:
            return
        data = items[0].data(Qt.UserRole)
        self.selected_path = Path(data["path"])

        extra = ""
        if hasattr(self, "txt_extra_instructions"):
            extra = self.txt_extra_instructions.toPlainText().strip()
        if extra:
            prompt = prompt.rstrip() + "\n\nAdditional user instructions:\n" + extra

        self.initial_prompt = prompt
        self.initial_agent_mode = "review" if self.cb_review.isChecked() else ""
        self.initial_enable_thinking = (
            self.cb_ob_thinking.isChecked()
            if hasattr(self, "cb_ob_thinking")
            else self.temp_cfg.settings.get("enable_thinking", True)
        )
        save_project(data["name"], data["path"])
        self.accept()

    @Slot()
    def rename_project(self):
        items = self.project_list.selectedItems()
        if not items:
            return
        data = items[0].data(Qt.UserRole)
        new_name, ok = QInputDialog.getText(self, "Rename", "New Project Name:", text=data["name"])
        if ok and new_name:
            save_project(new_name, data["path"])
            self.refresh_list(preserve_selection=False)

    @Slot()
    def remove_project(self):
        items = self.project_list.selectedItems()
        if not items:
            return
        data = items[0].data(Qt.UserRole)
        ans = QMessageBox.question(
            self,
            "Remove",
            f"Remove '{data['name']}' from recent projects?\n(Files will not be deleted)",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            remove_project_from_list(data["path"])
            self.refresh_list()

    def _persist_picker_state(self):
        # [polish-r3-picker-state]
        try:
            from PySide6.QtCore import QSettings
            from pathlib import Path as _P

            ini = str(_P.home() / ".config" / "craftwerk" / "picker.ini")
            _P(ini).parent.mkdir(parents=True, exist_ok=True)
            qs = QSettings(ini, QSettings.Format.IniFormat)
            qs.setValue("geometry", self.saveGeometry())
            qs.setValue("splitter_sizes", self.splitter.sizes())
        except Exception:
            pass

    def _restore_picker_state(self):
        # [polish-r3-picker-state]
        try:
            from PySide6.QtCore import QSettings
            from pathlib import Path as _P

            ini = str(_P.home() / ".config" / "craftwerk" / "picker.ini")
            if not _P(ini).exists():
                return
            qs = QSettings(ini, QSettings.Format.IniFormat)
            geom = qs.value("geometry")
            if geom:
                self.restoreGeometry(geom)
            sizes = qs.value("splitter_sizes")
            if sizes:
                try:
                    self.splitter.setSizes([int(x) for x in sizes])
                except Exception:
                    pass
        except Exception:
            pass

    def accept(self):
        self._persist_picker_state()
        super().accept()

    def reject(self):
        self._persist_picker_state()
        super().reject()

    def closeEvent(self, event):
        self._persist_picker_state()
        super().closeEvent(event)
