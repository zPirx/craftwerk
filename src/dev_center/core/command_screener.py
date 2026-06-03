import re
from dataclasses import dataclass
from typing import Literal

@dataclass
class ScreenResult:
    verdict: Literal["allow", "ask", "deny"]
    reason: str = ""
    pattern: str = ""

DEFAULT_DENY = [
    (r"\brm\s+-rf\s+(/|~|\$HOME)(\s|$)", "rm -rf on home/root"),
    (r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;", "fork bomb"),
    (r"\bdd\s+.*\bof=/dev/(sd[a-z]|nvme)", "raw disk write"),
    (r"\bmkfs\.", "filesystem format"),
    (r">\s*/dev/(sd[a-z]|nvme)", "redirect to raw disk"),
    (r"\bchmod\s+-R\s+777\s+/", "world-writable root"),
]

DEFAULT_ASK = [
    (r"\bsudo\b", "sudo invocation"),
    (r"\bcurl\b.*\bhttp", "outbound HTTP"),
    (r"\bwget\b", "outbound download"),
    (r"\bnpm\s+install\b", "npm install (network)"),
    (r"\bpip\s+install\b", "pip install (network)"),
    (r"\bgit\s+push\b", "git push"),
    (r"\bgit\s+reset\s+--hard\b", "destructive git reset"),
    (r"\brm\s+-rf\s+\S+", "rm -rf any path"),
]

def screen(command: str, extra_deny: list = None, extra_ask: list = None) -> ScreenResult:
    deny = DEFAULT_DENY + (extra_deny or [])
    ask = DEFAULT_ASK + (extra_ask or [])

    for pattern, reason in deny:
        if re.search(pattern, command):
            return ScreenResult(verdict="deny", reason=reason, pattern=pattern)

    for pattern, reason in ask:
        if re.search(pattern, command):
            return ScreenResult(verdict="ask", reason=reason, pattern=pattern)

    return ScreenResult(verdict="allow")
