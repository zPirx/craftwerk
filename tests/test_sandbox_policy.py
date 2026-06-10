"""Headless tests for the G1/G2 policy layer (pure module, no Qt)."""
from pathlib import Path
from dev_center.core import sandbox_policy as sp


def test_check_write_policy_bearing(tmp_path):
    d = sp.check_write(str(tmp_path / ".dev_center/ignore"), str(tmp_path))
    assert not d.allowed and d.rule == "policy-bearing"
    d = sp.check_write(str(tmp_path / "anywhere/SKILL.md"), str(tmp_path))
    assert not d.allowed and d.rule == "policy-bearing"


def test_check_write_jail(tmp_path):
    assert sp.check_write(str(tmp_path / "test_agent/x.py"), str(tmp_path))
    d = sp.check_write(str(tmp_path / "src/x.py"), str(tmp_path))
    assert not d.allowed and d.rule == "default-deny"
    d = sp.check_write("/etc/passwd", str(tmp_path))
    assert not d.allowed


def test_check_bash_deny():
    assert not sp.check_bash("rm -rf /tmp/x")
    assert not sp.check_bash("git reset --hard HEAD~1")
    assert not sp.check_bash("sed -i s/a/b/ .dev_center/agent.json")
    assert sp.check_bash("ls -la && grep -rn foo src")


def test_check_read_defaults_and_depth(tmp_path):
    pats = sp.DEFAULT_IGNORE_PATTERNS
    d = sp.check_read(str(tmp_path / ".env"), str(tmp_path), patterns=pats)
    assert not d.allowed and d.rule == "ignore-deny"
    assert not sp.check_read(str(tmp_path / "a/b/server.pem"), str(tmp_path), patterns=pats)
    assert not sp.check_read(str(tmp_path / "secrets/k.txt"), str(tmp_path), patterns=pats)
    assert sp.check_read(str(tmp_path / "src/main.py"), str(tmp_path), patterns=pats)


def test_loader_comments_and_no_negation(tmp_path):
    dc = tmp_path / ".dev_center"
    dc.mkdir()
    (dc / "ignore").write_text("# comment\n*.key\n!unblock.key\n\nsecrets/\n")
    pats = sp.load_ignore_patterns(str(tmp_path))
    assert pats == ("*.key", "secrets")          # negation line DROPPED, not honored
    assert not sp.check_read(str(tmp_path / "unblock.key"), str(tmp_path), patterns=pats)


def test_check_read_empty_list_allows(tmp_path):
    assert sp.check_read(str(tmp_path / ".env"), str(tmp_path), patterns=())
