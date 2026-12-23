"""Veri yokken yorum/sonuç yazılmaz: bölgesel depo taraması ve Agri-BIST (ağ yok)."""
from datetime import date

import pytest

from esham.publishing import turib_data
from esham.sources import agri_bist, portwatch, tanker_freight
from esham.sources.turib import TuribProductPrice, TuribSnapshot, TuribSource

GOOD = {
    "date": "2026-01-07",
    "regionalArbitrage": {"date": "2026-01-05", "totalScannedTrades": 9, "evaluation": "x", "opportunities": [{"a": 1}]},
    "agriBist": {"date": "2026-01-06", "xgidaPrice": "1,0", "companies": [{"ticker": "ULUUN"}]},
}
EMPTY = {
    "date": "2026-01-07",
    "regionalArbitrage": {"date": "2026-01-07", "totalScannedTrades": 0, "evaluation": "dengede", "opportunities": []},
    "agriBist": {"date": "2026-01-07", "xgidaPrice": "1,0", "macroTakeaway": "x", "companies": []},
}


def _boom(*_a, **_k):
    raise RuntimeError("kaynak yok")


def _trade(lidas: str, price: str) -> dict:
    cols = ["1", "TR", "BUĞDAY", "", "", "", price, price, "1", "1.000", "", lidas, lidas + " ili", ""]
    return {"raw_cols": cols}


@pytest.fixture
def offline(monkeypatch):
    """TÜRİB taklit (bülten `trades`, ürün yok); diğer kaynaklar kapalı."""
    monkeypatch.setattr(turib_data, "_today", lambda: date(2026, 1, 8))
    trades: list[dict] = []
    monkeypatch.setattr(TuribSource, "fetch_bulletin_table", lambda self, d: list(trades))
    monkeypatch.setattr(TuribSource, "snapshot", lambda self: TuribSnapshot(date="2026-01-08"))

    class _Bist:
        def __init__(self, symbol="x"):
            pass

        def market_summary(self):
            return None

    monkeypatch.setattr(agri_bist, "BistSource", _Bist)
    for name in ("TmoSource", "RealReturnsCalculator", "StorageStrategyBacktester"):
        monkeypatch.setattr(turib_data, name, _boom)
    monkeypatch.setattr(tanker_freight, "TankerFreightSource", _boom)
    monkeypatch.setattr(portwatch, "PortWatchSource", _boom)
    return trades


@pytest.mark.parametrize("trades", [[], [_trade("A", "10,00")]])
@pytest.mark.parametrize("previous", [None, EMPTY])
def test_no_section_and_no_verdict_without_comparable_data(offline, trades, previous):
    offline.extend(trades)
    data = turib_data.generate_turib_market_data(previous=previous)
    assert data["regionalArbitrage"] == {} and data["agriBist"] == {}
    assert data["sections"]["regionalArbitrage"]["status"] == "missing"
    assert data["sections"]["agriBist"]["status"] == "missing"


def test_last_good_sections_are_carried_with_their_own_date(offline):
    data = turib_data.generate_turib_market_data(previous=GOOD)
    for key, day in (("regionalArbitrage", "2026-01-05"), ("agriBist", "2026-01-06")):
        assert data[key]["asOf"] == day and data[key]["stale"] is True


def test_scanner_says_missing_instead_of_balanced(offline):
    rep = turib_data.RegionalArbitrageScanner().scan()
    assert rep.genel_degerlendirme.startswith("Veri yok") and "dengede" not in rep.genel_degerlendirme
    offline.extend([_trade("A", "10,00"), _trade("B", "10,10")])
    text = turib_data.RegionalArbitrageScanner().scan().genel_degerlendirme  # veri varken sonuç yazılır
    assert "2 farklı lisanslı depoda" in text and "bulunmadı" in text and "dengede" not in text


def test_agri_takeaway_and_date_follow_the_data(offline):
    rep = agri_bist.AgriBistAnalyzer().analyze()
    assert "seviyesinde" not in rep.macro_takeaway and rep.date == ""
    product = TuribProductPrice("MISIR", 10.0, 10.0, 0.0, 1.0, 1.0, 10.0, 10.0, "2026-01-05")
    rep = agri_bist.AgriBistAnalyzer().analyze(TuribSnapshot(date="2026-01-08", products=[product]))
    assert rep.date == "2026-01-05"
