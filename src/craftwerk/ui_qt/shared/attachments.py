"""Images a user attaches to a chat turn: stored, thumbnailed and checked against the server's vision.

A copy lives under .craftwerk/attachments/<chat>/ so a turn keeps its image after the original moves; PNG and JPEG
are copied byte for byte and any other format is re-encoded as PNG, which every llama-server build decodes. The
chat view shows a PNG thumbnail as a data URI, so the page never loads a file."""

import hashlib
import json
import urllib.request
from pathlib import Path

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
_COPIED_AS_IS = (".png", ".jpg", ".jpeg")


def is_image(path) -> bool:
    return Path(str(path)).suffix.lower() in IMAGE_SUFFIXES


def _png_bytes(qimage) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    qimage.save(buf, "PNG")
    return bytes(ba.data())


def store(project_root, session_id, item) -> dict:
    """Copy one pending image - {"path", "name"} or {"qimage", "name"} - under the chat's folder -> its image_ref."""
    from agentkern.agent_types import image_ref

    folder = Path(project_root) / ".craftwerk" / "attachments" / str(session_id)
    folder.mkdir(parents=True, exist_ok=True)
    name = Path(item.get("name") or "image.png").name
    if item.get("qimage") is not None:
        data, name = _png_bytes(item["qimage"]), Path(name).stem + ".png"
    elif Path(item["path"]).suffix.lower() in _COPIED_AS_IS:
        data = Path(item["path"]).read_bytes()
    else:
        from PySide6.QtGui import QImage

        data, name = _png_bytes(QImage(str(item["path"]))), Path(name).stem + ".png"
    dest = folder / (hashlib.sha256(data).hexdigest()[:12] + "-" + name)
    if not dest.exists():
        dest.write_bytes(data)
    return image_ref(dest)


def thumbnail_data_uri(path, size=200) -> str:
    """A PNG thumbnail of path as a data URI, or "" where the file is gone or no image."""
    import base64
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    img = QImage(str(path))
    if img.isNull():
        return ""
    img = img.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return "data:image/png;base64," + base64.b64encode(_png_bytes(img)).decode("ascii")


def server_has_vision(model_config, timeout=2.0):
    """True or False from the server's /props modalities; None where the server cannot be asked."""
    try:
        url = "http://%s:%s/props" % (model_config.get("host", "127.0.0.1"), model_config.get("port", "8080"))
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return bool((json.loads(r.read()).get("modalities") or {}).get("vision"))
    except Exception:
        return None


def no_vision_line(model_name) -> str:
    """The chat system line refusing images for a server without vision."""
    import html
    from craftwerk.ui_qt.shared import theme

    return (
        f'<div style="color:{theme.FG_MUTE};margin-top:6px;border-left:2px solid {theme.WARN};padding-left:8px">'
        f"Not sent: {html.escape(str(model_name))} has no vision. Start a vision preset, or remove the images - "
        f"your text and images stay in the input.</div>"
    )
