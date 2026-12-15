"""Reload brings back the newest read of a file only, never the older copies."""

from panel_driver import run_case


def test_reload_brings_back_the_newest_read_only(tmp_path):
    r = run_case("reload_newest", tmp_path)
    assert r["first"] == [2, 2, 1]
    assert r["second"] == [2, 2, 1]
