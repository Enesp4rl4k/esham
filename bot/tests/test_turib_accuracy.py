"""Tarım-emtia doğruluk: veri tarihleri, veriyi aşmayan cümleler, tek başına XGIDA (ağ yok)."""
from datetime import date, datetime

import pytest

from esham.publishing import turib_data
from esham.sources import agri_bist, global_macro, portwatch, tanker_freight
from esham.sources.storage_backtest import StorageStrategyBacktester, en_cok_gecen_vade
from esham.sources.tmo import TmoSource
from esham.sources.turib import TuribSnapshot, TuribSource

BANNED = ("tercih", "avantaj", "talebi", "çıpa", "dengede", "riskli", "karlılık", "kârlılık")


def _series(self, group):
    rows = [("2025-07-01", 10.0), ("2025-10-01", 11.0), ("2026-01-02", 12.0), ("2026-01-06", 12.0)]
    return [{"date": d, "avg": p, "close": p} for d, p in rows]


def _boom(*_a, **_k):
    raise RuntimeError("kaynak yok")


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(turib_data, "_today", lambda: date(2026, 1, 8))
    monkeypatch.setattr(TuribSource, "snapshot", lambda self: TuribSnapshot(date="2026-01-08"))
    monkeypatch.setattr(TuribSource, "fetch_product_series", _series)
    for name in ("TmoSource", "RealReturnsCalculator", "RegionalArbitrageScanner", "AgriBistAnalyzer",
                 "StorageStrategyBacktester"):
        monkeypatch.setattr(turib_data, name, _boom)
    monkeypatch.setattr(tanker_freight, "TankerFreightSource", _boom)
    monkeypatch.setattr(portwatch, "PortWatchSource", _boom)
    return monkeypatch


@pytest.mark.parametrize("price,phrase", [(18.04, "%9,3 üzerinde"), (15.0, "%9,1 altında"), (16.5, "ile aynı")])
def test_tmo_sentence_states_only_the_measured_gap(price, phrase):
    text = TmoSource().compare("BUĞDAY EKMEKLİK", manuel_fiyat=price).piyasa_yorumu
    assert phrase in text and "veri tarihi" in text
    assert not any(w in text.lower() for w in BANNED)


def test_storage_date_is_last_series_day_and_text_is_not_advice(offline):
    offline.setattr(turib_data, "StorageStrategyBacktester", StorageStrategyBacktester)
    bt = turib_data.generate_turib_market_data()["storageBacktest"]
    assert bt["asOf"] == "2026-01-06"
    assert not any(w in (bt["strategicAdvice"] + bt["bestStrategy"]).lower() for w in BANNED)


def test_most_frequent_term_is_the_one_with_most_wins():
    assert en_cok_gecen_vade(6, 4, 1, 5).startswith("9 Ay")
    assert en_cok_gecen_vade(6, 3, 3, 3).startswith("Hiçbir vade")


def test_carried_old_sentences_are_rewritten_from_their_numbers(offline):
    offline.setattr(turib_data, "TmoSource", lambda: type("T", (), {"compare": _boom})())
    previous = {
        "date": "2026-01-07",
        "tmoComparison": [{"commodity": "BUĞDAY EKMEKLİK", "asOf": "2026-01-07", "year": 2026, "tmoVerified": True,
                           "tmoSource": "https://example.test", "turibFreePrice": 18.04, "tmoPurchasePrice": 16.5,
                           "commentary": "üretici satmayı tercih ediyor"}],
        "storageBacktest": {"asOf": "2026-01-07", "testedSeasonsCount": 6, "annualInterestPct": 50.0,
                            "winRate3mPct": 16.7, "winRate6mPct": 16.7, "winRate9mPct": 16.7,
                            "avgNetReturn6mPct": -20.83, "bestStrategy": "depolama riskli",
                            "strategicAdvice": "en yüksek kârlılık",
                            "seasons": [{"strategies": [
                                {"termMonths": t, "netReturnPct": 5.0 if i == 0 else -5.0, "beatSpot": i == 0}
                                for t in (3, 6, 9)]} for i in range(6)]},
    }
    data = turib_data.generate_turib_market_data(previous=previous)
    assert "%9,3 üzerinde; veri tarihi 2026-01-07" in data["tmoComparison"][0]["commentary"]
    assert "3 ay: 6 sezonun 1'inde geçti; 6 ay: 6 sezonun 1'inde geçti; 9 ay: 6 sezonun 1'inde geçti" in data["storageBacktest"]["strategicAdvice"]
    assert data["storageBacktest"]["bestStrategy"].startswith("Hiçbir vade")


class _Xgida:
    price, change, as_of = "12.345,00", "+%1,00", datetime(2026, 1, 7, 18, 10)

    def __init__(self, symbol="x"):
        self.symbol = symbol

    def market_summary(self):
        return self if self.symbol == "XGIDA.IS" else None


def test_real_xgida_is_published_alone_with_its_own_date(offline):
    offline.setattr(turib_data, "AgriBistAnalyzer", agri_bist.AgriBistAnalyzer)
    offline.setattr(agri_bist, "BistSource", _Xgida)
    data = turib_data.generate_turib_market_data()
    assert data["agriBist"] == {"date": "2026-01-07", "xgidaAsOf": "2026-01-07", "xgidaPrice": "12.345,00",
                                "xgidaChange": "+%1,00", "companies": []}
    assert data["sections"]["agriBist"]["asOf"] == "2026-01-07"
    carried = {"date": "2026-01-06", "agriBist": {"date": "2026-01-06", "companies": [{"ticker": "ULUUN"}]}}
    assert turib_data.generate_turib_market_data(previous=carried)["agriBist"]["companies"]


def _brent(monkeypatch, as_of):
    ticker = global_macro.MacroTicker("BRENT", 80.0, 1.0, "$", as_of=as_of)
    monkeypatch.setattr(global_macro.GlobalMacroSource, "snapshot",
                        lambda self: global_macro.GlobalMacroSnapshot(tickers=[ticker]))
    return tanker_freight.TankerFreightSource().fetch_snapshot()


def test_brent_date_is_the_quote_day(monkeypatch):
    assert _brent(monkeypatch, datetime(2026, 1, 2, 23, 0)).date == "2026-01-02"
    assert _brent(monkeypatch, None) is None
