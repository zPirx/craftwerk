"""Fetch the pinned Monaco editor into the craftwerk cache - one implementation for Settings and tools/fetch_monaco.sh.

Qt-free, so a fresh clone can run it before the app starts: python -m craftwerk.monaco_assets
"""

import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

MONACO_URL = "https://registry.npmjs.org/monaco-editor/-/monaco-editor-0.44.0.tgz"
MONACO_TIMEOUT_S = 60
TEMPLATE = Path(__file__).resolve().parent / "ui_qt" / "assets" / "monaco_editor.html.tpl"


def cache_dir():
    """Where the editor looks for monaco.html and its Monaco files."""
    return Path.home() / ".config" / "craftwerk" / "cache"


def install_monaco(asset_dir, wrap_initial="'on'", minimap_initial="true", font_size=14, timeout=MONACO_TIMEOUT_S):
    """Download and unpack Monaco into asset_dir and write monaco.html for it -> its path. Worker-thread safe."""
    monaco_dir = Path(asset_dir) / "monaco"
    monaco_dir.mkdir(parents=True, exist_ok=True)
    tar_path = monaco_dir / "monaco.tgz"
    with urllib.request.urlopen(MONACO_URL, timeout=timeout) as resp, open(tar_path, "wb") as out:
        shutil.copyfileobj(resp, out)
    with tarfile.open(tar_path, "r:gz") as tar:
        tar.extractall(monaco_dir, filter="data")
    tar_path.unlink()
    html = TEMPLATE.read_text(encoding="utf-8").format(
        base_url=(monaco_dir / "package" / "min").resolve().as_uri(),
        wrap_initial=wrap_initial,
        minimap_initial=minimap_initial,
        font_size=font_size,
    )
    html_path = Path(asset_dir) / "monaco.html"
    html_path.write_text(html, encoding="utf-8")
    return html_path


def main(argv=None):
    """Install Monaco into cache_dir() -> exit code; prints where it went or why it failed."""
    try:
        path = install_monaco(cache_dir())
    except Exception as e:
        print(f"fetch_monaco: failed: {e}", file=sys.stderr)
        return 1
    print(f"fetch_monaco: Monaco installed, editor page {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
