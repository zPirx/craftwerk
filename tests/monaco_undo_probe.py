"""Load the editor template with the user's cached Monaco and check that an agent edit is one undo step."""

import json
import sys
import time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView

tpl, out = sys.argv[1], Path(sys.argv[2])
base = (Path.home() / ".config/craftwerk/cache/monaco/package/min").resolve().as_uri()
out.write_text(Path(tpl).read_text().format(base_url=base, wrap_initial="'on'", minimap_initial="false", font_size=12))
app = QApplication(sys.argv[:1])
v = QWebEngineView()
v.resize(800, 600)
v.load(QUrl.fromLocalFile(str(out)))
v.show()


def js(code, t=10):
    box = []
    v.page().runJavaScript(code, 0, lambda r: box.append(r))
    end = time.time() + t
    while not box and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    return box[0] if box else "<no result>"


def wait(cond, t=20):
    end = time.time() + t
    while time.time() < end:
        if js(cond) is True:
            return True
        time.sleep(0.05)
    return False


print("READY", wait("!!window.editor"))
res = {}
for speed in (0, 5):
    js(
        "window.setCode('alpha beta gamma\\n'); window.editor.setPosition({lineNumber:1,column:1}); window.editor.trigger('k','type',{text:'U'})"
    )
    before = js("window.editor.getValue()")
    js("window.animateEdit(window.editor.getValue(), 'Ualpha BETA gamma delta\\n', %d, true)" % speed)
    wait("window._dcTypeTimer === null || window._dcTypeTimer === undefined", 20)
    after = js("window.editor.getValue()")
    js("window.editor.trigger('k','undo',null)")
    u1 = js("window.editor.getValue()")
    js("window.editor.trigger('k','undo',null)")
    u2 = js("window.editor.getValue()")
    res[speed] = dict(before=before, after=after, undo1=u1, undo2=u2)
print("RES", json.dumps(res))
