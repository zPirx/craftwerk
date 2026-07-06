"""HarnessRun: construct AgentLoop headless on a TEMP DB copy, stubbed LLM.

DO-NOT (H5): never drive the live store - temp-copy DB AND redirect logs/KB;
smoke the fresh path too (565 scar: copy branch != no-DB branch).
"""
from __future__ import annotations
import shutil, tempfile
from pathlib import Path


class ScriptedLLM:
    """stream_llama stand-in: yields pre-scripted (etype, edata) event turns.

    turns = [ [ (etype, edata), ... ],  # LLM response for loop iteration 1
              [ ... ] ]                 # iteration 2, etc.
    A turn with no tool_start events ends the run (natural exit).
    """

    def __init__(self, turns: list[list[tuple]]):
        self.turns = list(turns)
        self.calls = 0

    def __call__(self, model_config, system_prompt, llm_messages, tools, options):
        self.calls += 1
        if not self.turns:
            yield ("text", "[scripted: no turns left]")
            return
        for etype, edata in self.turns.pop(0):
            yield (etype, edata)


class HarnessRun:
    """One headless run. Usage:
        with HarnessRun(script=ScriptedLLM([...])) as h:
            h.run("do the thing")
            assert h.trace.fold_fired()
    """

    class _Project:  # minimal host project: what the gate + ReadFile need
        def __init__(self, root: Path):
            self.project_root = root

    def __init__(self, script=None, live=False, options=None, session_id="qt_session",
                 files: dict | None = None, keep_from_answer=None, copy_store=False,
                 seed_turns: list | None = None,
                 model_config=None):
        if script is None and not live:
            raise ValueError("stubbed default: pass script=ScriptedLLM(...) or live=True")
        self.script, self.live = script, live
        self.session_id = session_id
        self.options = {"tool_call_limit": 25, **(options or {})}
        self.files = files or {}
        self.keep_from_answer = keep_from_answer
        self.copy_store = copy_store
        self.seed_turns = seed_turns or []
        # 685: live needs a REAL host/port (stubbed path never reads it)
        self.model_config = model_config
        if live and not self.model_config:
            from agentkern.ai_client import get_available_models
            _ms = get_available_models()
            self.model_config = _ms[0] if _ms else {"host": "127.0.0.1", "port": "8080"}
        self.model_config = self.model_config or {}
        if not self.live and not self.model_config.get("host"):
            # 868: scripted fold probes a socket before the stubbed summarizer;
            # give it the local host so the probe passes (summary stays stubbed).
            self.model_config = {"host": "127.0.0.1", "port": "8080"}
        self.trace = None
        self._tmpd = None
        self._saved = {}

    # -- lifecycle --
    def __enter__(self):
        from agentkern import store_db, ai_client
        from agentkern.harness.trace import Trace

        # 1. TEMP DB (404 pattern; 565: handle the fresh path - no real DB yet)
        self._tmpd = Path(tempfile.mkdtemp(prefix="harness_"))
        real = store_db.db_path()
        tmp = self._tmpd / (real.name if real else "harness.db")
        if self.copy_store and real and Path(real).exists():
            shutil.copy2(real, tmp)          # copy path
        # else: FRESH path (DEFAULT since 681) - schema on first connect; copy_store=True opts in
        self._saved["db_path"] = store_db.db_path
        store_db.db_path = lambda: tmp        # repoint ALL connects
        from agentkern import git_tools as _gt  # patch693: no shadow-commit under harness
        self._saved["shadow_disabled"] = _gt.SHADOW_DISABLED
        _gt.SHADOW_DISABLED = True

        # 2. LOG/KB REDIRECT rides the DB repoint (same db_path chokepoint);
        #    debug channel files: point the debug log dir into the tmpdir.
        try:
            from agentkern import debug as _dbg
            if hasattr(_dbg, "log_dir"):
                self._saved["log_dir"] = _dbg.log_dir
                _dbg.log_dir = lambda: self._tmpd
        except Exception:
            pass

        # 3. STUB the LLM seams: stream (module-level) + the two compaction
        #    micro-calls (raw requests.post inside - stub the FNs, not transport)
        if not self.live:
            self._saved["stream_llama"] = ai_client.stream_llama
            ai_client.stream_llama = self.script
            from agentkern import compaction as _cmp
            self._saved["choose_keep_from_llm"] = _cmp.choose_keep_from_llm
            self._saved["summarize_with_llm"] = _cmp.summarize_with_llm
            _kfa = self.keep_from_answer
            _cmp.choose_keep_from_llm = lambda mc, msgs, cut: _kfa
            _cmp.summarize_with_llm = lambda mc, text, on_delta=None: "[scripted summary]"

        # 3b. TMP PROJECT DIR (jail-safe root) + scenario file setup
        # patch689: an explicit options project_root (sub_agent real-tree
        # delegation) wins over the tmp ghost dir; DB stays tmp regardless.
        _override = self.options.get("project_root")
        proj_root = Path(_override) if _override else (self._tmpd / "project")
        proj_root.mkdir(exist_ok=True)
        for rel, spec in self.files.items():
            body = spec.get("content", "") * int(spec.get("repeat", 1))
            fp = proj_root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(body)

        # 3c. eviction BASELINE (tmp DB is a copy - pre-existing ic2 rows exist)
        from agentkern import store_db as _sdb
        with _sdb.connect() as _c:
            self._evict_base = _c.execute(
                "SELECT COUNT(*) FROM chat_turns WHERE in_context=2").fetchone()[0]

        # 4. Headless AgentLoop = third bus host
        self.trace = Trace()
        # patch863: seed pre-existing turns so run ENTERS a target band
        if self.seed_turns:
            from agentkern import session_store as _ss863
            _ss863.save_turns(self.seed_turns, self.session_id)
        self.loop = ai_client.AgentLoop(
            model_config=self.model_config, options=self.options,
            context={"chat_session_id": self.session_id,
                     "project": self._Project(proj_root),
                     "project_root": str(proj_root),
                     "options": self.options})
        self.loop.subscribe(self.trace)
        # patch866: AgentLoop assembles from self.messages (empty at start);
        # load seeded turns into memory so compaction/eviction see history.
        if self.seed_turns:
            from agentkern import session_store as _ss866
            self.loop.messages = list(_ss866.load_turns(self.session_id))
        return self

    def run(self, prompt: str):
        # HOST DUTY: persist turns as they land (the Qt host's 516 debounce
        # twin) - the 582/583 evict legs resolve tool_call_ids via the STORE.
        from agentkern import session_store as _ss

        def _persist(_ev):
            if _ev.type in ("message_end", "turn_end"):
                try:
                    _ss.save_turns(self.loop.messages, self.session_id)
                except Exception as e:
                    print(f"[harness] persist failed: {e}")  # loud, s4
        self.loop.subscribe(_persist)
        self.loop.run(prompt)
        _ss.save_turns(self.loop.messages, self.session_id)  # final flush
        try:  # patch806: seq range for the fingerprint, read while tmp store lives
            from agentkern import store_db as _sdb806
            _c806 = _sdb806.connect()
            _row806 = _c806.execute("SELECT MIN(seq), MAX(seq) FROM events WHERE session_id=?",
                                    (self.session_id,)).fetchone()
            self.trace.seq_range = (_row806[0], _row806[1]) if _row806 else (None, None)
            _c806.close()
        except Exception:
            self.trace.seq_range = (None, None)
        return self.trace

    def __exit__(self, *exc):
        from agentkern import store_db, ai_client
        try:  # capture eviction ground truth BEFORE the tmp store dies
            self.trace.evicted_count = len(self.trace.evictions()) - getattr(self, "_evict_base", 0)
        except Exception:
            self.trace.evicted_count = -1  # store query failed - visible, not silent
        store_db.db_path = self._saved["db_path"]
        if "shadow_disabled" in self._saved:  # patch693
            from agentkern import git_tools as _gt
            _gt.SHADOW_DISABLED = self._saved["shadow_disabled"]
        if "stream_llama" in self._saved:
            ai_client.stream_llama = self._saved["stream_llama"]
            from agentkern import compaction as _cmp
            _cmp.choose_keep_from_llm = self._saved["choose_keep_from_llm"]
            _cmp.summarize_with_llm = self._saved["summarize_with_llm"]
        if "log_dir" in self._saved:
            from agentkern import debug as _dbg
            _dbg.log_dir = self._saved["log_dir"]
        shutil.rmtree(self._tmpd, ignore_errors=True)
        return False
