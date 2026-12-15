"""The benchmark's fills never repeat a text, so neither a page cache nor a draft head reads them faster than a chat."""

from craftwerk import bench


def test_the_filler_takes_distinct_text_until_it_has_enough(monkeypatch):
    sent = []

    def http(port, path, body=None, timeout=0):
        sent.append(body["content"])
        return {"tokens": list(range(len(sent) * 10**6, len(sent) * 10**6 + len(body["content"]) // 4))}

    monkeypatch.setattr(bench, "_http", http)
    toks = bench._filler(8091, 120_000)
    assert len(toks) >= 120_000 and len(set(toks)) == len(toks)
    texts = "".join(sent)
    first = next(t for t in (f.read_text(encoding="utf-8") for f in bench._sources()) if len(t) > 500)
    assert texts.lstrip().startswith(first) and texts.count(first) == 1  # each file once, in a fixed order
