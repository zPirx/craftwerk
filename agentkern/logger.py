import logging
from logging.handlers import RotatingFileHandler
import queue
import sys
from pathlib import Path

log_queue = queue.Queue()

class QueueHandler(logging.Handler):
    def emit(self, record):
        try:
            msg = self.format(record)
            log_queue.put(msg + "\n")
        except Exception:
            self.handleError(record)

def setup_logging():
    """Set up logging into the active project's .craftwerk/logs/ directory.

    Uses DEV_CENTER_PROJECT_ROOT (set by main_window at startup) to find the
    project. Falls back to ~/.config/dev_center/logs/ if no project is
    set — never writes to craftwerk/user/, which was a legacy path.
    """
    import os
    project_root = os.environ.get("DEV_CENTER_PROJECT_ROOT",
        os.environ.get("DEV_CENTER_PROJECT_ROOT", ""))
    if project_root:
        from agentkern.config import dc_dir as _dc665
        log_dir = _dc665(project_root) / "logs"
    else:
        log_dir = Path.home() / ".config" / "craftwerk" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    # Avoid duplicate handlers if setup is called twice
    if logger.handlers:
        return

    formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s", datefmt="%H:%M:%S")

    fh = RotatingFileHandler(log_dir / "craftwerk.log", maxBytes=5*1024*1024, backupCount=3, encoding="utf-8")
    fh.setFormatter(formatter)
    logger.addHandler(fh)

    qh = QueueHandler()
    qh.setFormatter(formatter)
    logger.addHandler(qh)

    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(formatter)
    logger.addHandler(ch)

    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logger.error("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))

    sys.excepthook = handle_exception
