"""Monaco downloads with a timeout off the GUI thread, and its result reaches the GUI thread by signal, not QTimer."""

import ast
import io
import os
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _tgz():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"// loader"
        info = tarfile.TarInfo("package/min/vs/loader.js")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    buf.seek(0)
    return buf


def test_install_writes_the_page_and_passes_a_timeout(tmp_path, monkeypatch):
    import urllib.request
    from craftwerk.ui_qt.components import settings

    seen = {}

    def fake_urlopen(url, timeout=None):
        seen["url"], seen["timeout"] = url, timeout
        return _tgz()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    html = settings.install_monaco(tmp_path, "'on'", "true", 14)
    assert seen == {"url": settings.MONACO_URL, "timeout": settings.MONACO_TIMEOUT_S}
    assert html == tmp_path / "monaco.html" and "package/min" in html.read_text()
    assert (tmp_path / "monaco" / "package" / "min" / "vs" / "loader.js").exists()
    assert not (tmp_path / "monaco" / "monaco.tgz").exists()


def test_the_download_thread_hands_back_by_signal():
    src = (ROOT / "src/craftwerk/ui_qt/components/settings/ui.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "download_monaco")
    body = ast.get_source_segment(src, fn)
    assert "QTimer" not in body and "monaco_status" in body.split("def task")[0]
    assert "_monaco_download_result.emit" in body.split("def task")[1]
    assert "monaco_status" not in body.split("def task")[1]
