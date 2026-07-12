"""Linkable, suppressible confirm dialog (patch350). ONE helper for every
confirm site. Honors app_config['suppressed_dialogs'][key]; offers a 'don\'t ask
again' checkbox; renders rich text so a help link can ride along.
The link target is opened by a callback the host wires (Library tab, patch354)."""
from PySide6.QtWidgets import QMessageBox, QCheckBox
from PySide6.QtCore import Qt


# host wires this: fn(anchor:str) -> None  (opens Library at the help topic)
_help_link_handler = None


def set_help_link_handler(fn):
    global _help_link_handler
    _help_link_handler = fn


def confirm(parent, app_config, key, title, body, help_anchor=None):
    """Return True if the user confirms (or the dialog is suppressed).
    key: stable string identifying this dialog (the suppress flag + help anchor).
    help_anchor: a 'file#section' the 'Learn more' link opens in the Library."""
    suppressed = (app_config.settings.get("suppressed_dialogs", {}) or {})
    if suppressed.get(key):
        return True

    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Question)
    text = body
    if help_anchor:
        text += f'<br><br><a href="help:{help_anchor}">Learn more &rarr;</a>'
    box.setText(text)
    box.setTextFormat(Qt.TextFormat.RichText)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.No)

    cb = QCheckBox("Don't show this confirmation again")
    box.setCheckBox(cb)

    def _on_link(href):
        if href.startswith("help:") and _help_link_handler:
            _help_link_handler(href[5:])
    # QMessageBox emits the message-text link via its label; connect defensively
    try:
        box.findChild(type(box.children()[0]))
    except Exception:
        pass
    box.setProperty("_help", help_anchor or "")
    # the label is a QLabel child; route its linkActivated
    from PySide6.QtWidgets import QLabel
    for lbl in box.findChildren(QLabel):
        try:
            lbl.linkActivated.connect(_on_link)
        except Exception:
            pass

    ans = box.exec()
    if ans == QMessageBox.Yes:
        if cb.isChecked():
            d = dict(app_config.settings.get("suppressed_dialogs", {}) or {})
            d[key] = True
            app_config.settings.update({"suppressed_dialogs": d})
            app_config.save()
        return True
    return False


def reset_suppressed(app_config):
    """Clear every 'don't ask again' flag — all confirmations return."""
    app_config.settings.update({"suppressed_dialogs": {}})
    app_config.save()
