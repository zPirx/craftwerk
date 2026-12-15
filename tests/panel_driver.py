"""Headless panel driver: builds CraftwerkWindow offscreen on a scripted model, with no network and no real store.

Each case runs in a child process whose HOME and AGENTKERN_PROJECT_ROOT are temporary, since craftwerk reads its global
folder at import; run_case starts that child, and the child runs a case of CASES and prints its result as JSON.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NETWORK_CALLS = []


def _guard_network():
    """Fail every urlopen fast and count it, so a case proves it stayed offline."""
    import urllib.request

    def refuse(url, *a, **k):
        NETWORK_CALLS.append(str(getattr(url, "full_url", url)))
        raise OSError("the panel driver refuses the network")

    urllib.request.urlopen = refuse


def open_window(project):
    """Build CraftwerkWindow on project offscreen -> (app, window)."""
    _guard_network()
    sys.path.insert(0, str(ROOT / "src"))
    from craftwerk.engine_host import wire_agentkern

    wire_agentkern()
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from craftwerk.ui_qt.main_window import CraftwerkWindow

    return app, CraftwerkWindow(Path(project))


def spin(app, until, timeout=20.0):
    """Process events until until() is true or timeout seconds pass -> whether it became true."""
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.02)
    return False


def close(app, window, timeout_ms=10000):
    """Close window and wait until no QThread has run for 0.3 s, since Qt aborts a process exiting under a live one."""
    import gc
    from PySide6.QtCore import QThread

    window.close()
    end, quiet_since = time.time() + timeout_ms / 1000, None
    while time.time() < end:
        app.processEvents()
        running = [o for o in gc.get_objects() if isinstance(o, QThread) and o.isRunning()]
        for thread in running:
            thread.wait(1000)
        if running:
            quiet_since = None
        elif quiet_since is None:
            quiet_since = time.time()
        elif time.time() - quiet_since >= 0.3:
            return
        time.sleep(0.02)
    raise AssertionError("QThreads still running " + str(timeout_ms) + " ms after the window closed")


def chat_turn(app, window, text, turns):
    """Send text through the chat panel with the model scripted by turns -> whether the agent thread finished."""
    from agentkern import ai_client
    from agentkern.harness.driver import ScriptedLLM

    ai_client.stream_llama = ScriptedLLM([[tuple(ev) for ev in turn] for turn in turns])
    window.chat_panel.input_box.setPlainText(text)
    window.send_message()
    ctrl = window.agent_controller
    # the finish slot runs after the thread ends and saves the turns; Stop disabled is its first act
    return spin(
        app,
        lambda: (
            getattr(ctrl, "agent_thread", None) is not None
            and ctrl.agent_thread.isFinished()
            and not window.chat_panel.stop_btn.isEnabled()
        ),
    )


def _stored_turns(project):
    import sqlite3

    db = Path(project) / ".agentkern" / "session_store.db"
    if not db.exists():
        return []
    with sqlite3.connect("file:" + str(db) + "?mode=ro", uri=True) as c:
        return [
            r[0] for r in c.execute("select c.role from chat_turns c join events e on e.id = c.event_id order by e.seq")
        ]


def case_build(project):
    app, window = open_window(project)
    built = window.chat_panel is not None and window.agent_controller is not None
    close(app, window)
    return {"built": built}


def case_chat_turn(project):
    app, window = open_window(project)
    t0 = time.time()
    finished = chat_turn(app, window, "say hello", [[["text", "hello from the script"]]])
    waited = round(time.time() - t0, 2)
    close(app, window)
    roles = _stored_turns(project)
    return {"finished": finished, "waited": waited, "roles": roles}


def case_quit_after_turn(project):
    """Quit right after a turn through closeEvent alone, as a user would; the child must exit cleanly."""
    app, window = open_window(project)
    finished = chat_turn(app, window, "say hello", [[["text", "hello from the script"]]])
    window.close()
    app.processEvents()
    return {"finished": finished}


def use_server(window, home, host, port, n_ctx):
    """Point the window at a model server: write a model YAML into the case HOME and select it."""
    models = Path(home) / ".config" / "craftwerk" / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "driver.yaml").write_text(
        "model_name: driver\nserver_parameters:\n"
        "  host: {default: " + host + "}\n  port: {default: " + str(port) + "}\n"
        "  n_ctx: {default: " + str(n_ctx) + "}\n"
    )
    window.app_config.settings["llm_model"] = "driver"


def send(app, window, text, timeout=30.0):
    """Send text through the chat panel to the real model path -> whether that turn's agent thread finished."""
    ctrl = window.agent_controller
    before = getattr(ctrl, "agent_thread", None)
    window.chat_panel.input_box.setPlainText(text)
    window.send_message()
    # done is what a user sees: the thread finished and Send enabled again, which the queued finish slot does
    # after it stores the turn in chat_history - a send before that slot builds on the old history
    return spin(
        app,
        lambda: (
            getattr(ctrl, "agent_thread", None) not in (None, before)
            and ctrl.agent_thread.isFinished()
            and window.chat_panel.send_btn.isEnabled()
        ),
        timeout,
    )


def case_fold_in_window(project):
    """Long prompts through the window on the fake llama.cpp server until the context folds."""
    import os
    from agentkern.harness.fake_server import FakeLlamaServer

    app, window = open_window(project)
    with FakeLlamaServer(
        turns=[[("text", "ok %d" % i)] for i in range(40)], n_ctx=16000, summary_title="Early prompts"
    ) as fake:
        use_server(window, os.environ["HOME"], fake.host, fake.port, 16000)
        sent = 0
        while fake.summaries == 0 and sent < 12:
            if not send(app, window, "prompt %d " % sent + "lorem ipsum dolor " * 700):
                break
            sent += 1
        summaries = fake.summaries
    close(app, window)
    return {"sent": sent, "summaries": summaries, "roles": _stored_turns(project)}


from agentkern.harness.fake_server import FakeLlamaServer  # noqa: E402


def case_compaction_limit(project):
    """Move the compaction-limit slider, change n_ctx, send one turn, and read what the engine received."""
    import os

    app, window = open_window(project)
    sp = window.settings_panel
    with FakeLlamaServer(turns=[[("text", "ok")]], n_ctx=16000) as fake:
        use_server(window, os.environ["HOME"], fake.host, fake.port, 16000)
        sp._load_params("driver")  # what selecting the model in the combo does
        unset = sp.compaction_limit_lbl.text()
        sp.compaction_limit_pct.setValue(70)
        moved = sp.compaction_limit_lbl.text()
        sp._param_widgets["n_ctx"][1].setValue(32768)
        relabelled = sp.compaction_limit_lbl.text()
        sent = send(app, window, "hello")
        pct = window.agent_controller.service.options.get("compaction_trigger_pct")
    close(app, window)
    return {"unset": unset, "moved": moved, "relabelled": relabelled, "sent": sent, "pct": pct}


def case_supersede_matrix(project):
    """Set the supersede row, send a turn, and call apply_supersede with the window's own options and hooks."""
    import os
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QPushButton
    from agentkern.tool_registry import registry

    app, window = open_window(project)
    sp, panel, out = window.settings_panel, window.approval_panel, {}

    def call(key):
        svc = window.agent_controller.service
        ctx = {"options": svc.options, "hooks": svc.hooks, "project_root": project, "session_id": "qt_session"}

        class T(QThread):
            def run(self):
                out[key] = str(registry.execute("apply_supersede", {"eids": ["x"]}, ctx).content)

        th = T()
        th.start()
        return th

    with FakeLlamaServer(turns=[[("text", "ok")], [("text", "ok")]], n_ctx=16000) as fake:
        use_server(window, os.environ["HOME"], fake.host, fake.port, 16000)
        sp._supersede_row.setCurrentText("confirm")
        send(app, window, "hello")
        th = call("confirm")
        spin(app, lambda: panel._pending == 1 or th.isFinished(), timeout=10)
        out["queued"] = panel._pending
        deny = [b for b in panel.findChildren(QPushButton) if "Deny" in b.text()]
        if deny:
            deny[-1].click()
        spin(app, th.isFinished, timeout=10)
        sp._supersede_row.setCurrentText("suggest")
        send(app, window, "again")
        th = call("suggest")
        spin(app, th.isFinished, timeout=10)
        out["queued_after"] = panel._pending
    close(app, window)
    return out


def case_terminal_history(project):
    """Run three commands in the real terminal, then page Execution Output back through them."""
    app, window = open_window(project)
    from craftwerk.ui_qt.components.logs import DynamicLogPane  # importable once the window set the path

    term = window.terminal_panel
    spin(app, lambda: term.process is not None and term.process.alive, timeout=10)
    for word in ("one", "two", "three"):
        term.input_view.setPlainText("echo " + word)
        term.run_command()
        spin(app, lambda: not term.busy, timeout=10)
    pane = window.logs_panel.findChildren(DynamicLogPane)[0]
    pane.combo.setCurrentText("Execution Output")
    pages = [pane.text.toPlainText()]  # live: the output of the newest command
    for _ in range(2):
        pane._pager_nav(-1)
        pages.append(pane.text.toPlainText())
    pane._pager_nav(+1)
    pane._pager_nav(+1)
    pane._pager_nav(+1)  # 2/3, 3/3, then live
    live = pane.pager_lbl.text()
    ring = [(e["cmd"], e["output"].strip(), e["rc"]) for e in term._history_ring]
    close(app, window)
    return {"pages": pages, "live": live, "ring": ring}


def case_highlight(project):
    """Set the highlight colour, restyle the real window, read where it landed, and close cleanly."""
    from PySide6.QtWidgets import QApplication

    app, window = open_window(project)
    window.settings_panel._set_highlight("#aa3311")
    nav = window.library_panel.nav.styleSheet()
    out = {
        "window": "selection-background-color: #aa3311" in window.styleSheet(),
        "library": "#aa3311" in nav,
        "swatch": "#aa3311" in window.settings_panel.highlight_btn.styleSheet(),
        "stored": window.app_config.settings.get("highlight_color"),
    }
    window.settings_panel._set_highlight("")
    out["reset"] = "#aa3311" not in window.library_panel.nav.styleSheet()
    assert QApplication.instance() is app
    close(app, window)
    return out


def case_undo_compaction(project):
    """Fold a long chat on the fake server, undo the fold as the bar does, and read the context back."""
    import os
    from agentkern.harness.fake_server import FakeLlamaServer
    from agentkern.store_db import connect

    app, window = open_window(project)
    with FakeLlamaServer(
        turns=[[("text", "ok %d" % i)] for i in range(40)], n_ctx=16000, summary_title="Early prompts"
    ) as fake:
        use_server(window, os.environ["HOME"], fake.host, fake.port, 16000)
        sent = 0
        while fake.summaries == 0 and sent < 12:
            if not send(app, window, "prompt %d " % sent + "lorem ipsum dolor " * 700):
                break
            sent += 1
    c = connect()
    f, t = c.execute("SELECT covers_from_seq, covers_to_seq FROM summaries WHERE COALESCE(in_context,1)=1").fetchone()
    c.close()
    ctrl = window.agent_controller
    before = [getattr(m, "role", "") for m in ctrl.chat_history]
    res = ctrl.undo_compaction(f, t, "bar")
    after = [getattr(m, "role", "") for m in ctrl.chat_history]
    close(app, window)
    return {"res": res, "before": before, "after": after}


def case_badge_restore(project):
    """Store a read_file call and its result, evict it, restore it as the badge does, and read the context."""
    from agentkern import session_store as store
    from agentkern.agent_types import AssistantMessage, ToolCall, ToolResultMessage, UserMessage
    from agentkern.store_files import evict_turns

    app, window = open_window(project)
    ctrl = window.agent_controller
    sid = ctrl.chat_session_id
    call = ToolCall(id="call-read-1", name="read_file", args={"path": "big.py"})
    result = ToolResultMessage(tool_call_id="call-read-1", content="FULL FILE BYTES")
    store.save_turns([UserMessage(content="read it"), AssistantMessage(content="", tool_calls=[call]), result], sid)
    evict_turns([result.id], sid, stub="[evicted big.py \u2014 ~3k tok reclaimed]")

    def tool_text():
        return [m.content for m in store.load_active_context(sid) if getattr(m, "role", "") == "tool_result"]

    evicted = tool_text()
    missing = ctrl.restore_evicted_tool("no-such-call")
    n = ctrl.restore_evicted_tool("call-read-1")
    restored = tool_text()
    in_memory = [m.content for m in ctrl.chat_history if getattr(m, "role", "") == "tool_result"]
    close(app, window)
    return {"evicted": evicted, "missing": missing, "n": n, "restored": restored, "in_memory": in_memory}


def case_ledger_fold(project):
    """Chat on the fake server until it folds; read the ledger the real sends wrote."""
    import os
    from agentkern.harness.fake_server import FakeLlamaServer
    from agentkern.store_ledger import prompt_ledger

    app, window = open_window(project)
    with FakeLlamaServer(
        turns=[[("text", "ok %d" % i)] for i in range(40)], n_ctx=16000, summary_title="Early prompts"
    ) as fake:
        use_server(window, os.environ["HOME"], fake.host, fake.port, 16000)
        sent = 0
        while fake.summaries == 0 and sent < 12:
            if not send(app, window, "prompt %d " % sent + "lorem ipsum dolor " * 700):
                break
            sent += 1
        send(app, window, "after the fold")
    rows = prompt_ledger(window.agent_controller.chat_session_id)
    close(app, window)
    return {"sent": sent + 1, "rows": rows}


def case_incognito(project):
    """Open incognito, chat a turn, close; report where the turns went and what is left on disk."""
    sys.path.insert(0, str(ROOT / "src"))
    from craftwerk.ui_qt.shared import incognito

    d = incognito.start(project)
    app, window = open_window(project)
    title = window.windowTitle()
    finished = chat_turn(app, window, "a private question", [[["text", "a private answer"]]])
    close(app, window)
    from agentkern.store_db import connect

    c = connect()
    turns = c.execute("SELECT COUNT(*) FROM chat_turns").fetchone()[0]
    c.close()
    held = (d / "session_store.db").exists()
    incognito.end()
    left = sorted(str(p.relative_to(project)) for p in Path(project).rglob("session_store.db*"))
    return {
        "title": title,
        "finished": finished,
        "turns": turns,
        "held": held,
        "gone": not d.exists(),
        "project_stores": left,
    }


def case_fold_preview(project):
    """Fold a chat, read a bar's hover preview, and turn the auto-jump setting on."""
    import os
    from agentkern.harness.fake_server import FakeLlamaServer
    from agentkern.store_db import connect

    app, window = open_window(project)
    with FakeLlamaServer(
        turns=[[("text", "ok %d" % i)] for i in range(40)], n_ctx=16000, summary_title="Early prompts"
    ) as fake:
        use_server(window, os.environ["HOME"], fake.host, fake.port, 16000)
        sent = 0
        while fake.summaries == 0 and sent < 12:
            if not send(app, window, "prompt %d " % sent + "lorem ipsum dolor " * 700):
                break
            sent += 1
    c = connect()
    f, t = c.execute("SELECT covers_from_seq, covers_to_seq FROM summaries").fetchone()
    c.close()
    ctrl = window.agent_controller
    preview = ctrl.preview_folded_range(f, t, "bar")
    calls = []
    ctrl._ev_compaction_start({"folded_count": 3, "level": 1}, calls.append)
    window.chat_panel.cb_auto_jump.setChecked(True)
    saved = window.app_config.settings.get("auto_jump_compaction")
    close(app, window)
    return {"preview": preview, "calls": calls, "saved": saved}


def case_new_chat(project):
    """Chat, start a new chat, chat again, switch back, reopen: each chat keeps its own turns."""
    from agentkern.store_db import connect

    app, window = open_window(project)
    ctrl = window.agent_controller
    first = ctrl.chat_session_id
    chat_turn(app, window, "first chat question", [[["text", "first answer"]]])
    window.chat_panel.new_chat_btn.click()
    app.processEvents()
    second = ctrl.chat_session_id
    emptied = len(ctrl.chat_history)
    chat_turn(app, window, "second chat question", [[["text", "second answer"]]])
    chats = [(c["id"], c["label"]) for c in ctrl.list_chats()]
    menu = [a.text() for a in window.chat_panel.chats_menu().actions()]
    window.chat_panel.switch_chat_requested.emit(first)
    back = [getattr(m, "content", "") for m in ctrl.chat_history]
    c = connect()
    by_session = dict(
        c.execute(
            "SELECT e.session_id, COUNT(*) FROM chat_turns t JOIN events e ON e.id = t.event_id GROUP BY e.session_id"
        ).fetchall()
    )
    c.close()
    close(app, window)
    app2, window2 = open_window(project)
    reopened = window2.agent_controller.chat_session_id
    close(app2, window2)
    return {
        "first": first,
        "second": second,
        "emptied": emptied,
        "chats": chats,
        "menu": menu,
        "back": back,
        "by_session": by_session,
        "reopened": reopened,
    }


def case_image_attach(project):
    """Drop a PNG on the chat input: no vision refuses and keeps it; vision gets an image part."""
    from PySide6.QtCore import QMimeData, QPoint, QPointF, QUrl, Qt
    from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage
    from agentkern import ai_client
    from agentkern.harness.driver import ScriptedLLM

    app, window = open_window(project)
    from craftwerk.ui_qt.shared import attachments

    png = Path(project) / "drop.png"
    img = QImage(64, 48, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(png))
    panel = window.chat_panel
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(png))])
    window.show()
    spin(app, lambda: panel.input_box.isVisible(), 5)
    vp = panel.input_box.viewport()  # Qt delivers a drop only after the widget accepted the enter of the drag
    app.sendEvent(
        vp,
        QDragEnterEvent(
            QPoint(5, 5), Qt.DropAction.CopyAction, md, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
        ),
    )
    app.sendEvent(
        vp,
        QDropEvent(
            QPointF(5, 5), Qt.DropAction.CopyAction, md, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
        ),
    )
    dropped = [p["name"] for p in panel.pending_images]
    panel.input_box.setPlainText("what colour?")
    attachments.server_has_vision = lambda mc, timeout=2.0: False
    window.send_message()
    refused = {"pending": len(panel.pending_images), "text": panel.input_box.toPlainText()}
    attachments.server_has_vision = lambda mc, timeout=2.0: True
    seen, script = [], ScriptedLLM([[["text", "red"]]])

    def capture(mc, sp, msgs, tools, opts):
        seen.append(msgs)
        yield from script(mc, sp, msgs, tools, opts)

    ai_client.stream_llama = capture
    window.send_message()
    ctrl = window.agent_controller
    spin(
        app,
        lambda: (
            getattr(ctrl, "agent_thread", None) is not None
            and ctrl.agent_thread.isFinished()
            and not panel.stop_btn.isEnabled()
        ),
    )
    user = [m for m in seen[0] if m["role"] == "user"][-1] if seen else {}
    parts = user.get("content") if isinstance(user.get("content"), list) else []
    stored = sorted(p.name for p in (Path(project) / ".craftwerk" / "attachments").rglob("*.png"))
    history = [len(getattr(m, "images", None) or []) for m in ctrl.chat_history if getattr(m, "role", "") == "user"]
    after = {"pending": len(panel.pending_images), "strip": panel.attach_strip.isVisible()}
    close(app, window)
    return {
        "dropped": dropped,
        "refused": refused,
        "parts": [p.get("type") for p in parts],
        "url": (parts[1]["image_url"]["url"][:22] if len(parts) > 1 and parts[1].get("image_url") else ""),
        "stored": stored,
        "history": history,
        "after": after,
    }


def case_preset_combo(project):
    """The titlebar preset dropdown lists presets, syncs with settings, and elides when narrow."""
    home = Path.home() / ".config" / "craftwerk" / "models"
    home.mkdir(parents=True, exist_ok=True)
    long_a = "Qwen3.8-27B-UD-Q4_K_XL MTP 96k kv-q8"
    long_b = "Qwen3.8-27B-UD-Q4_K_XL MTP vision 72k kv-q8"
    for i, n in enumerate((long_a, long_b)):
        (home / f"p{i}.yaml").write_text(f"model_name: {n}\nserver_parameters: {{port: {{default: 1}}}}\n")
    app, window = open_window(project)
    combo, sc = window.preset_combo, window.settings_panel.model_combo
    names = [combo.itemText(i) for i in range(combo.count())]
    combo.textActivated.emit(long_b)
    picked = {"setting": window.app_config.settings.get("llm_model"), "settings_combo": sc.currentText()}
    sc.setCurrentText(long_a)
    followed = combo.currentText()
    combo.resize(90, combo.height())
    elided = combo.elided_text()
    combo.grab()  # the elided paint runs
    wide = combo.full_list_width() >= combo.fontMetrics().horizontalAdvance(long_b)
    close(app, window)
    return {"names": names, "picked": picked, "followed": followed, "elided": elided, "wide": wide}


def case_spine_refresh(project):
    """The Snapshots tab follows a snapshot and a chat switch without its button; hidden, it catches up at show."""
    app, window = open_window(project)
    window.show()
    spin(app, lambda: False, 1)
    ctrl, snaps = window.agent_controller, window.snapshots_panel
    section = snaps.snapshot_section
    window.central_tabs.setCurrentWidget(snaps)
    spin(app, lambda: False, 0.5)
    first = ctrl.chat_session_id
    ctrl.create_snapshot_now("one")
    after_create = section.list.count()
    ctrl.new_chat()
    after_switch = section.list.count()
    window.central_tabs.setCurrentWidget(window.store_panel)
    spin(app, lambda: False, 0.5)
    ctrl.switch_session(first)
    hidden = section.list.count()
    window.central_tabs.setCurrentWidget(snaps)
    spin(app, lambda: False, 0.5)
    shown = section.list.count()
    close(app, window)
    return {"after_create": after_create, "after_switch": after_switch, "hidden": hidden, "shown": shown}


def case_reload_newest(project):
    """Three reads of one file, all evicted: reload brings back the newest only; a second reload changes nothing."""
    app, window = open_window(project)
    from agentkern import session_store as _store
    from agentkern.agent_types import AssistantMessage, ToolCall, ToolResultMessage, UserMessage

    ctrl = window.agent_controller
    sid = ctrl.chat_session_id
    msgs = [UserMessage(content="read it")]
    for i in range(3):
        msgs.append(AssistantMessage(tool_calls=[ToolCall(id="c%d" % i, name="read_file", args={"path": "a.py"})]))
        msgs.append(ToolResultMessage(tool_call_id="c%d" % i, content="version %d" % i))
    _store.save_turns(msgs, sid)
    results = [m for m in msgs if m.role == "tool_result"]
    from agentkern.store_files import evict_turns

    evict_turns([m.id for m in results], sid)

    def state():
        c = _store.connect()
        try:
            return [
                c.execute("SELECT COALESCE(in_context,1) FROM chat_turns WHERE event_id=?", (m.id,)).fetchone()[0]
                for m in results
            ]
        finally:
            c.close()

    ctrl.reload_file_manual("a.py")
    first = state()
    ctrl.reload_file_manual("a.py")
    second = state()
    close(app, window)
    return {"first": first, "second": second}


def case_moe_params(project):
    """Settings: a preset declaring n_cpu_moe renders it; one without greys it; a switch reloads the controls."""
    home = Path.home() / ".config" / "craftwerk" / "models"
    home.mkdir(parents=True, exist_ok=True)
    tpl = "server_command_template: 'srv --ctx-size {n_ctx} --temp {temp}%s'\n"
    (home / "moe-a.yaml").write_text(
        "model_name: moe-a\n"
        + tpl % " --n-cpu-moe {n_cpu_moe}"
        + "server_parameters: {n_ctx: {default: 100000}, temp: {default: 0.6}, "
        "n_cpu_moe: {default: 0}}\n"
    )
    (home / "moe-b.yaml").write_text(
        "model_name: moe-b\n" + tpl % "" + "server_parameters: {n_ctx: {default: 50000}, temp: {default: 0.6}}\n"
    )
    app, window = open_window(project)
    from craftwerk.ui_qt.shared import model_overrides as _mo

    sp = window.settings_panel
    sp.model_combo.setCurrentText("moe-a")
    moe = sp._param_widgets["n_cpu_moe"][1]
    a_enabled = moe.isEnabled()
    moe.setValue(6)
    a_cmd = _mo.render_command("moe-a")
    sp.model_combo.setCurrentText("moe-b")
    b_enabled = moe.isEnabled()
    b_ctx = sp._param_widgets["n_ctx"][1].value()
    sp._param_widgets["temp"][1].setValue(0.7)
    b_override = sorted(_mo.load_override("moe-b"))
    close(app, window)
    return {"a_enabled": a_enabled, "a_cmd": a_cmd, "b_enabled": b_enabled, "b_ctx": b_ctx, "b_override": b_override}


def case_bench_section(project):
    """Settings shows every measured combination in a table, the selected preset's first, the measured max beside
    n_ctx, and applies a row; an agent-queued run continues the chat."""
    home = Path.home() / ".config" / "craftwerk" / "models"
    home.mkdir(parents=True, exist_ok=True)
    (home / "bench-a.yaml").write_text(
        "model_name: bench-a\nserver_command_template: 'srv --ctx-size {n_ctx} "
        "--n-cpu-moe {n_cpu_moe}'\nserver_parameters: {n_ctx: {default: 100000}, "
        "n_cpu_moe: {default: 0}, port: {default: 8080}}\n"
    )
    app, window = open_window(project)
    from craftwerk import bench  # importable once open_window put src on the path

    mid = bench.machine()["id"]
    row = {
        "machine": mid,
        "preset": "bench-a",
        "settings": {"n_cpu_moe": "6"},
        "n_ctx_fit": 236288,
        "fills": [{"tokens": 8000, "pp_tps": 1546.7, "tg_tps": 91.8}],
        "build": "13180",
        "ts": "2026-12-11T02:00:00+01:00",
    }
    sp = window.settings_panel
    sec = sp.bench_section
    sp.model_combo.setCurrentText("bench-a")
    unmeasured = (sp.ctx_fit_lbl.text(), sec.status_lbl.text(), sec.table.isVisibleTo(sec))
    bench.append(dict(row, preset="bench-b", ts="2026-12-11T03:00:00+01:00"))
    bench.append(dict(row, settings={"n_cpu_moe": "0"}, n_ctx_fit=121088, ts="2026-12-11T01:00:00+01:00"))
    bench.append(row)
    sp.on_model_changed("bench-a")
    initial = sp.ctx_fit_lbl.text()
    table = [[sec.table.item(r, c).text() for c in (0, 1, 5)] for r in range(sec.table.rowCount())]
    sec.only_mine.setChecked(True)
    only = sec.table.rowCount()
    sec.only_mine.setChecked(False)
    sp._param_widgets["n_ctx"][1].setValue(150000)
    over = (sp.ctx_fit_lbl.text(), sp.ctx_fit_lbl.property("over"))
    apply_before = sec.btn_apply.isEnabled()
    sec.table.selectRow(0)
    sec._apply_selected()
    applied = (
        sp._param_widgets["n_ctx"][1].value(),
        sp._param_widgets["n_cpu_moe"][1].value(),
        sp.ctx_fit_lbl.text(),
        sp.ctx_fit_lbl.property("over"),
        sec.table.item(0, 0).text(),
        sec.status_lbl.text(),
    )
    from craftwerk.ui_qt.shared.bench_runner import runner

    started, sent = [], []
    runner().start = lambda req: started.append(req) or True
    ctl = window.agent_controller
    ctl.send_message = lambda: sent.append(window.chat_panel.input_box.toPlainText())
    runner().queue(
        {
            "preset": "bench-a",
            "mode": "measure",
            "settings": {},
            "apply": False,
            "source": "agent",
            "chat_session_id": ctl.chat_session_id,
        }
    )
    ctl._start_queued_bench()
    ctl._on_bench_started(started[0])
    running = window.chat_panel.send_btn.isEnabled()
    ctl._on_bench_finished({"request": started[0], "rows": [row], "error": None, "applied": None, "server_ready": True})
    close(app, window)
    return {
        "unmeasured": unmeasured,
        "initial": initial,
        "table": table,
        "only": only,
        "over": over,
        "apply_before": apply_before,
        "applied": applied,
        "restart_model": started[0].get("restart_model"),
        "send_enabled_while_running": running,
        "sent": sent,
    }


def case_settings_scale(project):
    """The Settings panel shrinks to its narrowest grid, wraps its grids as it narrows, and never stretches inputs."""
    from PySide6.QtWidgets import QComboBox, QScrollArea, QSlider, QAbstractSpinBox, QWidget

    home = Path.home() / ".config" / "craftwerk" / "models"
    home.mkdir(parents=True, exist_ok=True)
    for name, ctx in (("scale-big", 600000), ("scale-small", 100000)):
        (home / (name + ".yaml")).write_text(
            "model_name: %s\nserver_command_template: 'srv --ctx-size {n_ctx}'\n"
            "server_parameters: {n_ctx: {default: %d}}\n" % (name, ctx)
        )
    app, window = open_window(project)
    sp = window.settings_panel
    from craftwerk import bench

    bench.append(
        {
            "machine": bench.machine()["id"],
            "preset": "scale-small",
            "settings": {},
            "n_ctx_fit": 120000,
            "fills": [],
            "ts": "2026-12-11T01:00:00+01:00",
        }
    )
    sp.model_combo.setCurrentText("scale-big")
    sp.model_combo.setCurrentText("scale-small")
    switched = [sp.ctx_fit_lbl.text(), sp.ctx_fit_lbl.property("over")]
    area = sp.findChild(QScrollArea)
    sp.setParent(None)
    out = {"min_width": area.widget().minimumSizeHint().width(), "switched": switched}
    grids = [g.layout() for g in sp.findChildren(QWidget) if type(g.layout()).__name__ == "_FlowCells"]
    for width in (1900, 1000, 700):
        sp.resize(width, 900)
        sp.show()
        spin(app, lambda: False, timeout=0.5)
        widest = {}
        for cls in (QComboBox, QSlider, QAbstractSpinBox):
            widest[cls.__name__] = max(w.width() for w in area.widget().findChildren(cls) if w.isVisibleTo(sp))
        out[str(width)] = {
            "hbar": area.horizontalScrollBar().maximum(),
            "widest": widest,
            "columns": sorted({g.columns(g.geometry().width()) for g in grids}),
        }
    from PySide6.QtWidgets import QLineEdit

    out["inner_editors_fit"] = all(
        e.width() <= e.parentWidget().width()
        for e in area.widget().findChildren(QLineEdit)
        if isinstance(e.parentWidget(), QAbstractSpinBox)
    )
    close(app, window)
    return out


def case_vision_toggle(project):
    """A vision switch beside both preset dropdowns mirrors the Settings vision parameter both ways; a preset that
    loads an image encoder gets the switch without declaring it, and one that loads none greys it out."""
    home = Path.home() / ".config" / "craftwerk" / "models"
    home.mkdir(parents=True, exist_ok=True)
    (home / "vis.yaml").write_text(
        "model_name: vis\n"
        "server_command_template: 'srv --mmproj /m.gguf --ctx-size {n_ctx}'\n"
        "server_parameters: {n_ctx: {default: 8192}}\n"
    )
    (home / "txt.yaml").write_text(
        "model_name: txt\nserver_command_template: 'srv --ctx-size {n_ctx}'\n"
        "server_parameters: {n_ctx: {default: 8192}}\n"
    )
    app, window = open_window(project)
    from craftwerk import bench

    bench.live_servers = lambda: []  # a server running on this machine would open the restart question
    from craftwerk.ui_qt.shared import model_overrides as mo

    sp = window.settings_panel
    head, row, src = window.vision_toggle, sp.vision_toggle, sp._param_widgets["vision"][1]
    sp.model_combo.setCurrentText("vis")
    shown = [head.isEnabled(), row.isEnabled(), head.isChecked(), row.isChecked()]
    head.click()  # off from the agent header
    off = [src.isChecked(), row.isChecked(), mo.render_command("vis").count("--mmproj"), sp.model_combo.currentText()]
    src.setChecked(True)  # on again from Launch parameters
    back = [head.isChecked(), row.isChecked(), mo.render_command("vis").count("--mmproj")]
    sp.model_combo.setCurrentText("txt")
    none = [head.isEnabled(), row.isEnabled(), head.toolTip()]
    close(app, window)
    return {"shown": shown, "off": off, "back": back, "none": none}


CASES = {
    "vision_toggle": case_vision_toggle,
    "settings_scale": case_settings_scale,
    "bench_section": case_bench_section,
    "moe_params": case_moe_params,
    "reload_newest": case_reload_newest,
    "spine_refresh": case_spine_refresh,
    "preset_combo": case_preset_combo,
    "image_attach": case_image_attach,
    "new_chat": case_new_chat,
    "incognito": case_incognito,
    "fold_preview": case_fold_preview,
    "ledger_fold": case_ledger_fold,
    "badge_restore": case_badge_restore,
    "undo_compaction": case_undo_compaction,
    "highlight": case_highlight,
    "terminal_history": case_terminal_history,
    "supersede_matrix": case_supersede_matrix,
    "build": case_build,
    "chat_turn": case_chat_turn,
    "quit_after_turn": case_quit_after_turn,
    "fold_in_window": case_fold_in_window,
    "compaction_limit": case_compaction_limit,
}


def run_case(name, tmp):
    """Run case name in a child process on tmp/home and tmp/project -> its result dict, with network_calls."""
    home, project = Path(tmp) / "home", Path(tmp) / "project"
    home.mkdir(parents=True, exist_ok=True)
    project.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HOME=str(home), AGENTKERN_PROJECT_ROOT=str(project), QT_QPA_PLATFORM="offscreen")
    r = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), name, str(project)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    if r.returncode != 0 or not lines:
        raise AssertionError("case " + name + " exited " + str(r.returncode) + ": " + r.stderr[-800:])
    return json.loads(lines[-1])


if __name__ == "__main__":
    result = CASES[sys.argv[1]](sys.argv[2])
    result["network_calls"] = NETWORK_CALLS
    print(json.dumps(result))
