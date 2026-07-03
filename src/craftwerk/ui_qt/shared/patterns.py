"""Glob/regex pattern matching for file selection.

Extracted from shared.py in patch 13a. Self-contained: no Qt, no
singletons. _compile_pattern is LRU-cached (added in 13a) so repeated
preset resolution reuses compiled patterns.
"""

import re
from functools import lru_cache

@lru_cache(maxsize=1024)
def _compile_pattern(pattern: str):
    if pattern.startswith("re:"):
        try:
            return (re.compile(pattern[3:]), True)
        except re.error:
            return (None, False)

    i = 0
    out = []
    n = len(pattern)
    while i < n:
        c = pattern[i]
        if c == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                j = i + 2
                if j < n and pattern[j] == "/":
                    out.append(r'(?:.*/)?')
                    i = j + 1
                else:
                    out.append(r'.*')
                    i = j
            else:
                out.append(r'[^/]*')
                i += 1
        elif c == "?":
            out.append(r'[^/]')
            i += 1
        elif c == ".":
            out.append(r'\.')
            i += 1
        elif c in r'^$+(){}|\\':
            out.append(re.escape(c))
            i += 1
        elif c == "[":
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out.append(r'\[')
                i += 1
            else:
                cls = pattern[i:j+1]
                if cls.startswith("[!"):
                    cls = "[^" + cls[2:]
                out.append(cls)
                i = j + 1
        else:
            out.append(c)
            i += 1

    return (re.compile(r'\A' + "".join(out) + r'\Z'), False)


def _match_glob_or_regex(filepath: str, pattern: str) -> bool:
    rx, is_search = _compile_pattern(pattern)
    if rx is None:
        return False
    if is_search:
        return bool(rx.search(filepath))
    return bool(rx.match(filepath))
