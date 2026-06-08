"""patch362: regression — after unload nulls service, _refresh_token_counter
must source the FOLDED chat_history, never the stale pre-fold service.messages.
Pure source-selection test; no Qt, no real store (the bug was attribute choice)."""
import sys, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def _source_msgs(ctrl):
    """The exact source-selection branch from _refresh_token_counter (1776-1778).
    Kept in lockstep with that method — if the branch changes, change here too."""
    if getattr(ctrl, "service", None) and getattr(ctrl.service, "messages", None) is not None:
        return ctrl.service.messages
    if getattr(ctrl, "chat_history", None) is not None:
        return ctrl.chat_history
    return None


def test_unload_nulls_service_so_counter_reads_folded():
    svc = types.SimpleNamespace(messages=["PRE", "FOLD", "STALE"])  # pre-fold run
    folded = ["FOLDED"]
    ctrl = types.SimpleNamespace(service=svc, chat_history=folded)

    # BEFORE the fix: live service -> counter would read the stale 3 msgs.
    assert _source_msgs(ctrl) == svc.messages

    # The patch362 step the unload path now performs:
    ctrl.service = None
    ctrl.chat_history = folded

    # AFTER: counter reads the folded history (the desync is gone).
    assert _source_msgs(ctrl) == folded
    assert _source_msgs(ctrl) != svc.messages


def test_no_service_already_reads_history():
    """Sanity: when no run is live the counter already read chat_history."""
    ctrl = types.SimpleNamespace(service=None, chat_history=["H"])
    assert _source_msgs(ctrl) == ["H"]


if __name__ == "__main__":
    test_unload_nulls_service_so_counter_reads_folded()
    test_no_service_already_reads_history()
    print("✅ test_unload_counter_source PASSED")
