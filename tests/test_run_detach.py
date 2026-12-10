"""run.sh --detach returns at once and the app's output lands in .craftwerk/logs/last_run.log."""
import os
import shutil
import subprocess
import time
from pathlib import Path

RUN_SH = Path(__file__).resolve().parents[1] / "run.sh"


def test_detach_returns_and_the_log_grows(tmp_path):
    shutil.copy(RUN_SH, tmp_path / "run.sh")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "python"
    fake.write_text('#!/bin/bash\necho "started $*"\nsleep 1\necho later\n')
    fake.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", VIRTUAL_ENV="fake")
    t0 = time.monotonic()
    out = subprocess.run(["bash", "run.sh", "--detach", "--flag"], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=10)
    assert out.returncode == 0 and time.monotonic() - t0 < 1 and "detached: pid" in out.stdout
    log = tmp_path / ".craftwerk" / "logs" / "last_run.log"
    for _ in range(50):
        if log.exists() and "later" in log.read_text():
            break
        time.sleep(0.1)
    text = log.read_text()
    assert "started -X faulthandler run.py --flag" in text and "later" in text
