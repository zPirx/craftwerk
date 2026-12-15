"""A fresh clone fetches Monaco with tools/fetch_monaco.sh, which runs the same installer as Settings."""

import io
import os
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _tgz():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("package/min/vs/loader.js")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"//"))
    buf.seek(0)
    return buf


def test_main_installs_into_the_cache(tmp_path, monkeypatch, capsys):
    from craftwerk import monaco_assets

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=None: _tgz())
    assert monaco_assets.main() == 0
    html = tmp_path / ".config" / "craftwerk" / "cache" / "monaco.html"
    assert html.exists() and "fetch_monaco: Monaco installed" in capsys.readouterr().out


def test_a_failed_fetch_says_so(tmp_path, monkeypatch, capsys):
    from craftwerk import monaco_assets

    monkeypatch.setenv("HOME", str(tmp_path))

    def refuse(url, timeout=None):
        raise OSError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    assert monaco_assets.main() == 1
    assert "failed: offline" in capsys.readouterr().err


def test_the_script_and_settings_share_the_installer():
    script = (ROOT / "tools/fetch_monaco.sh").read_text(encoding="utf-8")
    assert "craftwerk.monaco_assets" in script
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from craftwerk import monaco_assets
    from craftwerk.ui_qt.components import settings

    assert settings.install_monaco is monaco_assets.install_monaco
