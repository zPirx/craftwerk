"""patch536/538/539 net: unload=evict keeps the pair; reread reuses tcid;
heal stays quiet (no dropped turns) in both flows."""
import pytest
from agentkern import store_db


@pytest.fixture
def tmp_store(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(store_db, "db_path", lambda *a, **k: db, raising=False)
    c = store_db.connect(); c.close()
    return "qt_session"


def _calls_and_results(msgs):
    calls, results = set(), set()
    for m in msgs:
        for tc in (getattr(m, "tool_calls", None) or []):
            calls.add(tc.id)
        tid = getattr(m, "tool_call_id", None)
        if tid:
            results.add(tid)
    return calls, results


def test_unload_evict_pair_survives(tmp_store):
    sid = tmp_store
    from agentkern import store_files as sf, session_store as ss
    sf.stage_or_load_file("a.txt", "hello world", sid, load=True)
    tids = sf.tool_result_ids_for_path("a.txt", sid)
    assert tids, "stage produced no in-context result"
    sf.evict_turns(tids, sid, stub="unloaded by user")
    msgs = ss.load_active_context(sid)
    calls, results = _calls_and_results(msgs)
    assert calls and calls == results, (
        "pair split after evict: calls=%s results=%s" % (calls, results))


def test_reread_reuses_tcid_heal_quiet(tmp_store):
    sid = tmp_store
    from agentkern import store_files as sf, session_store as ss
    sf.stage_or_load_file("a.txt", "v1", sid, load=True)
    t1 = sf._prior_tcid_for_path("a.txt", sid)
    old = sf.tool_result_ids_for_path("a.txt", sid)
    pair = sf.parent_call_ids_for_results(old, sid)
    assert pair, "single-call parent not resolved"
    ss.mark_out_of_context(list(old) + pair, sid)
    sf.stage_or_load_file("a.txt", "v2", sid, load=True)
    t2 = sf._prior_tcid_for_path("a.txt", sid)
    assert t1 == t2, "supersede minted a new tcid (536 regression)"
    msgs = ss.load_active_context(sid)
    calls, results = _calls_and_results(msgs)
    assert calls == results, "heal not quiet: %s vs %s" % (calls, results)
    bodies = [getattr(m, "content", "") for m in msgs
              if getattr(m, "tool_call_id", None)]
    assert any("v2" in b for b in bodies) and not any("v1" in b for b in bodies)


def test_multicall_parent_not_folded(tmp_store):
    sid = tmp_store
    from agentkern import store_files as sf
    sf.stage_or_load_file("b.txt", "bb", sid, load=True)
    res = sf.tool_result_ids_for_path("b.txt", sid)
    # parent has exactly one call -> eligible; an empty subset is not
    assert sf.parent_call_ids_for_results([], sid) == []
    assert sf.parent_call_ids_for_results(res, sid)


def test_unload_marks_row_evicted(tmp_store):
    sid = tmp_store
    from agentkern import store_files as sf
    sf.stage_or_load_file("c.txt", "cc", sid, load=True)
    tids = sf.tool_result_ids_for_path("c.txt", sid)
    sf.evict_turns(tids, sid, stub="x")
    rows = sf.loaded_files_in_context(sid)
    rec = next(r for r in rows if str(r["path"]).endswith("c.txt"))
    assert rec.get("evicted") is True
    assert rec.get("status") == "evicted", "memo stale or status unmapped"


def test_evicted_beats_folded_history(tmp_store):
    sid = tmp_store
    from agentkern import store_files as sf, session_store as ss
    sf.stage_or_load_file("d.txt", "v1", sid, load=True)
    old = sf.tool_result_ids_for_path("d.txt", sid)
    pair = sf.parent_call_ids_for_results(old, sid)
    ss.mark_out_of_context(list(old) + pair, sid)   # folded history
    sf.stage_or_load_file("d.txt", "v2", sid, load=True)
    sf.evict_turns(sf.tool_result_ids_for_path("d.txt", sid), sid, stub="x")
    rec = next(r for r in sf.loaded_files_in_context(sid)
               if str(r["path"]).endswith("d.txt"))
    assert rec["status"] == "evicted", "folded history masked the evict (541)"
