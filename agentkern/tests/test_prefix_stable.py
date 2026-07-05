"""793: ## CONTEXT head byte-stability guard (587/792 class).
Two turns with DIFFERENT whale/stale/token counts must produce the SAME
## CONTEXT head bytes (quantized buckets), or the KV prefix cache dies."""
import re


def _ctx_line(used, window, pct, whales, stale):
    """Mirror the ai_client 794 injection quantization EXACTLY."""
    _uq = (int(used) // 2000) * 2
    _pq = f" (~{int(pct // 5) * 5}%)" if pct is not None else ""
    _wk = f"{int(window) // 1000}k"
    _whq = (int(whales) // 3) * 3
    _stq = (int(stale) // 3) * 3
    return (f"## CONTEXT\n~{_uq}k/{_wk} tok{_pq} | "
            f"~{_whq}+ results >4k, ~{_stq}+ stale.")


def test_head_stable_within_buckets():
    # same bucket -> identical bytes
    a = _ctx_line(20100, 96000, 21, 1, 2)
    b = _ctx_line(20900, 96000, 24, 2, 1)   # all within their buckets
    assert a == b, f"head drifted within bucket:\n{a}\n{b}"


def test_head_moves_only_across_buckets():
    a = _ctx_line(20000, 96000, 20, 0, 0)
    b = _ctx_line(26000, 96000, 40, 6, 6)   # crossed buckets -> allowed to differ
    assert a != b, "expected bucket crossing to change the head"


def test_no_raw_perturn_field_in_source():
    # STATIC guard: the injection line must not emit a RAW whale/stale count.
    import agentkern.ai_client as m, inspect
    src = inspect.getsource(m)
    ctx = src[src.index("## CONTEXT"):src.index("## CONTEXT") + 400]
    assert "_st['whales_gt4k']} results" not in ctx, "raw whale count in head"
    assert "_st['stale_candidates']} stale" not in ctx, "raw stale count in head"
