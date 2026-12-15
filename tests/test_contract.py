"""Twin-host contract test - runs headless in BOTH craftwerk and rldeck.
Asserts the 45fd020 UI-read surface + manifest keep their frozen shape
against the host's REAL store (pure reads, zero writes)."""

import os
import pytest
from agentkern.contract.shapes import (
    check_history_ui,
    check_manifest,
    check_keys,
    LIST_SUMMARIES_ROW,
    LIST_SESSIONS_ROW,
    READ_TURNS_ROW,
)

SESSION = os.environ.get("AGENTKERN_CONTRACT_SESSION", "qt_session")


def _skip_if_empty(rows, what):
    if not rows:
        pytest.skip(f"{what}: no rows for session {SESSION!r} (fresh store)")


def test_history_ui_shape():
    from agentkern.store_compaction import history_ui

    rows = history_ui(SESSION)
    _skip_if_empty(rows, "history_ui")
    assert check_history_ui(rows) == []


def test_manifest_shape():
    from agentkern.store_cleanup import context_manifest

    rows = context_manifest(SESSION)
    _skip_if_empty(rows, "context_manifest")
    assert check_manifest(rows) == []


def test_list_summaries_shape():
    from agentkern.store_cleanup import list_summaries

    rows = list_summaries(SESSION)
    _skip_if_empty(rows, "list_summaries")
    v = []
    for i, r in enumerate(rows):
        v += check_keys(r, LIST_SUMMARIES_ROW, f"summary[{i}]")
    assert v == []


def test_list_sessions_shape():
    from agentkern.session_store import list_sessions

    rows = list_sessions()
    _skip_if_empty(rows, "list_sessions")
    v = []
    for i, r in enumerate(rows):
        v += check_keys(r, LIST_SESSIONS_ROW, f"session[{i}]")
    assert v == []


def test_read_turns_shape():
    from agentkern.store_compaction import history_ui
    from agentkern.store_files import read_turns

    rows = history_ui(SESSION)
    _skip_if_empty(rows, "history_ui (read_turns source)")
    tid = next((r["event_id"] for r in rows if r["kind"] == "turn"), None)
    if tid is None:
        pytest.skip("no turn rows")
    got = read_turns([tid], SESSION)
    assert len(got) == 1
    assert check_keys(got[0], READ_TURNS_ROW, "read_turns[0]") == []


def test_set_pinned_roundtrip():
    """772 regression net: no-match call returns 0, never raises (the
    session_id-column bug class)."""
    from agentkern.store_files import set_pinned

    assert set_pinned([999999999], SESSION) == 0
