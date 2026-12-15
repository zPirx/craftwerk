"""Settings > LLM Server > Measured on this machine: a table of every preset and setting combination measured here,
what each reached, and the buttons that measure the selected preset or apply a row."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qtflex import FlowGrid

from craftwerk import bench
from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared.bench_runner import runner

LINK = "background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {};"
MARK = "▶ "  # the row holding the settings the selected preset has now
SORT = Qt.ItemDataRole.UserRole + 1
BOLD = Qt.ItemDataRole.UserRole + 2
MAX_ROWS_SHOWN = 10  # past this the table scrolls instead of growing


def fit_text(fit, n_ctx):
    """The preview beside the n_ctx slider: (text, over, tooltip). The text stays short, since it shares the
    slider's grid cell and a long one widened the whole column; over when the slider asks for more than fitted."""
    if not fit:
        return "max ?", False, "No benchmark of this preset with these settings on this machine yet."
    over = int(n_ctx) > int(fit)
    tip = f"--fit chose {fit} tokens of context for these settings on this machine."
    return f"max {fit // 1024}k", over, tip + (" n_ctx is above it: the server may not start." if over else "")


def header(column):
    """A column title on two lines, so the title never sets a column wider than its values."""
    if ": " in column:
        return column.replace(": ", "\n", 1)
    return column.replace(" ", "\n", 1) if len(column) > 7 else column


def status_text(preset, combos, current):
    """The line above the table: whether the selected preset, with the settings it has now, is in it."""
    mine = [c for c in combos if c["preset"] == preset]
    if not mine:
        return (
            f"{preset} is not measured on this machine yet - press measure these settings. "
            "The table lists what is measured here."
        )
    if any(c["settings"] == current for c in mine):
        return f"{preset}: {len(mine)} setting combination(s) measured; {MARK.strip()} marks the settings it has now."
    return (
        f"{preset}: measured with other settings, not with the ones it has now - press measure these "
        "settings to add them."
    )


def sort_keys(c):
    """A combination's sort value per column, so numbers sort as numbers and times as times."""
    s = c["settings"]
    layers = s.get("n_cpu_moe", "0")
    short, long_ = c["short"] or {}, c["long"] or {}
    ts = bench._when(c["runs"][-1]).timestamp() if c["runs"][-1].get("ts") else 0.0
    texts = bench.cells(c)
    return [
        c["preset"] or "",
        int(layers) if str(layers).isdigit() else 0,
        s.get("vision", ""),
        texts[3],
        texts[4],
        c["fit"] or 0,
        short.get("tg_tps") or 0,
        long_.get("tg_tps") or 0,
        len(c["runs"]),
        ts,
    ]


class _Cell(QTableWidgetItem):
    def __lt__(self, other):
        a, b = self.data(SORT), other.data(SORT)
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class _Table(QTableWidget):
    """The preset column takes the width the others leave, so a wide panel shows whole names and a narrow one
    elides them before the table scrolls sideways."""

    FIRST_MIN = 180

    def refit(self):
        """Bold rows in the table's font as it is now, then the column widths: the app sets its font family after
        the table is filled, and a width measured before that cut the text short."""
        bold = QFont(self.font())
        bold.setBold(True)
        for r in range(self.rowCount()):
            for c in range(self.columnCount()):
                it = self.item(r, c)
                if it is not None and it.data(BOLD):
                    it.setFont(bold)
        self.fit_columns()
        self.fit_height()

    def showEvent(self, e):
        super().showEvent(e)
        self.refit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.Type.FontChange:
            self.refit()

    def fit_columns(self):
        """Each column as wide as its widest header line or cell: the header's own hint adds about 50 px of style
        margin, which made every column twice its text."""
        fm = self.horizontalHeader().fontMetrics()
        for c in range(1, self.columnCount()):
            head = max(fm.horizontalAdvance(x) for x in self.horizontalHeaderItem(c).text().split("\n")) + 14
            cells = [self.item(r, c) for r in range(self.rowCount())]
            widest = max((self._advance(it) for it in cells if it), default=0)
            self.setColumnWidth(c, max(head, widest + 18))  # padding, grid line and the delegate's margins
        self.fit_first()

    def _advance(self, it):
        """A cell's text width in the font it draws with: its own (a bold row) or the table's."""
        f = it.data(Qt.ItemDataRole.FontRole)
        return QFontMetrics(f if f is not None else self.font()).horizontalAdvance(it.text())

    def fit_first(self):
        rest = sum(self.columnWidth(c) for c in range(1, self.columnCount()))
        self.setColumnWidth(0, max(self.FIRST_MIN, self.viewport().width() - rest))

    def fit_height(self):
        """Tall enough for MAX_ROWS_SHOWN rows, with room for the sideways scrollbar only when the columns
        overflow."""
        shown = min(self.rowCount(), MAX_ROWS_SHOWN)
        wide = sum(self.columnWidth(c) for c in range(self.columnCount())) > self.viewport().width()
        bar = self.horizontalScrollBar().sizeHint().height() if wide else 0
        self.setFixedHeight(
            self.horizontalHeader().sizeHint().height()
            + sum(self.rowHeight(r) for r in range(shown))
            + 2 * self.frameWidth()
            + bar
            + 2
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit_first()
        self.fit_height()


class BenchSection(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self._machine = None
        self._combos = []
        v = QVBoxLayout(self)
        v.setContentsMargins(15, 0, 5, 5)
        self.machine_lbl = QLabel()
        self.machine_lbl.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        self.machine_lbl.setWordWrap(True)
        v.addWidget(self.machine_lbl)
        self.status_lbl = QLabel()
        self.status_lbl.setStyleSheet(f"color: {theme.FG}; font-size: 11px;")
        self.status_lbl.setWordWrap(True)
        v.addWidget(self.status_lbl)
        self.only_mine = QCheckBox("only the selected preset")
        self.only_mine.toggled.connect(lambda _on: self.refresh())
        v.addWidget(self.only_mine)
        self.table = _Table(0, len(bench.COLUMNS))
        self.table.setHorizontalHeaderLabels([header(c) for c in bench.COLUMNS])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setStretchLastSection(False)
        hh.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)  # newest first until a header is clicked
        for col, tip in enumerate(bench.COLUMN_TIPS):
            self.table.horizontalHeaderItem(col).setToolTip(tip)
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {theme.BG}; color: {theme.FG}; gridline-color: {theme.HAIRLINE}; "
            f"border: 1px solid {theme.HAIRLINE}; }}"
            f"QTableWidget::item {{ padding: 0px 4px; }}"
            f"QTableWidget::item:selected {{ background: {theme.SELECT_BG}; color: {theme.FG_BRIGHT}; }}"
            f"QHeaderView::section {{ background: {theme.BG_HEADER}; color: {theme.FG_MUTE}; border: none; "
            f"border-right: 1px solid {theme.HAIRLINE}; padding: 2px 4px; }}"
        )
        font = self.table.font()  # set in code, not in the style sheet, so a measured width is the drawn one
        font.setPixelSize(11)
        self.table.setFont(font)
        hh.setFont(font)
        self.table.verticalHeader().setDefaultSectionSize(QFontMetrics(font).height() + 8)
        self.table.itemSelectionChanged.connect(self._on_selection)
        v.addWidget(self.table)
        bar_w = QWidget()  # the run buttons flow onto more lines when the panel narrows
        bar = FlowGrid(bar_w, hspacing=4, vspacing=2, uniform=False)
        bar.setContentsMargins(0, 0, 0, 0)
        self.btn_measure = QPushButton("measure these settings")
        self.btn_measure.setToolTip(
            "One server start of the selected preset with --fit on: the context that fits, prefill and decode."
        )
        self.btn_measure.clicked.connect(lambda: self._run("measure"))
        self.target = QSpinBox()
        self.target.setRange(16, 1024)
        self.target.setSingleStep(16)
        self.target.setSuffix("k")
        self.target.setValue(256)
        self.btn_target = QPushButton("find layers for")
        self.btn_target.setToolTip(
            "The fewest expert layers in RAM whose context reaches the target: about seven "
            "context probes, then one full measure."
        )
        self.btn_target.clicked.connect(lambda: self._run("target"))
        self.btn_ladder = QPushButton("measure the ladder")
        self.btn_ladder.setToolTip("0, 6, 12 and all expert layers in RAM, one full measure each.")
        self.btn_ladder.clicked.connect(lambda: self._run("ladder"))
        self.btn_apply = QPushButton("apply selected row")
        self.btn_apply.setToolTip(
            "Select the row's preset, set its settings, and set a context a little below its measured max."
        )
        self.btn_apply.clicked.connect(self._apply_selected)
        self.btn_cancel = QPushButton("cancel")
        self.btn_cancel.clicked.connect(lambda: runner().cancel())
        for b, c in (
            (self.btn_measure, theme.LINK_ALT),
            (self.btn_target, theme.LINK_ALT),
            (self.btn_ladder, theme.LINK_ALT),
            (self.btn_apply, theme.GOOD_HOVER),
            (self.btn_cancel, theme.BAD),
        ):
            b.setStyleSheet(LINK.format(c))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        target_cell = QHBoxLayout()  # the target button and its value stay on one line
        target_cell.addWidget(self.btn_target)
        target_cell.addWidget(self.target)
        bar.addWidget(self.btn_measure)
        bar.add_layout(target_cell)
        for w in (self.btn_ladder, self.btn_apply, self.btn_cancel):
            bar.addWidget(w)
        v.addWidget(bar_w)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        self.log.setVisible(False)
        v.addWidget(self.log)
        r = runner()
        r.line.connect(self._on_line)
        r.started.connect(lambda _req: self._busy(True))
        r.finished.connect(self._on_finished)
        self._busy(r.busy())

    def preset(self):
        return self.panel._combo_base_name_1041()

    def refresh(self):
        """The table of every combination measured here, the selected preset's first, and the max-context preview
        beside the n_ctx slider."""
        from craftwerk.ui_qt.shared import model_overrides as mo

        if self._machine is None:
            self._machine = bench.machine()
        self.machine_lbl.setText(f"{self._machine['id']} - measurements are kept per machine")
        name = self.preset()
        params = mo.merged_params(name)
        current = bench.settings_of(params)
        combos = bench.configs(bench.rows(None, self._machine["id"]))
        self.status_lbl.setText(status_text(name, combos, current))
        if self.only_mine.isChecked():
            combos = [c for c in combos if c["preset"] == name]
        combos.sort(key=lambda c: c["preset"] != name)  # stable: newest first within each group
        self._fill(combos, name, current)
        lbl = getattr(self.panel, "ctx_fit_lbl", None)
        nw = self.panel._p1041.get("n_ctx")
        if lbl is not None and nw is not None:
            hit = bench.fitted_ctx(name, params, self._machine["id"])
            text, over, tip = fit_text(hit[0] if hit else None, nw[1].value())
            lbl.setText(text)
            lbl.setToolTip(tip)
            lbl.setProperty("over", over)
            lbl.setStyleSheet(f"color: {theme.BAD if over else theme.FG_MUTE}; font-size: 11px;")

    def _fill(self, combos, name, current):
        t = self.table
        t.setSortingEnabled(False)
        t.clearContents()
        t.setRowCount(len(combos))
        self._combos = combos
        for i, c in enumerate(combos):
            texts, keys = bench.cells(c), sort_keys(c)
            mine = c["preset"] == name
            if mine and c["settings"] == current:
                texts[0] = MARK + texts[0]
            tip = "\n".join(bench.describe(r) for r in reversed(c["runs"]))
            for col, text in enumerate(texts):
                it = _Cell(text)
                it.setData(SORT, keys[col])
                it.setData(Qt.ItemDataRole.UserRole, i)
                it.setToolTip(c["preset"] + "\n" + tip if col == 0 else tip)
                if col:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if mine:  # the selected preset's rows stand out; an error with no fit reads red
                    it.setData(BOLD, True)
                else:
                    it.setForeground(QColor(theme.FG_MUTE))
                if c["error"] and not c["fit"]:
                    it.setForeground(QColor(theme.BAD))
                t.setItem(i, col, it)
        t.setSortingEnabled(True)
        t.setVisible(bool(combos))
        t.refit()
        self._on_selection()

    def _selected(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        it = self.table.item(rows[0].row(), 0)
        i = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
        return self._combos[i] if i is not None and i < len(self._combos) else None

    def _on_selection(self):
        c = self._selected()
        self.btn_apply.setEnabled(bool(c and c["row"]) and not runner().busy())

    def _busy(self, busy):
        for b in (self.btn_measure, self.btn_target, self.btn_ladder, self.target):
            b.setEnabled(not busy)
        self.btn_cancel.setVisible(busy)
        self._on_selection()
        if busy:
            self.log.setVisible(True)

    def _on_line(self, ln):
        self.log.appendPlainText(ln)

    def _on_finished(self, out):
        self._busy(False)
        if out.get("error"):
            self.log.appendPlainText("ERROR " + out["error"])
        self.refresh()
        if out.get("applied") and out["request"].get("preset") == self.preset():
            self.panel._load_params_1041(self.preset())
            self.panel.on_model_changed(self.preset())

    def _run(self, mode):
        name = self.preset()
        live = bool(bench.live_servers())
        mins = {"measure": 3, "target": 8, "ladder": 12}[mode]
        ask = f"Benchmark {name} ({mode})? It takes about {mins} minutes or more" + (
            " and stops the running LLM server, then starts it again." if live else "."
        )
        if QMessageBox.question(self, "Benchmark", ask) != QMessageBox.StandardButton.Yes:
            return
        self.log.clear()
        target = self.target.value() * 1024 if mode == "target" else None
        runner().start(
            {
                "preset": name,
                "mode": mode,
                "target": target,
                "settings": {},
                "apply": False,
                "source": "user",
                "restart_model": self.panel.app_config.settings.get("llm_model"),
            }
        )

    def _apply_selected(self):
        c = self._selected()
        if not c or not c["row"]:
            return
        preset = c["preset"]
        if preset != self.preset():  # a row of another preset selects that preset first
            combo = self.panel.model_combo
            for i in range(combo.count()):
                if combo.itemText(i).removesuffix(" *") == preset:
                    combo.setCurrentIndex(i)
                    break
            else:
                return
        bench.apply_row(preset, c["row"])
        self.panel._load_params_1041(preset)
        self.panel.on_model_changed(preset)
