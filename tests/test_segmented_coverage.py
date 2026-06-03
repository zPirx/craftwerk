"""patch 99 coverage invariant (roadmap §3.1).

Among in_context=1 summaries: contiguous, non-overlapping, each covers exactly
the turns it folded; all folded raw turns survive at in_context=0; level-1 folds
never supersede prior summaries (no telephone game).
"""
import os
import tempfile
import importlib
import uuid

import pytest


@pytest.fixture()
def store(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", d)
    from dev_center.core import session_store as s
    importlib.reload(s)
    return s


def _user(store, sid, text):
    from dev_center.core.agent_types import UserMessage
    m = UserMessage(content=text)
    store.save_turns([m], sid)
    return m


def _summary(store, sid, body, cf, ct):
    from dev_center.core.agent_types import CompactionMessage
    c = CompactionMessage(summary=body, covers_from_seq=cf, covers_to_seq=ct)
    store.save_compaction_summary(c, cf, ct, sid, level=1, supersedes=None)
    store.mark_out_of_context(
        [m.id for m in store.load_folded_range(sid, cf, ct)], sid)
    return c


def _seq_of(store, sid, mid):
    conn = store.connect()
    try:
        r = conn.execute("SELECT seq FROM events WHERE id=?", (mid,)).fetchone()
        return r[0] if r else None
    finally:
        conn.close()


def test_segments_contiguous_nonoverlapping_exact(store):
    sid = "test_seg"
    msgs = [_user(store, sid, f"turn {i}") for i in range(9)]
    seqs = [_seq_of(store, sid, m.id) for m in msgs]

    # three single-pass segments over the first 6 turns; last 3 stay raw
    seg_a = (seqs[0], seqs[2])
    seg_b = (seqs[3], seqs[5])
    ca = _summary(store, sid, "A", *seg_a)
    cb = _summary(store, sid, "B", *seg_b)

    # fold the segment turns out of context
    folded = []
    for lo, hi in (seg_a, seg_b):
        conn = store.connect()
        try:
            ids = [r[0] for r in conn.execute(
                "SELECT t.event_id FROM chat_turns t JOIN events e "
                "ON e.id=t.event_id WHERE e.session_id=? AND e.seq BETWEEN ? AND ?",
                (sid, lo, hi)).fetchall()]
        finally:
            conn.close()
        folded += ids
    store.mark_out_of_context(folded, sid)

    cov = store.coverage_diagnostics(sid)
    assert "error" not in cov, cov.get("error")
    assert cov["n_summaries"] == 2
    assert cov["overlaps"] == [], cov["overlaps"]
    assert cov["gaps"] == [], cov["gaps"]

    ranges = sorted((f, t) for (f, t, _l, _s) in cov["summaries"])
    assert ranges == [seg_a, seg_b]
    # each segment covers exactly its 3 turns
    for f, t in ranges:
        assert t - f + 1 == 3

    # all folded raw turns survive at in_context=0; recoverable
    for lo, hi in (seg_a, seg_b):
        recovered = store.load_folded_range(sid, lo, hi)
        assert len(recovered) == 3


def test_prior_summaries_stand_not_superseded(store):
    sid = "test_stand"
    msgs = [_user(store, sid, f"t{i}") for i in range(6)]
    seqs = [_seq_of(store, sid, m.id) for m in msgs]
    _summary(store, sid, "first", seqs[0], seqs[2])
    _summary(store, sid, "second", seqs[3], seqs[5])

    # both level-1 segments remain standing (in_context=1)
    standing = store.active_summary_event_ids(sid)
    assert len(standing) == 2

    # zero summaries folded out by a level-1 fold (no telephone game)
    conn = store.connect()
    try:
        superseded = conn.execute(
            "SELECT COUNT(*) FROM summaries WHERE COALESCE(in_context,1)=0"
        ).fetchone()[0]
    finally:
        conn.close()
    assert superseded == 0
