"""1084: gate fail-closed contract (pure layer)."""
from agentkern.curation import decision_for, DEFAULTS


def test_unknown_declared_kind_is_confirm():
    assert decision_for("kind_nobody_registered", {}) == "confirm"


def test_proc_stdin_default_confirm():
    assert DEFAULTS.get("proc_stdin") == "confirm"
    assert decision_for("proc_stdin", {}) == "confirm"


def test_undeclared_tool_stays_autonomous():
    assert decision_for(None, {}) == "autonomous"
    assert decision_for("", {}) == "autonomous"


def test_grant_relaxes_confirm():
    assert decision_for("proc_stdin", {"autonomy_grant": True}) == "autonomous"


def test_matrix_override_wins():
    assert decision_for("proc_stdin", {"curation_matrix": {"proc_stdin": "human-only"}}) == "human-only"
