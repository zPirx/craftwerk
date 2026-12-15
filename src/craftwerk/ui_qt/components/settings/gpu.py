"""The GPU section: the power limit and clocks, applied off the GUI thread."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QSpinBox

from craftwerk.ui_qt.shared import theme


class GpuMixin:
    """The gpu part of SettingsPanel."""

    def build_gpu_section(self):
        sec = self.create_section("GPU")

        # Power-limit spinbox
        row = QHBoxLayout()
        row.addWidget(QLabel("Power limit (W):"))
        self.gpu_pl_spin = QSpinBox()
        self.gpu_pl_spin.setRange(50, 600)
        self.gpu_pl_spin.setSingleStep(10)
        self.gpu_pl_spin.setFixedWidth(80)
        self.gpu_pl_spin.setValue(int(self.app_config.settings.get("gpu_power_limit_w", 350)))
        self.gpu_pl_spin.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"gpu_power_limit_w": int(v)}),
                       self.app_config.save()]
        )
        row.addWidget(self.gpu_pl_spin)
        row.addStretch()
        sec.addLayout(row)

        # Fix fans on/off + target speed spinbox on one row
        self.gpu_cb_fans = QCheckBox("Fix fan speed (target %):")
        self.gpu_cb_fans.setChecked(bool(self.app_config.settings.get("gpu_fix_fans", True)))
        self.gpu_cb_fans.toggled.connect(
            lambda v: [self.app_config.settings.update({"gpu_fix_fans": bool(v)}),
                       self.app_config.save()]
        )
        fan_row = QHBoxLayout()
        fan_row.addWidget(self.gpu_cb_fans)
        self.gpu_fan_spin = QSpinBox()
        self.gpu_fan_spin.setRange(0, 100)
        self.gpu_fan_spin.setSingleStep(1)
        self.gpu_fan_spin.setFixedWidth(60)
        self.gpu_fan_spin.setSuffix(" %")
        self.gpu_fan_spin.setValue(int(self.app_config.settings.get("gpu_fan_speed_pct", 33)))
        self.gpu_fan_spin.valueChanged.connect(
            lambda v: [self.app_config.settings.update({"gpu_fan_speed_pct": int(v)}),
                       self.app_config.save()]
        )
        fan_row.addWidget(self.gpu_fan_spin)
        fan_row.addStretch()
        sec.addLayout(fan_row)

        # Apply-on-startup checkbox
        self.gpu_cb_startup = QCheckBox("Apply on startup")
        self.gpu_cb_startup.setToolTip(
            "Equivalent to passing -gpulimit on the command line. "
            "Applies BOTH the power limit and the fan speed. "
            "If the current power limit already matches, no password is asked.")
        self.gpu_cb_startup.setChecked(bool(self.app_config.settings.get("gpu_apply_on_startup", False)))
        self.gpu_cb_startup.toggled.connect(
            lambda v: [self.app_config.settings.update({"gpu_apply_on_startup": bool(v)}),
                       self.app_config.save()]
        )
        sec.addWidget(self.gpu_cb_startup)

        # Current state readout + Apply button
        state_row = QHBoxLayout()
        self.gpu_state_lbl = QLabel("● Querying…")
        self.gpu_state_lbl.setStyleSheet(f'color: {theme.FG_MUTE}; font-size: 11px; padding: 4px 0;')
        state_row.addWidget(self.gpu_state_lbl, 1)

        self.gpu_apply_btn = QPushButton("Apply now")
        self.gpu_apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gpu_apply_btn.setStyleSheet(
            f'QPushButton {{ background: transparent; border: none; font-size: 11px; padding: 2px 8px; color: {theme.LINK_ALT}; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }} QPushButton:pressed {{ color: {theme.LINK_PRESSED}; }} QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}'
        )
        self.gpu_apply_btn.clicked.connect(self._on_gpu_apply_clicked)
        state_row.addWidget(self.gpu_apply_btn)
        sec.addLayout(state_row)

        # Connect the apply-result Signal exactly once. No pre-disconnect:
        # the panel is built once per session, and disconnecting a never-
        # connected signal throws a runtime warning in PySide6.
        self._gpu_apply_result.connect(self._on_gpu_apply_result)

        from PySide6.QtCore import QTimer
        QTimer.singleShot(400, self._refresh_gpu_state)
        # Re-query fan speed every 5s so the readout doesn't lie if the
        # driver/BIOS pulls the fans away from our target.
        self._gpu_state_timer = QTimer(self)
        self._gpu_state_timer.timeout.connect(self._refresh_gpu_state)
        self._gpu_state_timer.start(5000)

    def _refresh_gpu_state(self):
        try:
            from craftwerk.main import _read_current_gpu_state
            state = _read_current_gpu_state()
            # _read_current_gpu_state may return either a 2-tuple (legacy)
            # or a dict (new). Handle both for in-place upgrade safety.
            if isinstance(state, dict):
                cur_power = state.get("power_w")
                cur_fan   = state.get("fan_pct")
            else:
                cur_power = state[0] if state else None
                cur_fan = None

            if cur_power is None:
                self.gpu_state_lbl.setText("● nvidia-smi not available")
                self.gpu_state_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 0;')
                self.gpu_apply_btn.setEnabled(False)
                return

            want_power = int(self.app_config.settings.get("gpu_power_limit_w", 350))
            want_fan   = int(self.app_config.settings.get("gpu_fan_speed_pct", 33))
            fans_on    = bool(self.app_config.settings.get("gpu_fix_fans", True))

            parts = []
            # Power
            if cur_power == want_power:
                parts.append(f"power {cur_power}W ✓")
                color_ok = True
            else:
                parts.append(f"power {cur_power}W (target {want_power}W)")
                color_ok = False
            # Fan
            if cur_fan is not None:
                if fans_on and cur_fan == want_fan:
                    parts.append(f"fan {cur_fan}% ✓")
                elif fans_on:
                    parts.append(f"fan {cur_fan}% (target {want_fan}%)")
                    color_ok = False
                else:
                    parts.append(f"fan {cur_fan}%")
            self.gpu_state_lbl.setText("● " + " · ".join(parts))
            self.gpu_state_lbl.setStyleSheet(
                f"color: {theme.GOOD if color_ok else theme.WARN}; "
                "font-size: 11px; padding: 4px 0;")
            self.gpu_apply_btn.setEnabled(True)
        except Exception as e:
            self.gpu_state_lbl.setText(f"● state query failed: {e}")
            self.gpu_state_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 0;')

    def _on_gpu_apply_clicked(self):
        """Run the GPU apply in a background thread and emit a Signal when
        done. The signal handler runs on the main thread (Qt marshals
        cross-thread automatically), which is what we need to safely touch
        the QLabel + QPushButton.

        The previous version used QTimer.singleShot from inside the worker
        thread, which silently fails because Python threads have no Qt
        event loop. That's why the button got "stuck on Applying…"."""
        from craftwerk.main import _apply_gpu_limit
        power = int(self.gpu_pl_spin.value())
        fans  = bool(self.gpu_cb_fans.isChecked())
        fan_pct = int(self.gpu_fan_spin.value())

        self.gpu_apply_btn.setEnabled(False)
        self.gpu_state_lbl.setText("● Applying…")
        self.gpu_state_lbl.setStyleSheet(f'color: {theme.WARN}; font-size: 11px; padding: 4px 0;')

        import threading
        def task():
            ok, msg = _apply_gpu_limit(power_watts=power, fix_fans=fans,
                                        fan_speed_pct=fan_pct, force=True)
            # Emit the Signal — marshals to the main thread automatically.
            self._gpu_apply_result.emit(bool(ok), str(msg))
        threading.Thread(target=task, daemon=True).start()
    def _on_gpu_apply_result(self, ok: bool, msg: str):
        """Signal handler — runs on the main thread. Safe to touch widgets."""
        from PySide6.QtCore import QTimer
        if ok:
            self.gpu_state_lbl.setText(f"● {msg}")
            self.gpu_state_lbl.setStyleSheet(f'color: {theme.GOOD}; font-size: 11px; padding: 4px 0;')
        else:
            self.gpu_state_lbl.setText(f"● {msg}")
            self.gpu_state_lbl.setStyleSheet(f'color: {theme.BAD}; font-size: 11px; padding: 4px 0;')
        self.gpu_apply_btn.setEnabled(True)
        QTimer.singleShot(1200, self._refresh_gpu_state)
