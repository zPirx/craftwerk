"""Headless tests for the G2-2 detection core (446) - s16 template rule."""
from dev_center.core.secret_scan import redact, scan


def test_aws_key():
    t, n = redact("key = AKIAIOSFODNN7EXAMPLE done")
    assert n == 1 and "AKIA" not in t and "[REDACTED:" in t


def test_github_token():
    t, n = redact("ghp_" + "A1b2C3d4" * 5)
    assert n == 1 and "ghp_" not in t


def test_jwt():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJVadQssw5c"
    t, n = redact("Bearer " + jwt)
    assert n == 1 and jwt not in t


def test_pem_block():
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nABCD\n-----END RSA PRIVATE KEY-----"
    t, n = redact("before\n" + pem + "\nafter")
    assert n == 1 and "BEGIN RSA" not in t and "before" in t and "after" in t


def test_kv_assignment():
    t, n = redact('api_key = "Zx9Qw8Er7Ty6Ui5Op4As3Df2Gh1Jk0Lz"')
    assert n == 1 and "Zx9Qw8" not in t and "api_key" in t


def test_clean_text_untouched():
    src = "def load_ignore_patterns(project_root):\n    return sorted(set(p))"
    t, n = redact(src)
    assert n == 0 and t == src


def test_git_sha_not_redacted():
    sha = "db19d9e4e9a96a6582114aabbccddeeff0011223"
    t, n = redact("commit " + sha)
    assert sha in t


def test_hash_tag_stable():
    a, _ = redact("AKIAIOSFODNN7EXAMPLE")
    b, _ = redact("AKIAIOSFODNN7EXAMPLE")
    assert a == b and a.startswith("[REDACTED:")
