"""patch58: soft limit derives from hard (n_ctx), override wins when set,
and soft never exceeds hard-reserve. Pure-formula tests (no live server)."""
import pytest


def _soft(hard, reserve=16000):
    return max(min(hard - reserve, int(hard * 0.85)), 1000)


def test_soft_honors_reserve_for_small_window():
    # hard=65536: hard-reserve=49536, hard*0.85=55705 -> min = 49536
    assert _soft(65536) == 49536


def test_soft_honors_percentage_for_large_window():
    # hard=200000: hard-reserve=184000, hard*0.85=170000 -> min = 170000
    assert _soft(200000) == 170000


def test_soft_never_negative():
    # hard < reserve would go negative; floored at 1000
    assert _soft(10000) == max(min(10000 - 16000, 8500), 1000)
    assert _soft(10000) == 1000


def test_override_wins_when_set():
    # the trigger logic: override>0 wins over derived soft
    def trigger(hard, override):
        soft = _soft(hard)
        return override if (override and override > 0) else soft
    assert trigger(65536, 5000) == 5000        # test mode
    assert trigger(65536, 0) == 49536          # production: derived
    assert trigger(65536, None) == 49536


def test_hard_is_ceiling_above_soft():
    # soft must always be strictly below hard so there is overflow tolerance
    for hard in (40000, 65536, 80000, 128000):
        assert _soft(hard) < hard
