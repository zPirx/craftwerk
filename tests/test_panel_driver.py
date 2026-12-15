"""The headless driver builds the main window and runs one chat turn on a scripted model, offline, on a temporary store."""

from panel_driver import run_case

# The calls craftwerk makes on a fresh install, each refused by the driver: the tokenizer's vocabulary fetch and
# the status probe of the local model server. Any other address fails the test.
KNOWN_NETWORK = {
    "https://huggingface.co/Qwen/Qwen3.6-27B/resolve/main/tokenizer.json",
    "http://127.0.0.1:8080/v1/models",
}


def test_the_main_window_builds(tmp_path):
    result = run_case("build", tmp_path)
    assert result["built"]
    assert set(result["network_calls"]) <= KNOWN_NETWORK


def test_a_new_chat_keeps_the_old_one(tmp_path):
    r = run_case("new_chat", tmp_path)
    assert r["first"] == "qt_session" and r["second"].startswith("chat-") and r["emptied"] == 0
    assert r["by_session"][r["first"]] >= 2 and r["by_session"][r["second"]] >= 2
    assert [label for _sid, label in r["chats"]] == ["second chat question", "first chat question"]
    assert len(r["menu"]) == 2 and r["menu"][0].startswith("second chat question")
    assert "first chat question" in r["back"] and "second chat question" not in r["back"]
    assert r["reopened"] == r["first"]


def test_one_chat_turn_reaches_the_store(tmp_path):
    result = run_case("chat_turn", tmp_path)
    assert result["finished"]
    assert result["roles"] == ["user", "assistant"]
    assert set(result["network_calls"]) <= KNOWN_NETWORK


def test_quit_right_after_a_turn_exits_cleanly(tmp_path):
    result = run_case("quit_after_turn", tmp_path)
    assert result["finished"]
    assert set(result["network_calls"]) <= KNOWN_NETWORK


def test_the_compaction_limit_follows_n_ctx_and_reaches_the_engine(tmp_path):
    result = run_case("compaction_limit", tmp_path)
    assert result["unset"].startswith("default") and result["moved"] == "70% \u00b7 11.2k of 16.0k"
    assert result["relabelled"] == "70% \u00b7 22.9k of 32.8k"
    assert result["sent"] and result["pct"] == 70


def test_the_supersede_row_governs_apply_supersede(tmp_path):
    result = run_case("supersede_matrix", tmp_path)
    assert result["queued"] == 1 and "declined" in result["confirm"]
    assert result["suggest"].startswith("Confirmation required (suggest)") and result["queued_after"] == 0


def test_each_command_output_pages_back_separately(tmp_path):
    result = run_case("terminal_history", tmp_path)
    assert result["ring"] == [["echo one", "one", 0], ["echo two", "two", 0], ["echo three", "three", 0]]
    assert "three" in result["pages"][0] and "two" not in result["pages"][0]
    assert "START_EXECUTION" not in result["pages"][0]
    assert result["pages"][1].startswith("\u2039history 2/3\u203a $ echo two\ntwo")
    assert result["pages"][2].startswith("\u2039history 1/3\u203a $ echo one\none")
    assert result["live"].startswith("live")


def test_the_highlight_colour_restyles_the_window(tmp_path):
    result = run_case("highlight", tmp_path)
    assert result["window"] and result["library"] and result["swatch"] and result["reset"]
    assert result["stored"] == "#aa3311"


def test_a_fold_can_be_undone_from_its_bar(tmp_path):
    result = run_case("undo_compaction", tmp_path)
    assert "compaction" in result["before"]
    assert result["res"]["turns"] >= 2 and "compaction" not in result["after"]
    assert len(result["after"]) > len(result["before"])


def test_an_evicted_result_comes_back_from_its_badge(tmp_path):
    result = run_case("badge_restore", tmp_path)
    assert result["evicted"][0].startswith("[evicted big.py")
    assert result["missing"] == 0 and result["n"] == 1
    assert result["restored"] == ["FULL FILE BYTES"] and result["in_memory"] == ["FULL FILE BYTES"]


def test_the_ledger_prices_the_send_after_a_fold(tmp_path):
    result = run_case("ledger_fold", tmp_path)
    rows = result["rows"]
    assert len(rows) >= result["sent"] and all(r["total"] > 0 for r in rows)
    folded = [r for r in rows if "compaction" in r["causes"]]
    assert folded and folded[0]["processed"] > 0


def test_an_incognito_chat_leaves_no_store(tmp_path):
    result = run_case("incognito", tmp_path)
    assert result["title"].endswith("incognito") and result["finished"]
    assert result["turns"] >= 2 and result["held"] and result["gone"]
    assert result["project_stores"] == []


def test_a_fold_previews_on_hover_and_announces_its_jump(tmp_path):
    result = run_case("fold_preview", tmp_path)
    assert result["preview"].startswith("user: prompt 0")
    assert any("compactionJumpLine(3)" in c for c in result["calls"])
    assert result["saved"] is True


def test_a_long_chat_folds_in_the_window(tmp_path):
    result = run_case("fold_in_window", tmp_path)
    assert result["summaries"] >= 1
    roles = result["roles"]
    assert roles and all(not (a == b == "user") for a, b in zip(roles, roles[1:], strict=False)), roles
    assert all(c in KNOWN_NETWORK or c.startswith("http://127.0.0.1:") for c in result["network_calls"])
