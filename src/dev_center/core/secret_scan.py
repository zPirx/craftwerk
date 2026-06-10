"""G2 secret detection core - PURE, no Qt, no store, no IO (s16 rule).

ONE algorithm, multiple consumers: the tool-boundary gate (446), the log tail
(446), protect-scan skill (G2-5). redact() replaces each hit with
[REDACTED:<sha1-8>] - the hash lets the user verify WHICH secret without
storing it. Never mutate stored rows here; callers transform at the boundary.
"""
import hashlib
import math
import re

# Known-format patterns (ordered; PEM first - it spans lines).
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
_PATTERNS = (
    _PEM,
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                       # AWS access key id
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,255}\b"),          # GitHub tokens
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,255}\b"),        # GitHub fine-grained
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),           # Slack
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),  # JWT
    re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password)\b['\"]?\s*[:=]\s*['\"]?([A-Za-z0-9_\-/+=]{16,})"),
)
# Entropy fallback: long mixed-charset tokens not caught above.
_CANDIDATE = re.compile(r"\b[A-Za-z0-9_\-/+=]{28,}\b")
ENTROPY_THRESHOLD = 4.2


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    freq = {}
    for c in s:
        freq[c] = freq.get(c, 0) + 1
    n = len(s)
    return -sum((v / n) * math.log2(v / n) for v in freq.values())


def _tag(secret: str) -> str:
    return "[REDACTED:%s]" % hashlib.sha1(secret.encode("utf-8", "replace")).hexdigest()[:8]


def _looks_random(tok: str) -> bool:
    # WHY: skip paths/hex SHAs of code provenance? No - a 40-hex git SHA has
    # entropy ~3.9 < threshold; pure-lowercase words score low. Mixed-case +
    # digits + length is the signal.
    if _entropy(tok) < ENTROPY_THRESHOLD:
        return False
    classes = sum((any(c.islower() for c in tok), any(c.isupper() for c in tok),
                   any(c.isdigit() for c in tok)))
    return classes >= 3


def scan(text: str):
    """Return list of (start, end, secret) spans, non-overlapping, sorted."""
    if not text:
        return []
    spans = []
    taken = []

    def free(a, b):
        return all(b <= s or a >= e for s, e in taken)

    for pat in _PATTERNS:
        for m in pat.finditer(text):
            g = m.group(1) if m.groups() else m.group(0)
            a = m.start(1) if m.groups() else m.start(0)
            b = m.end(1) if m.groups() else m.end(0)
            if free(a, b):
                spans.append((a, b, g))
                taken.append((a, b))
    for m in _CANDIDATE.finditer(text):
        if free(m.start(), m.end()) and _looks_random(m.group(0)):
            spans.append((m.start(), m.end(), m.group(0)))
            taken.append((m.start(), m.end()))
    return sorted(spans)


def redact(text: str):
    """Return (redacted_text, n_hits). Pure string transform."""
    spans = scan(text)
    if not spans:
        return text, 0
    out = []
    last = 0
    for a, b, secret in spans:
        out.append(text[last:a])
        out.append(_tag(secret))
        last = b
    out.append(text[last:])
    return "".join(out), len(spans)
