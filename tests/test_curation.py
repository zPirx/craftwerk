"""Headless unit tests for the K6 curation resolver (no Qt, no DB)."""
from agentkern.curation import decision_for, needs_authorization


def test_defaults_match_s8_2():
    assert decision_for("save_finding") == "autonomous"
    assert decision_for("evict") == "confirm"
    assert decision_for("supersede") == "confirm"
    assert decision_for("delete") == "human-only"


def test_unlisted_kind_is_autonomous():
    # unregistered tools must be unaffected by the gate (behavior-preserving)
    assert decision_for("some_new_tool") == "confirm"  # 1113: 1084 fail-closed
    assert decision_for("") == "autonomous"
    assert decision_for(None) == "autonomous"


def test_override_from_matrix():
    opts = {"curation_matrix": {"save_finding": "confirm"}}
    assert decision_for("save_finding", opts) == "confirm"


def test_grant_relaxes_but_not_mechanism():
    assert decision_for("evict", {"autonomy_grant": True}) == "autonomous"
    assert decision_for("delete", {"autonomy_grant": True}) == "autonomous"
    # no grant -> stays gated
    assert decision_for("delete") == "human-only"


def test_delete_legacy_parity():
    # allow_agent_delete maps to the grant for delete ONLY (byte-identical gate)
    assert decision_for("delete", {"allow_agent_delete": True}) == "autonomous"
    # does not leak to other kinds
    assert decision_for("evict", {"allow_agent_delete": True}) == "confirm"


def test_needs_authorization():
    assert needs_authorization("delete") is True
    assert needs_authorization("save_finding") is False
