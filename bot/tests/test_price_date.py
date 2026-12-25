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


# ------------------------------------------------------------------ fiyat bandı (market-ticker.json) hisseleri
class _FakeTicker:
    """yfinance.Ticker yerine: ``fast_info`` + ``history_metadata`` (ağ yok)."""

    meta: object = None

    def __init__(self, symbol):
        self.fast_info = type("F", (), {"last_price": 340.0, "previous_close": 340.0, "three_month_average_volume": None})()

    @property
    def history_metadata(self):
        if isinstance(self.meta, Exception):
            raise self.meta
        return self.meta


def _move(monkeypatch, meta):
    import yfinance as yf

    from esham.sources.watchlist import fetch_stock_price

    monkeypatch.setattr(_FakeTicker, "meta", meta)
    monkeypatch.setattr(yf, "Ticker", _FakeTicker)
    return fetch_stock_price("THYAO.IS", "THYAO")


def test_watchlist_price_and_day_come_from_the_same_source_record(monkeypatch):
    m = _move(monkeypatch, {"regularMarketPrice": 336.6, "regularMarketTime": _epoch(2026, 12, 25, 17, 40)})
    assert (m.price, m.price_date) == (336.6, "2026-12-25")
    assert m.change_str == "-%1,00"


def test_watchlist_day_is_unknown_when_source_does_not_give_it(monkeypatch):
    t = _epoch(2026, 12, 25, 17, 40)
    for meta in (None, {}, {"regularMarketPrice": 336.6}, {"regularMarketTime": t}, {"regularMarketPrice": float("nan"), "regularMarketTime": t},
                 RuntimeError("meta yok")):
        m = _move(monkeypatch, meta)
        assert (m.price, m.price_date) == (340.0, None)  # fiyat durur, tarih uydurulmaz


def test_ticker_json_carries_price_date_for_stocks(monkeypatch, tmp_path):
    import json

    from esham.publishing import ticker_data
    from esham.sources import calendar as cal
    from esham.sources import turib
    from esham.sources.watchlist import StockMove

    class _Down:
        def __getattr__(self, name):
            raise RuntimeError("down")

    path = tmp_path / "market-ticker.json"
    monkeypatch.setattr(ticker_data, "TICKER_JSON", path)
    monkeypatch.setattr(ticker_data, "BistSource", _Down)
    monkeypatch.setattr(ticker_data, "GlobalMacroSource", _Down)
    monkeypatch.setattr(turib, "TuribSource", _Down)
    monkeypatch.setattr(cal.EconomicCalendarSource, "daily_events", lambda self, min_importance=0: [])
    monkeypatch.setattr(ticker_data, "WATCHLIST", [("THYAO.IS", "THYAO"), ("GARAN.IS", "GARAN")])
    days = {"THYAO": "2026-12-25", "GARAN": None}
    monkeypatch.setattr(ticker_data, "fetch_stock_price", lambda s, t: StockMove(s, t, 10.0, 1.0, price_date=days[t]))
    assert ticker_data.update_ticker_data() is True
    rows = json.loads(path.read_text(encoding="utf-8"))["tickers"]
    assert {r["label"]: r["price_date"] for r in rows} == days
