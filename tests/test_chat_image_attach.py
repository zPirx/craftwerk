"""Images in the chat (r-131): stored under .craftwerk, thumbnailed, refused without vision, sent with it."""
from pathlib import Path

from panel_driver import run_case


def _png(path, w=64, h=48):
    from PySide6.QtGui import QColor, QImage
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(path))
    return path


def test_store_copies_and_thumbnails(qapp, tmp_path):
    from craftwerk.ui_qt.shared import attachments
    src = _png(tmp_path / "a.png")
    ref = attachments.store(tmp_path, "chat-1", {"path": str(src), "name": "a.png"})
    assert Path(ref["path"]).parent == tmp_path / ".craftwerk" / "attachments" / "chat-1"
    assert ref["mime"] == "image/png" and Path(ref["path"]).read_bytes() == src.read_bytes()
    assert attachments.thumbnail_data_uri(ref["path"]).startswith("data:image/png;base64,")
    assert attachments.thumbnail_data_uri(tmp_path / "gone.png") == ""
    bmp = tmp_path / "b.bmp"
    _png(tmp_path / "tmp.png").rename(bmp)
    assert attachments.store(tmp_path, "chat-1", {"path": str(bmp), "name": "b.bmp"})["name"].endswith("-b.png")


def test_vision_is_read_from_the_server():
    from craftwerk.ui_qt.shared import attachments
    assert attachments.server_has_vision({"host": "127.0.0.1", "port": "9"}, timeout=0.2) is None
    assert attachments.is_image("x.PNG") and not attachments.is_image("x.txt")


def test_a_dropped_image_reaches_the_model(tmp_path):
    r = run_case("image_attach", tmp_path)
    assert r["dropped"] == ["drop.png"]
    assert r["refused"] == {"pending": 1, "text": "what colour?"}
    assert r["parts"][:2] == ["text", "image_url"] and r["url"] == "data:image/png;base64,"
    assert len(r["stored"]) == 1 and r["stored"][0].endswith("-drop.png")
    assert r["history"] == [1] and r["after"] == {"pending": 0, "strip": False}
