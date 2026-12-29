"""TÜRİB: geride kalan endeks adıyla söylenir; Türkçe harfli ürün adları eşleşir (ağsız)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from esham import freshness
from esham.mcp import server as mcp_server
from esham.publishing import ticker_data
from esham.sources import turib as turib_mod
from esham.sources.turib import VARSAYILAN_URUNLER, TuribProductPrice, TuribSnapshot, TuribSource, urun_adi

NOW = datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)


# ---- data-status: hangi satır geride ---------------------------------------------------------------

def _detail(tmp_path, section, rows):
    data = {"updatedAt": NOW.isoformat(), section: rows}
    (tmp_path / "turib-market.json").write_text(json.dumps(data), encoding="utf-8")
    return {s.id: s for s in freshness.evaluate_sections(NOW, tmp_path, tmp_path)}[f"turib:{section}"]


def test_status_names_the_lagging_index(tmp_path):
    row = _detail(tmp_path, "indices", [{"code": "TRBHUB", "asOf": "2026-12-28"}, {"code": "TRBARP", "asOf": "2026-12-15"}])
    assert (row.status, row.as_of) == ("stale", "2026-12-15")
    assert row.detail == "veri 14 gün önceki; sınır 4 gün; en eski: TRBARP 2026-12-15"


def test_status_lists_every_row_sharing_the_oldest_date(tmp_path):
    rows = [{"name": "A", "asOf": "2026-12-25"}, {"name": "B", "asOf": "2026-12-28"}, {"name": "C", "asOf": "2026-12-25"}]
    assert _detail(tmp_path, "spotCommodities", rows).detail.endswith("; en eski: A, C 2026-12-25")


def test_status_adds_no_name_when_all_rows_share_a_date(tmp_path):
    rows = [{"code": "TRBHUB", "asOf": "2026-12-28"}, {"code": "TRBARP", "asOf": "2026-12-28"}]
    assert "en eski" not in _detail(tmp_path, "indices", rows).detail


# ---- kaynağın gerçek yanıtı (TRBARP, 29 Aralık 2026'da çekildi; son üç satır) ------------------------

TRBARP_RESPONSE = "\ufeff" + json.dumps([
    [1796774400000, 7986.1427, 7986.1427, 7986.1427, 7986.1427, 0, 2408240],
    [1796860800000, 7985.254, 8094.7678, 7929.1119, 7929.1119, 0, 2620660],
    [1797292800000, 7383.3725, 7383.3725, 7383.3725, 7383.3725, 0, 2270200],
])


def test_barley_index_keeps_the_day_the_source_last_published(monkeypatch):
    resp = type("R", (), {"content": TRBARP_RESPONSE.encode("utf-8"), "raise_for_status": lambda self: None})()
    monkeypatch.setattr(turib_mod, "retry_get", lambda url, **k: resp)
    got = TuribSource().fetch_latest_index("TRBARP")
    assert (got.date, got.price, got.change_pct) == ("2026-12-15", 7383.37, -6.88)


# ---- piyasa bandı ----------------------------------------------------------------------------------

def _price(name, avg, change, day):
    return TuribProductPrice(name, avg, avg, change, 1000.0, 1000.0, avg, avg, day)


def _band(monkeypatch, tmp_path, products):
    def down(*_a, **_k):
        raise RuntimeError("kaynak yok")

    path = tmp_path / "market-ticker.json"
    monkeypatch.setattr(ticker_data, "TICKER_JSON", path)
    monkeypatch.setattr(ticker_data, "BistSource", down)
    monkeypatch.setattr(ticker_data, "GlobalMacroSource", down)
    monkeypatch.setattr(ticker_data, "WATCHLIST", [])
    monkeypatch.setattr(TuribSource, "snapshot", lambda self: TuribSnapshot(date="", products=products))
    monkeypatch.setattr("esham.sources.calendar.EconomicCalendarSource.daily_events", lambda self, min_importance=0: [])
    assert ticker_data.update_ticker_data() is True
    return json.loads(path.read_text(encoding="utf-8"))["tickers"]


def test_band_shows_bread_wheat_with_its_own_date(monkeypatch, tmp_path):
    rows = _band(monkeypatch, tmp_path, [_price("BUĞDAY EKMEKLİK", 17.98, -0.28, "2026-12-28"),
                                         _price("BUĞDAY MAKARNALIK", 17.77, -1.46, "2026-12-25")])
    assert rows == [{"label": "ELÜS BUĞDAY", "value": "17,98 ₺/kg", "change": "-0,28%", "up": False,
                     "price_date": "2026-12-28"}]


def test_band_leaves_unknown_bread_wheat_date_and_change_empty(monkeypatch, tmp_path):
    row = _band(monkeypatch, tmp_path, [_price("BUĞDAY EKMEKLİK", 17.98, None, "")])[0]
    assert (row["change"], row["price_date"]) == ("", None)


# ---- MCP: kullanıcının yazdığı ürün adı --------------------------------------------------------------

@pytest.mark.parametrize("typed, expected", [
    ("buğday ekmeklik", "BUĞDAY EKMEKLİK"), ("BUGDAY EKMEKLIK", "BUĞDAY EKMEKLİK"), ("Buğday Makarnalık", "BUĞDAY MAKARNALIK"),
    ("mısır", "MISIR"), ("misir", "MISIR"), ("arpa yerli arpa", "ARPA YERLİ ARPA"), *((u, u) for u in VARSAYILAN_URUNLER),
])
def test_typed_product_name_becomes_the_source_spelling(monkeypatch, typed, expected):
    assert urun_adi(typed) == expected
    asked = []
    monkeypatch.setattr(TuribSource, "fetch_product_series", lambda self, name: asked.append(name) or [])
    mcp_server.turib_emtia_fiyati(typed)
    mcp_server.turib_fiyat_gecmisi(typed)
    assert asked == [expected, expected]
