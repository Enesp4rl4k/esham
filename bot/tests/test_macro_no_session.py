"""Seans olmayan günde önceki kapanış kendisiyle kıyaslanıp ``%0,00`` günlük değişim diye yazılmaz (ağsız)."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from esham import pipeline
from esham.formatting import TR_TZ
from esham.publishing import ticker_data
from esham.sources import global_macro, tanker_freight
from esham.sources.global_macro import GlobalMacroSnapshot, GlobalMacroSource, MacroTicker
from esham.sources.news_detector import macro_move_size


def _ts(d: int, hh: int, mm: int = 0) -> int:
    return int(datetime(2026, 12, d, hh, mm, tzinfo=TR_TZ).timestamp())


def _fetch(monkeypatch, *, price, prev, at, bars, label="VIX", suffix=""):
    meta = {"regularMarketPrice": price, "chartPreviousClose": prev, "regularMarketTime": at}
    result = {"meta": meta, "timestamp": [t for t, _ in bars], "indicators": {"quote": [{"close": [c for _, c in bars]}]}}
    if not bars:  # Yahoo barsız yanıtta timestamp/close alanlarını hiç vermez
        result = {"meta": meta, "indicators": {"quote": [{}]}}
    resp = type("R", (), {"raise_for_status": lambda self: None, "json": lambda self: {"chart": {"result": [result]}}})()
    monkeypatch.setattr(global_macro, "retry_get", lambda *a, **k: resp)
    return GlobalMacroSource()._fetch_one("X", label, suffix)


@pytest.mark.parametrize("bars", [
    [],                                              # ALTIN / BRENT, 25 Aralık: hiç bar yok
    [(_ts(25, 11), None), (_ts(25, 12), None)],      # VIX, 25 Aralık: barların hepsi boş
    [(_ts(25, 11), 14.82)],                          # fiyat grafikteki ilk işlemden eski
])
def test_no_session_day_has_no_daily_change(monkeypatch, bars):
    t = _fetch(monkeypatch, price=14.82, prev=14.82, at=_ts(24, 21, 15), bars=bars)
    assert t.price == 14.82 and t.as_of.date().isoformat() == "2026-12-24"  # değer ve kendi tarihi durur
    assert t.change_pct is None and t.arrow == ""
    assert "0,00" not in t.change_str and "0,00" not in t.change_report
    assert macro_move_size(t) == 0.0


def test_real_session_keeps_its_change_even_when_zero(monkeypatch):
    t = _fetch(monkeypatch, price=14.82, prev=15.68, at=_ts(24, 21, 15), bars=[(_ts(24, 11), 15.7), (_ts(24, 21), 14.82)])
    assert t.change_str == "-%5,48"
    # ABD 10Y, 24 Aralık: seans vardı, iki kapanış gerçekten aynı → ölçülmüş sıfır
    t = _fetch(monkeypatch, price=5.028, prev=5.028, at=_ts(24, 22, 59), bars=[(_ts(24, 18, 30), 5.028)], label="ABD 10Y", suffix="%")
    assert t.change_str == "%0,00" and t.change_points == 0


def test_rate_without_session_has_no_basis_points(monkeypatch):
    t = _fetch(monkeypatch, price=5.028, prev=5.028, at=_ts(24, 22, 59), bars=[], label="ABD 10Y", suffix="%")
    assert t.change_points is None and t.change_report == "—"


def test_missing_previous_close_is_still_skipped(monkeypatch):
    assert _fetch(monkeypatch, price=14.82, prev=None, at=_ts(24, 21), bars=[(_ts(24, 21), 14.82)]) is None


def _snap():
    at = datetime(2026, 12, 24, 21, 0, tzinfo=TR_TZ)
    return GlobalMacroSnapshot([MacroTicker("ALTIN", 3646.7, None, "$", prev=3646.7, as_of=at),
                                MacroTicker("DAX", 26305.62, 1.41, prev=25939.9, as_of=at)])


def test_band_file_leaves_change_empty_and_carries_own_date(monkeypatch, tmp_path):
    from esham.sources import MarketSummary, turib
    from esham.sources import calendar as cal

    class _Down:
        def __getattr__(self, name):
            raise RuntimeError("down")

    at = datetime.now(TR_TZ)  # bant yazıcısı kendi saatini okur; tazelik eleme sınırının içinde kalsın
    snap = _snap()
    for t in snap.tickers:
        t.as_of = at
    bist = MarketSummary(index="XU100", price="11.073,51", change="-%0,19", volume="", as_of=at)
    path = tmp_path / "market-ticker.json"
    monkeypatch.setattr(ticker_data, "TICKER_JSON", path)
    monkeypatch.setattr(ticker_data, "BistSource", lambda: type("B", (), {"market_summary": lambda self: bist})())
    monkeypatch.setattr(ticker_data, "GlobalMacroSource", lambda: type("S", (), {"snapshot": lambda self: snap})())
    monkeypatch.setattr(turib, "TuribSource", _Down)
    monkeypatch.setattr(cal.EconomicCalendarSource, "daily_events", lambda self, min_importance=0: [])
    monkeypatch.setattr(ticker_data, "WATCHLIST", [])
    assert ticker_data.update_ticker_data() is True
    rows = {r["label"]: r for r in json.loads(path.read_text(encoding="utf-8"))["tickers"]}
    assert (rows["ALTIN"]["value"], rows["ALTIN"]["change"]) == ("$3.647", "")
    assert rows["DAX"]["change"] == "+%1,41"
    assert {r["price_date"] for r in rows.values()} == {at.date().isoformat()}


def test_brent_without_session_has_no_change_text(monkeypatch):
    snap = GlobalMacroSnapshot([MacroTicker("BRENT", 88.22, None, "$", as_of=datetime(2026, 12, 24, 21, 0, tzinfo=TR_TZ))])
    monkeypatch.setattr(GlobalMacroSource, "snapshot", lambda self: snap)
    d = tanker_freight.TankerFreightSource().fetch_snapshot().to_dict()
    assert d["date"] == "2026-12-24"
    assert (d["oilBenchmarks"]["brent"]["changePct"], d["oilBenchmarks"]["brent"]["changeStr"]) == (None, "")


def test_summary_and_global_report_do_not_claim_unknown_changes(monkeypatch):
    assert _snap().summary_line() == "Önceki kapanışa göre: DAX +%1,41"
    only_unknown = GlobalMacroSnapshot(_snap().tickers[:1])
    seen = {}
    monkeypatch.setattr(pipeline.GlobalMacroSource, "snapshot", lambda self: only_unknown)
    monkeypatch.setattr(pipeline, "_now", lambda: datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    monkeypatch.setattr("esham.ai.analyzer.MarketAIAnalyzer.generate_global_report", lambda self, table: ("", ""))

    def _card(spec):
        seen["headline"] = spec.headline
        return None

    monkeypatch.setattr(pipeline, "_render_card", _card)
    monkeypatch.setattr(pipeline, "ContentStore", lambda: type("C", (), {"publish": lambda self, d: seen.update(body=d.body)})())
    assert pipeline.run_global_report(publish_social=False) is None
    assert "değişim yok" not in seen["headline"] and "0,00" not in seen["body"]
