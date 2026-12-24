"""Fiyat tarihi kaynağın verdiği son işlem anından gelir (Europe/Istanbul); kaynak vermezse None."""
from datetime import datetime

from esham.freshness import TR_TZ
from esham.jobs.publish_stocks import price_day


def _epoch(y: int, m: int, d: int, hh: int, mm: int) -> int:
    return int(datetime(y, m, d, hh, mm, tzinfo=TR_TZ).timestamp())


def test_price_day_weekday_friday_and_before_holiday():
    assert price_day(_epoch(2026, 12, 24, 18, 9)) == "2026-12-24"
    assert price_day(_epoch(2026, 12, 25, 18, 9)) == "2026-12-25"  # cuma: hafta sonu çekilse de cuma
    assert price_day(_epoch(2026, 12, 31, 12, 39)) == "2026-12-31"  # tatil öncesi yarım gün


def test_price_day_uses_istanbul_calendar_day():
    assert price_day(_epoch(2026, 12, 24, 0, 30)) == "2026-12-24"


def test_price_day_unknown_is_none():
    for bad in (None, 0, -1, "2026-12-24", True):
        assert price_day(bad) is None
