"""Panels over the store follow the controller's spine_changed signal, not only their refresh button."""

from panel_driver import run_case


def test_snapshots_follow_a_snapshot_and_a_chat_switch(tmp_path):
    r = run_case("spine_refresh", tmp_path)
    assert {k: r[k] for k in ("after_create", "after_switch", "hidden", "shown")} == {
        "after_create": 1,
        "after_switch": 0,
        "hidden": 0,
        "shown": 1,
    }
