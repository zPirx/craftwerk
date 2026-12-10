"""The headless driver builds the main window and runs one chat turn on a scripted model, offline, on a temporary store."""
from panel_driver import run_case

# The calls craftwerk makes on a fresh install, each refused by the driver: the tokenizer's vocabulary fetch and
# the status probe of the local model server. Any other address fails the test.
KNOWN_NETWORK = {"https://huggingface.co/Qwen/Qwen3.6-27B/resolve/main/tokenizer.json", "http://127.0.0.1:8080/v1/models"}


def test_the_main_window_builds(tmp_path):
    result = run_case("build", tmp_path)
    assert result["built"]
    assert set(result["network_calls"]) <= KNOWN_NETWORK


def test_one_chat_turn_reaches_the_store(tmp_path):
    result = run_case("chat_turn", tmp_path)
    assert result["finished"]
    assert result["roles"] == ["user", "assistant"]
    assert set(result["network_calls"]) <= KNOWN_NETWORK


def test_quit_right_after_a_turn_exits_cleanly(tmp_path):
    result = run_case("quit_after_turn", tmp_path)
    assert result["finished"]
    assert set(result["network_calls"]) <= KNOWN_NETWORK


def test_a_long_chat_folds_in_the_window(tmp_path):
    result = run_case("fold_in_window", tmp_path)
    assert result["summaries"] >= 1
    roles = result["roles"]
    assert roles and all(not (a == b == "user") for a, b in zip(roles, roles[1:])), roles
    assert all(c in KNOWN_NETWORK or c.startswith("http://127.0.0.1:") for c in result["network_calls"])
