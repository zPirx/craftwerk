import yaml
from pathlib import Path
from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QSlider, QGroupBox
)

class SettingsDialog(QDialog):
    def __init__(self, app_config, llm_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings & LLM Server")
        self.resize(500, 300)
        self.setStyleSheet("background-color: #141414; color: #d4d4d4;")

        self.app_config = app_config
        self.llm_manager = llm_manager
        self.models_dir = Path.home() / ".config" / "dev_center" / "models"

        layout = QVBoxLayout(self)

        # --- LLM SERVER SETTINGS ---
        llm_box = QGroupBox("LLM Server Configuration")
        llm_box.setStyleSheet("QGroupBox { border: 1px solid #2d2d2d; margin-top: 10px; font-weight: bold; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #f778ba; }")
        llm_layout = QVBoxLayout(llm_box)

        mod_layout = QHBoxLayout()
        mod_layout.addWidget(QLabel("Active Model:"))
        self.model_combo = QComboBox()
        self.model_combo.setStyleSheet("background-color: #1e1e1e; border: 1px solid #2d2d2d; padding: 5px; color: white;")

        # Load available models
        model_names = []
        for f in self.models_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(f.read_text())
                if data and "model_name" in data:
                    model_names.append(data["model_name"])
            except: pass

        self.model_combo.addItems(model_names)
        saved_model = self.app_config.settings.get("llm_model", "")
        if saved_model in model_names:
            self.model_combo.setCurrentText(saved_model)

        self.model_combo.currentTextChanged.connect(self.save_model)
        mod_layout.addWidget(self.model_combo)
        llm_layout.addLayout(mod_layout)

        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton("▶ Start Server")
        self.start_btn.setStyleSheet("background-color: #238636; color: white; font-weight: bold; padding: 8px; border-radius: 4px;")
        self.start_btn.clicked.connect(self.start_server)

        self.stop_btn = QPushButton("⏹ Stop Server")
        self.stop_btn.setStyleSheet("background-color: #da3633; color: white; font-weight: bold; padding: 8px; border-radius: 4px;")
        self.stop_btn.clicked.connect(self.llm_manager.stop_server)

        btn_layout.addWidget(self.start_btn)
        btn_layout.addWidget(self.stop_btn)
        llm_layout.addLayout(btn_layout)
        layout.addWidget(llm_box)

        # --- ARCHITECT SETTINGS ---
        arch_box = QGroupBox("Architect Settings")
        arch_box.setStyleSheet("QGroupBox { border: 1px solid #2d2d2d; margin-top: 10px; font-weight: bold; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #f778ba; }")
        arch_layout = QVBoxLayout(arch_box)

        bgt_layout = QHBoxLayout()
        bgt_layout.addWidget(QLabel("Think Budget Tokens:"))
        self.bgt_lbl = QLabel()
        self.bgt_lbl.setStyleSheet("color: #f778ba; font-weight: bold;")

        self.bgt_slider = QSlider(Qt.Orientation.Horizontal)
        self.bgt_slider.setRange(0, 16384)
        self.bgt_slider.setSingleStep(1024)
        self.bgt_slider.setValue(self.app_config.settings.get("thinking_budget_tokens", 4096))
        self.bgt_slider.valueChanged.connect(self.update_budget)

        self.update_budget(self.bgt_slider.value())

        bgt_layout.addWidget(self.bgt_lbl)
        arch_layout.addLayout(bgt_layout)
        arch_layout.addWidget(self.bgt_slider)

        layout.addWidget(arch_box)
        layout.addStretch()

    @Slot(str)
    def save_model(self, text):
        self.app_config.settings["llm_model"] = text
        self.app_config.save()

    @Slot(int)
    def update_budget(self, val):
        self.bgt_lbl.setText(str(val))
        self.app_config.settings["thinking_budget_tokens"] = val
        self.app_config.save()

    @Slot()
    def start_server(self):
        model_name = self.model_combo.currentText()
        self.llm_manager.start_server(model_name, self.models_dir)
