"""Önceki fiyat ya da kaynak satırı yokken değişim/oran 0 diye yazılmaz (ağsız)."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from esham import pipeline
from esham.ai import fear_greed
from esham.ai.analyzer import MarketAIAnalyzer
from esham.formatting import TR_TZ
from esham.jobs import publish_fear_greed, publish_heatmap
from esham.mcp import server as mcp_server
from esham.publishing import pdf_report, ticker_data, turib_data
from esham.sources import MarketSnapshot, MarketSummary, agri_bist, crypto, heatmap, peer, portwatch, tanker_freight, viop
from esham.sources.global_macro import GlobalMacroSnapshot, MacroTicker
from esham.sources.news_detector import NewsDetector
from esham.sources.regional_arbitrage import RegionalArbitrageScanner
from esham.sources.sector import SectorMove
from esham.sources.turib import TuribSource


def _boom(*_a, **_k):
    raise RuntimeError("kaynak yok")


# ---- 1) TÜRİB: tek mum -----------------------------------------------------------------------------

def _candle(day, price):
    return {"date": day, "open": price, "high": price, "low": price, "close": price, "avg": price,
            "volume": 1000.0, "volume_kg": 1000.0}


@pytest.fixture
def turib(monkeypatch):
    """Endeks ve ürün serileri `candles` listesinden gelir; diğer kaynaklar kapalı."""
    candles = [_candle("2026-12-24", 12.0)]
    monkeypatch.setattr(TuribSource, "fetch_index_series", lambda self, code="TRBHUB": list(candles))
    monkeypatch.setattr(TuribSource, "fetch_product_series", lambda self, group: list(candles))
    for name in ("TmoSource", "RealReturnsCalculator", "RegionalArbitrageScanner", "StorageStrategyBacktester"):
        monkeypatch.setattr(turib_data, name, _boom)
    monkeypatch.setattr(tanker_freight, "TankerFreightSource", _boom)
    monkeypatch.setattr(portwatch, "PortWatchSource", _boom)
    monkeypatch.setattr(agri_bist, "BistSource", lambda symbol="": type("B", (), {"market_summary": lambda s: None})())
    return candles


@pytest.mark.parametrize("first", [None, _candle("2026-12-23", 0.0)])  # önceki mum yok / fiyatı sıfır
def test_turib_without_previous_price_has_no_change(turib, first):
    if first:
        turib.insert(0, first)
    snap = TuribSource().snapshot()
    assert len(snap.indices) == 4 and len(snap.products) == 4
    assert {r.change_pct for r in [*snap.indices, *snap.products]} == {None}
    assert "TRBHUB): 12,00 (—)" in snap.summary_text and "0,00%" not in snap.summary_text


def test_turib_real_changes_including_zero_are_kept(turib):
    turib.insert(0, _candle("2026-12-23", 12.0))
    snap = TuribSource().snapshot()
    assert snap.hububat_index.change_pct == 0.0 and "(+0,00%)" in snap.summary_text
    turib[0]["close"] = turib[0]["avg"] = 10.0
    data = turib_data.generate_turib_market_data()
    assert (data["indices"][0]["change"], data["indices"][0]["changePct"], data["indices"][0]["changeStr"]) == (2.4, 20.0, "+20,00%")
    assert data["agriBist"]["companies"][0]["marginPressure"] == "Girdi fiyatı yükseldi"


def test_turib_json_leaves_unknown_change_empty(turib):
    data = turib_data.generate_turib_market_data()
    for row in [*data["indices"], *data["spotCommodities"]]:
        assert row["changePct"] is None and row["changeStr"] == ""
    assert data["indices"][0]["change"] is None and data["indices"][0]["valueStr"] == "12,00"
    assert data["agriBist"]["companies"]
    for c in data["agriBist"]["companies"]:
        assert c["commodityChange"] is None and c["marginPressure"] == "Veri yok"
        assert "yatay" not in c["commentary"] and "None" not in c["commentary"]
    assert "değişimi bilinmiyor" in data["agriBist"]["macroTakeaway"]


def test_turib_unknown_change_in_band_report_and_mcp(turib, monkeypatch, tmp_path):
    path = tmp_path / "market-ticker.json"
    monkeypatch.setattr(ticker_data, "TICKER_JSON", path)
    for name in ("BistSource", "GlobalMacroSource"):
        monkeypatch.setattr(ticker_data, name, _boom)
    monkeypatch.setattr(ticker_data, "WATCHLIST", [])
    monkeypatch.setattr("esham.sources.calendar.EconomicCalendarSource.daily_events", lambda self, min_importance=0: [])
    assert ticker_data.update_ticker_data()
    rows = {r["label"]: r for r in json.loads(path.read_text(encoding="utf-8"))["tickers"]}
    assert {rows[k]["change"] for k in ("TRBHUB", "TRBBGD")} == {""}

    snap = MarketSnapshot(turib=TuribSource().snapshot())
    now = datetime(2026, 12, 25, 9, 0, tzinfo=TR_TZ)
    texts = [MarketAIAnalyzer._snapshot_context(snap, now), MarketAIAnalyzer._template_morning_report(snap, now),
             " ".join(MarketAIAnalyzer._fallback_tweets(None, snap, now))]
    for text in texts:
        assert "(—)" in text and "0,00%" not in text and "%0,00" not in text

    assert mcp_server.turib_emtia_fiyati("MISIR")["degisim_yuzde"] is None
    assert {c["emtia_gunluk_degisimi"] for c in mcp_server.agri_bist_korelasyon()["sirket_etkileri"]} == {None}


# ---- 2-3) Yahoo: seans olmayan gün -------------------------------------------------------------------

AT = int(datetime(2026, 12, 24, 18, 10, tzinfo=TR_TZ).timestamp())


def _chart(price=10.0, prev=10.0, bars=True):
    result = {"meta": {"regularMarketPrice": price, "chartPreviousClose": prev, "regularMarketVolume": 5,
                       "regularMarketTime": AT}, "indicators": {"quote": [{}]}}
    if bars:
        result.update(timestamp=[AT - 600, AT], indicators={"quote": [{"close": [price, price]}]})
    return type("R", (), {"raise_for_status": lambda self: None,
                          "json": lambda self: {"chart": {"result": [result]}}})()


def _heatmap(monkeypatch, tmp_path, charts):
    drawn = []
    real = heatmap.squarify.plot
    monkeypatch.setattr(heatmap, "BIST30_SYMBOLS", [f"{k}.IS" for k in charts])
    monkeypatch.setattr(heatmap, "retry_get", lambda url, **k: charts[url.rsplit("/", 1)[1].removesuffix(".IS")])
    monkeypatch.setattr(heatmap.squarify, "plot", lambda **k: (drawn.extend(k["label"]), real(**k))[1])
    return heatmap.generate_heatmap(tmp_path / "h.png"), sorted(drawn)


def test_holiday_heatmap_is_not_published(monkeypatch):
    posts = []
    charts = _chart(bars=False)
    monkeypatch.setattr(heatmap, "retry_get", lambda url, **k: charts)
    monkeypatch.setattr(publish_heatmap, "SocialPublisher",
                        lambda: type("S", (), {"broadcast": lambda self, *a, **k: posts.append(a)})())
    assert publish_heatmap.run_heatmap() is False
    assert posts == []


def test_heatmap_leaves_out_unknown_tiles(monkeypatch, tmp_path):
    data, labels = _heatmap(monkeypatch, tmp_path, {
        "A": _chart(11.0), "B": _chart(10.0), "C": _chart(prev=None), "D": _chart(bars=False)})
    assert data is not None and labels == ["A\n+10.00%", "B\n+0.00%"]  # ölçülmüş sıfır kalır


def test_heatmap_mostly_unknown_is_not_drawn(monkeypatch, tmp_path):
    data, labels = _heatmap(monkeypatch, tmp_path, {"A": _chart(11.0), "B": _chart(bars=False), "C": _chart(prev=None)})
    assert data is None and labels == []


@pytest.mark.parametrize("chart,change,text", [
    (_chart(bars=False), None, "—"), (_chart(prev=None), None, "—"), (_chart(10.0), 0.0, "%0,00")])
def test_peer_daily_change(monkeypatch, chart, change, text):
    src = peer.PeerSource()
    monkeypatch.setattr(src._session, "get", lambda *a, **k: chart)
    price, got = src._quote("X.IS")
    assert (price, got) == (10.0, change)
    assert peer.PeerMetric(ticker="X", name="X", price=price, change_pct=got).change_str == text


# ---- 4) kripto, korku/açgözlülük, PDF ------------------------------------------------------------------

def test_crypto_without_previous_close_is_skipped(monkeypatch):
    monkeypatch.setattr(crypto, "retry_get", lambda *a, **k: _chart(prev=None))
    tickers = crypto.CryptoSource().snapshot()
    assert len(tickers) == 4 and {(t.change_pct, t.arrow, t.change_str) for t in tickers} == {(None, "", "—")}
    det = NewsDetector.__new__(NewsDetector)
    det._crypto_src = type("C", (), {"snapshot": lambda self: tickers})()
    assert det._scan_crypto() == []


def _fear(monkeypatch, bist_change, macro):
    bist = MarketSummary(index="XU100", price="11.000,00", change=bist_change, volume="")
    monkeypatch.setattr(fear_greed, "BistSource", lambda: type("B", (), {"market_summary": lambda s: bist})())
    monkeypatch.setattr(fear_greed, "GlobalMacroSource",
                        lambda: type("M", (), {"snapshot": lambda s: GlobalMacroSnapshot(macro)})())
    return fear_greed.calculate_fear_greed()


def test_fear_greed_names_the_missing_input(monkeypatch):
    macro = [MacroTicker("VIX", 18.0, 1.0), MacroTicker("ALTIN", 3600.0, 0.2, "$")]
    res = _fear(monkeypatch, "", macro)
    assert res.score == 50 and "Skora katılamayan veri: BIST günlük değişimi." in res.summary
    assert "Endeks bileşenlerinde belirgin" not in res.summary
    res = _fear(monkeypatch, "-%2,50", macro)
    assert res.score == 30 and "katılamayan" not in res.summary


def test_fear_greed_without_any_input_is_not_published(monkeypatch):
    assert _fear(monkeypatch, "", [MacroTicker("ALTIN", 3600.0, None, "$")]) is None
    monkeypatch.setattr(publish_fear_greed, "SocialPublisher", _boom)
    monkeypatch.setattr(publish_fear_greed, "CardGenerator", _boom)
    publish_fear_greed.run_fear_greed_report()


def test_pdf_sector_table_unknown_change():
    moves = [SectorMove("A", "A", None), SectorMove("B", "B", -1.0), SectorMove("C", "C", 0.0)]
    assert [m.code for m in sorted(moves, key=pdf_report._sector_sort_key, reverse=True)] == ["C", "B", "A"]
    assert pdf_report._sector_change_cell(None)[0] == "—"
    assert pdf_report._sector_change_cell(0.0)[0] == "+0.00%"


# ---- 5) VİOP teminatı --------------------------------------------------------------------------------

NOW = datetime(2026, 12, 25, 9, 0, tzinfo=TR_TZ)


def _page(monkeypatch, *rows):
    html = "24.12.2026 Tarihli<table class='grey-table'>" + "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in (("Bulunması Gereken Teminat", "1.000.000,00"), *rows)) + "</table>"
    resp = type("R", (), {"text": html, "raise_for_status": lambda self: None})()
    monkeypatch.setattr(viop.requests, "get", lambda *a, **k: resp)
    return viop.ViopSource().margin_snapshot()


def test_missing_margin_call_is_not_a_zero_ratio(monkeypatch):
    snap = _page(monkeypatch)
    assert (snap.margin_call_total_tl, snap.margin_call_to_required_pct, snap.margined_account_count) == (None, None, None)
    assert snap.margin_call_pretty() == "—" and "bulunamadı" in viop.margin_block_reason(snap, NOW)
    assert viop.assess_margin_stress(None, 0.4).level == "Bilinmiyor"

    monkeypatch.setattr(pipeline, "_now", lambda: NOW)
    monkeypatch.setattr(pipeline, "ContentStore", _boom)
    quote = viop.ViopQuote("XU030", "1", "0")
    monkeypatch.setattr(pipeline, "ViopSource", lambda: type(
        "V", (), {"market_quote": lambda s: quote, "margin_snapshot": lambda s: snap})())
    assert pipeline.run_viop_report(publish=True) is None
    monkeypatch.setattr(mcp_server, "ViopSource", pipeline.ViopSource)
    t = mcp_server.bist_viop_durum()["takasbank_teminat"]
    assert t["teminat_tamamlama_orani_yuzde"] is None and t["stres_seviyesi"] == "Bilinmiyor"


def test_reported_zero_margin_call_stays_zero(monkeypatch):
    snap = _page(monkeypatch, ("Teminat Tamamlama Çağrısı", "0,00"))
    assert (snap.margin_call_total_tl, snap.margin_call_to_required_pct) == (0.0, 0.0)
    assert viop.margin_block_reason(snap, NOW) is None


def test_margin_api_payload_missing_fields():
    src = viop.ViopSource()
    snap = src._parse_margin({"as_of": "2026-12-24", "snapshot": {"required_margin_total_tl": 100.0}})
    assert (snap.margin_call_total_tl, snap.margin_call_to_required_pct, snap.futures_volume_tl) == (None, None, None)
    snap = src._parse_margin({"snapshot": {"required_margin_total_tl": 100.0, "margin_call_total_tl": 2.0}})
    assert snap.margin_call_to_required_pct == 2.0
    assert src._parse_margin({"snapshot": {"required_margin_total_tl": None}}) is None


# ---- 6) bölgesel depo fiyatı ---------------------------------------------------------------------------

def _trade(lidas, price, volume_tl):
    return {"raw_cols": ["1", "TR", "BUĞDAY", "", "", "", price, price, "1", "1.000", volume_tl, lidas, lidas + " ili", ""]}


def test_zero_volume_or_price_never_makes_a_depot_cheapest(monkeypatch):
    trades = [_trade("A", "12,00", "12.000,00"), _trade("A", "12,00", "0,00"),  # tutarı yazılmamış satır
              _trade("B", "11,00", "11.000,00"), _trade("C", "0,00", "0,00")]
    monkeypatch.setattr(TuribSource, "fetch_bulletin_table", lambda self, d: trades)
    rep = RegionalArbitrageScanner().scan(tarih_str="2026-12-24")
    assert [(b.lidas_adi, b.agirlikli_ortalama_fiyat) for b in rep.bolgesel_fiyatlar] == [("B", 11.0), ("A", 12.0)]
