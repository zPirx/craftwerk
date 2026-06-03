import yaml
from pathlib import Path
from PySide6.QtCore import QProcess, QObject, Signal

class LLMProcessManager(QObject):
    log_emitted = Signal(str)
    status_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.process = None

    def start_server(self, model_name, models_dir):
        if self.process and self.process.state() == QProcess.ProcessState.Running:
            self.log_emitted.emit("[SYSTEM] Server is already running.")
            return

        yaml_path = None
        for p in Path(models_dir).glob("*.yaml"):
            try:
                data = yaml.safe_load(p.read_text())
                if data and data.get("model_name") == model_name:
                    yaml_path = p
                    break
            except: pass

        if not yaml_path:
            self.log_emitted.emit(f"[ERROR] Could not find YAML for model: {model_name}")
            return

        with open(yaml_path) as f:
            data = yaml.safe_load(f)

        cmd = data.get("server_command_template", "")
        params = data.get("server_parameters", {})

        for k, v in data.items():
            if isinstance(v, (str, int, float)):
                cmd = cmd.replace(f"{{{k}}}", str(v))
        for k, v in params.items():
            if isinstance(v, dict) and "default" in v:
                cmd = cmd.replace(f"{{{k}}}", str(v["default"]))

        work_dir = params.get("work_dir", {}).get("default", ".")

        self.process = QProcess()
        self.process.setWorkingDirectory(str(work_dir))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

        self.process.readyReadStandardOutput.connect(self.handle_stdout)
        self.process.stateChanged.connect(self.handle_state)

        self.log_emitted.emit(f"[SYSTEM] Starting LLM Server in {work_dir}...\n❯ {cmd}\n")
        self.process.start("/bin/bash", ["-c", cmd])

    def stop_server(self):
        if self.process:
            self.process.terminate()
            self.process.waitForFinished(3000)
            self.process.kill()
            self.process = None
            self.log_emitted.emit("[SYSTEM] Server forcefully stopped.")
            self.status_changed.emit(False)

    def handle_stdout(self):
        data = self.process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        for line in data.splitlines():
            if line.strip():
                self.log_emitted.emit(line)

    def handle_state(self, state):
        is_running = (state == QProcess.ProcessState.Running)
        self.status_changed.emit(is_running)
