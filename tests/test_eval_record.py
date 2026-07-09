"""Headless tests for the E1 eval record schema (pure module, no Qt, no store)."""
from agentkern.harness.eval.record import (make_record, validate_record,
                                           config_hash, METRIC_KEYS)


def _good():
    return make_record(
        scenario_id="split_pair_snap", suite="curation", tier="S",
        model="qwen3.6-27B", config_hash=config_hash({"name": "q"}, {"preset": "Safe"}),
        arm="full", k_index=0, passed=True,
        asserts=[{"name": "cut_invariant", "pass": True, "detail": ""}])


def test_good_record_validates_empty():
    assert validate_record(_good()) == []


def test_metrics_defaults_complete():
    r = _good()
    assert all(k in r["metrics"] for k in METRIC_KEYS)


def test_mutilated_records_name_errors():
    r = _good(); del r["arm"]
    assert any("missing field: arm" in e for e in validate_record(r))
    r = _good(); r["arm"] = "half"
    assert any("arm not in" in e for e in validate_record(r))
    r = _good(); r["pass"] = "yes"
    assert any("pass not bool" in e for e in validate_record(r))
    r = _good(); r["asserts"] = [{"name": "x"}]
    assert any("missing name/pass" in e for e in validate_record(r))


def test_vacuous_pass_caught():
    r = _good()
    r["asserts"] = [{"name": "x", "pass": False, "detail": "boom"}]
    assert any("684" in e for e in validate_record(r))


def test_config_hash_stable_and_sensitive():
    a = config_hash({"name": "q"}, {"preset": "Safe"})
    b = config_hash({"name": "q"}, {"preset": "Safe"})
    c = config_hash({"name": "q"}, {"preset": "Autonomous"})
    assert a == b and a != c and len(a) == 16


def test_not_a_dict():
    assert validate_record("nope") == ["record is not a dict"]
