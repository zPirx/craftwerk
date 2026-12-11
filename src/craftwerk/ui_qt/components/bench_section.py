"""Settings > LLM Server > Measured on this machine: the benchmark rows of the selected preset and the run buttons."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

from qtflex import FlowGrid

from craftwerk import bench
from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.shared.bench_runner import runner

LINK = 'background: transparent; border: none; font-weight: bold; font-size: 11px; padding: 4px 8px; color: {};'


def fit_text(fit, n_ctx):
    """The preview beside the n_ctx slider: (text, over, tooltip). The text stays short, since it shares the
    slider's grid cell and a long one widened the whole column; over when the slider asks for more than fitted."""
    if not fit:
        return "max ?", False, "No benchmark of this preset with these settings on this machine yet."
    over = int(n_ctx) > int(fit)
    tip = f"--fit chose {fit} tokens of context for these settings on this machine."
    return f"max {fit // 1024}k", over, tip + (" n_ctx is above it: the server may not start." if over else "")


def empty_text(preset, all_rows):
    """The list's line when a preset has no rows: which presets this machine has measured instead."""
    counts = {}
    for r in all_rows:
        counts[r.get("preset")] = counts.get(r.get("preset"), 0) + 1
    others = "; ".join(f"{p} ({n})" for p, n in sorted(counts.items()) if p != preset)
    return "no measurements of this preset on this machine yet" + (f" - measured here: {others}" if others else "")


class BenchSection(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self._machine = None
        v = QVBoxLayout(self)
        v.setContentsMargins(15, 0, 5, 5)
        self.machine_lbl = QLabel()
        self.machine_lbl.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        self.machine_lbl.setWordWrap(True)
        v.addWidget(self.machine_lbl)
        self.rows = QListWidget()
        self.rows.setMinimumHeight(90)
        self.rows.setWordWrap(True)
        v.addWidget(self.rows)
        bar_w = QWidget()  # the run buttons flow onto more lines when the panel narrows
        bar = FlowGrid(bar_w, hspacing=4, vspacing=2, uniform=False)
        bar.setContentsMargins(0, 0, 0, 0)
        self.btn_measure = QPushButton("measure these settings")
        self.btn_measure.setToolTip("One server start with --fit on: the context that fits, prefill and decode.")
        self.btn_measure.clicked.connect(lambda: self._run("measure"))
        self.target = QSpinBox()
        self.target.setRange(16, 1024)
        self.target.setSingleStep(16)
        self.target.setSuffix("k")
        self.target.setValue(256)
        self.btn_target = QPushButton("find layers for")
        self.btn_target.setToolTip("The fewest expert layers in RAM whose context reaches the target: about seven "
                                   "context probes, then one full measure.")
        self.btn_target.clicked.connect(lambda: self._run("target"))
        self.btn_ladder = QPushButton("measure the ladder")
        self.btn_ladder.setToolTip("0, 6, 12 and all expert layers in RAM, one full measure each.")
        self.btn_ladder.clicked.connect(lambda: self._run("ladder"))
        self.btn_apply = QPushButton("apply selected")
        self.btn_apply.setToolTip("Set the selected row's settings and a context a little below its measured max.")
        self.btn_apply.clicked.connect(self._apply_selected)
        self.btn_cancel = QPushButton("cancel")
        self.btn_cancel.clicked.connect(lambda: runner().cancel())
        for b, c in ((self.btn_measure, theme.LINK_ALT), (self.btn_target, theme.LINK_ALT),
                     (self.btn_ladder, theme.LINK_ALT), (self.btn_apply, theme.GOOD_HOVER),
                     (self.btn_cancel, theme.BAD)):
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
        """Rows of the selected preset, newest first, and the max-context preview beside the n_ctx slider."""
        from craftwerk.ui_qt.shared import model_overrides as mo
        if self._machine is None:
            self._machine = bench.machine()
        self.machine_lbl.setText(f"{self._machine['id']} - measurements are kept per machine")
        name = self.preset()
        params = mo.merged_params(name)
        self.rows.clear()
        for row in reversed(bench.rows(name, self._machine["id"])):
            it = QListWidgetItem(bench.describe(row))
            it.setData(Qt.ItemDataRole.UserRole, row)
            self.rows.addItem(it)
        if not self.rows.count():
            self.rows.addItem(empty_text(name, bench.rows(None, self._machine["id"])))
        lbl = getattr(self.panel, "ctx_fit_lbl", None)
        nw = self.panel._p1041.get("n_ctx")
        if lbl is not None and nw is not None:
            hit = bench.fitted_ctx(name, params, self._machine["id"])
            text, over, tip = fit_text(hit[0] if hit else None, nw[1].value())
            lbl.setText(text)
            lbl.setToolTip(tip)
            lbl.setProperty("over", over)
            lbl.setStyleSheet(f"color: {theme.BAD if over else theme.FG_MUTE}; font-size: 11px;")

    def _busy(self, busy):
        for b in (self.btn_measure, self.btn_target, self.btn_ladder, self.btn_apply, self.target):
            b.setEnabled(not busy)
        self.btn_cancel.setVisible(busy)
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
        ask = (f"Benchmark {name} ({mode})? It takes about {mins} minutes or more" +
               (" and stops the running LLM server, then starts it again." if live else "."))
        if QMessageBox.question(self, "Benchmark", ask) != QMessageBox.StandardButton.Yes:
            return
        self.log.clear()
        target = self.target.value() * 1024 if mode == "target" else None
        runner().start({"preset": name, "mode": mode, "target": target, "settings": {}, "apply": False,
                        "source": "user", "restart_model": self.panel.app_config.settings.get("llm_model")})

    def _apply_selected(self):
        it = self.rows.currentItem()
        row = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
        if not row or row.get("error") or not row.get("n_ctx_fit"):
            return
        bench.apply_row(self.preset(), row)
        self.panel._load_params_1041(self.preset())
        self.panel.on_model_changed(self.preset())
