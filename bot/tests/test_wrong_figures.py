"""Yanlış rakam üreten üç hata (ağ yok, sabit saat).

1. BIST günlük değişimi: önceki kapanış, son işlem gününden ÖNCEKİ son seansın kapanışıdır; Yahoo serisinde bugünün
   barı henüz yoksa ya da dünün barı boşsa taban iki seans öncesine kaymaz.
2. Kapanış bülteni: kapanış müzayedesi (18:08-18:10) bitmeden okunan son işlem "kapanış" diye yazılmaz.
3. TÜRİB toplam hacmi: farklı günlerin hacmi toplanıp tek tarihle damgalanmaz.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

import pytest

from esham import catchup, market_text, pipeline
from esham.formatting import TR_TZ
from esham.publishing import turib_data
from esham.publishing.content_store import ContentStore
from esham.sources import MarketSummary
from esham.sources.bist import BistSource
from esham.sources.turib import TuribProductPrice, TuribSnapshot, TuribSource

import test_producers_neutral as P
from test_producers_neutral import fakes  # noqa: F401 — sahte kaynaklar (autouse)

T = lambda *a: datetime(*a, tzinfo=TR_TZ)  # noqa: E731


def _ts(y: int, m: int, d: int, hh: int = 10, mm: int = 0) -> int:
    return int(T(y, m, d, hh, mm).timestamp())


def _yahoo(bars: list[tuple[tuple[int, int, int], float | None, float | None]], price: float,
           last_trade: tuple[int, int, int, int, int]) -> dict:
    """bars: [((yıl, ay, gün), kapanış, açılış)] — Yahoo günlük barı seans açılışına (10:00 TSİ) damgalar."""
    return {"chart": {"result": [{
        "meta": {"symbol": "XU100.IS", "regularMarketPrice": price, "regularMarketTime": _ts(*last_trade),
                 "gmtoffset": 10800, "chartPreviousClose": 11111.11},
        "timestamp": [_ts(*day) for day, _c, _o in bars],
        "indicators": {"quote": [{"close": [c for _d, c, _o in bars], "open": [o for _d, _c, o in bars]}]},
    }]}}


def _parse(payload: dict) -> MarketSummary:
    summary = BistSource()._parse_yahoo(payload)
    assert summary is not None
    return summary


# ---------------------------------------------------------------- 1. BIST günlük değişiminin tabanı
def test_todays_bar_missing_previous_close_is_yesterday_not_two_sessions_ago():
    """23.12.2026: seride 21 ve 22 Aralık var, 23 Aralık barı henüz yok. Gerçek +%0,18; yayınlanan -%1,34 idi."""
    s = _parse(_yahoo([((2026, 12, 21), 11098.00, 11000.0), ((2026, 12, 22), 10929.59, 11090.0)],
                      10949.43, (2026, 12, 23, 18, 10)))
    assert s.change_pct == pytest.approx(0.18, abs=0.005) and s.change == "+%0,18"
    assert s.open_value is None and s.open_price == ""  # 22 Aralık açılışı "bugünün açılışı" diye yazılmaz


def test_todays_bar_present_uses_the_bar_before_it():
    """28.12.2026: gerçek -%0,27 (25.12 kapanışı 11.073,51)."""
    s = _parse(_yahoo([((2026, 12, 24), 11094.44, 11000.0), ((2026, 12, 25), 11073.51, 11090.0),
                       ((2026, 12, 28), 11043.34, 11080.0)], 11043.34, (2026, 12, 28, 18, 10)))
    assert s.change_pct == pytest.approx(-0.27, abs=0.005)
    assert s.open_value == 11080.0
    assert s.open_change_pct == pytest.approx((11080.0 - 11073.51) / 11073.51 * 100)


def test_empty_previous_session_bar_gives_no_change_instead_of_an_older_base():
    """28.12.2026: 25 Aralık barının kapanışı boş. Taban 24 Aralık'a kayınca -%0,46 yayınlanmıştı; bilinmiyorsa None."""
    s = _parse(_yahoo([((2026, 12, 24), 11094.44, 11000.0), ((2026, 12, 25), None, None),
                       ((2026, 12, 28), 11043.34, 11080.0)], 11043.34, (2026, 12, 28, 18, 10)))
    assert s.change_pct is None and s.change == ""
    assert s.open_change_pct is None and s.open_change == ""
    assert s.price_value == 11043.34  # fiyat yine bilinir


def test_holiday_gap_is_a_legitimate_previous_session():
    """Bayram/hafta sonu: aradaki günlerin barı HİÇ yoktur (boş bar değil); önceki seans tatil öncesi gündür."""
    s = _parse(_yahoo([((2026, 12, 17), 100.0, 99.0), ((2026, 12, 18), 200.0, 199.0), ((2026, 12, 28), 202.0, 201.0)],
                      202.0, (2026, 12, 28, 18, 10)))
    assert s.change_pct == pytest.approx(1.0)


def test_range_dependent_meta_previous_close_is_never_the_daily_base():
    """Tarihli bar yoksa taban bilinmez: ``chartPreviousClose`` 5 günlük aralığın ÖNCESİNDEKİ kapanıştır."""
    payload = _yahoo([((2026, 12, 28), 11043.34, 11080.0)], 11043.34, (2026, 12, 28, 18, 10))
    assert _parse(payload).change_pct is None
    payload["chart"]["result"][0].pop("timestamp")
    assert _parse(payload).change_pct is None


def test_unknown_change_produces_no_closing_report(monkeypatch, tmp_path):
    payload = _yahoo([((2026, 12, 24), 11094.44, 11000.0), ((2026, 12, 25), None, None),
                      ((2026, 12, 28), 11043.34, 11080.0)], 11043.34, (2026, 12, 28, 18, 10))
    s = _parse(payload)
    s.as_of, s.market_open = T(2026, 12, 28, 18, 10), False
    now = T(2026, 12, 28, 18, 30)
    assert "eksik" in (market_text.closing_block_reason(s, now) or "")
    assert market_text.bist_last(s, now) is None
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: s)
    monkeypatch.setattr(pipeline, "ContentStore", lambda: ContentStore(tmp_path / "reports", tmp_path / "cards"))
    assert pipeline.run_closing_report(now=now) is None
    assert P._Social.posts == [] and not list((tmp_path / "reports").glob("*.json"))


# ---------------------------------------------------------------- 2. Kapanış bülteninin eşiği
def _bist(as_of: datetime) -> MarketSummary:
    return MarketSummary(**{**P.SUMMARY.__dict__, "as_of": as_of})


@pytest.mark.parametrize("last_trade,produces", [
    ((17, 55), False),  # sürekli işlem sürüyor
    ((18, 0), False),   # ~15 dk gecikmeli kaynak 18:15 koşusunda bunu gösterir: müzayede öncesi son işlem
    ((18, 7), False),
    ((18, 8), True),    # kapanış fiyatı oluştu
    ((18, 10), True),
])
def test_closing_needs_the_auction_price(last_trade, produces):
    b, now = _bist(T(2026, 12, 22, *last_trade)), T(2026, 12, 22, 18, 15)
    assert (market_text.closing_block_reason(b, now) is None) is produces
    assert (market_text.bist_close(b, now) is not None) is produces


@pytest.mark.parametrize("last_trade,produces", [((12, 30), False), ((12, 37), False), ((12, 38), True), ((12, 40), True)])
def test_half_day_closing_needs_the_auction_price(last_trade, produces):
    b = _bist(T(2026, 10, 28, *last_trade))
    assert (market_text.closing_block_reason(b, T(2026, 10, 28, 18, 15)) is None) is produces


def test_refused_early_run_is_caught_up_by_the_next_scheduled_run(monkeypatch, tmp_path):
    """18:15 koşusu gecikmeli veriyi reddeder; bülten kaybolmaz: sonraki koşunun yakalaması yazar."""
    monkeypatch.setattr(pipeline, "ContentStore", lambda: ContentStore(tmp_path / "reports", tmp_path / "cards"))
    monkeypatch.setattr(catchup, "settings", replace(catchup.settings, content_dir=tmp_path / "reports"))
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: _bist(T(2026, 12, 22, 18, 0)))
    early = T(2026, 12, 22, 18, 16)
    assert pipeline.run_closing_report(now=early) is None
    assert catchup.closing_due(early)

    monkeypatch.setattr(P._Bist, "market_summary", lambda self: _bist(T(2026, 12, 22, 18, 10)))
    later = T(2026, 12, 22, 18, 36)  # 15:35 UTC haber taraması koşusu
    assert catchup.closing_due(later)
    catchup._closing(later)
    assert len(list((tmp_path / "reports").glob("*-kapanis-bulteni-22-12-2026-*.json"))) == 1
    assert not catchup.closing_due(later)


# ---------------------------------------------------------------- 3. TÜRİB toplam hacmi tek güne aittir
def _product(name: str, day: str, kg: float = 5000.0, tl: float = 50000.0) -> TuribProductPrice:
    return TuribProductPrice(name, 10.0, 10.0, 0.0, kg, tl, 10.0, 10.0, day)


MIXED = {"MISIR": _product("MISIR", "2026-01-08", 5000.0, 50000.0),
         "ARPA": _product("ARPA", "2026-01-08", 1000.0, 9000.0),
         "BUĞDAY EKMEKLİK": _product("BUĞDAY EKMEKLİK", "2026-01-06", 700000.0, 9100000.0)}


def test_snapshot_total_counts_only_the_newest_day(monkeypatch):
    monkeypatch.setattr(TuribSource, "fetch_latest_index", lambda self, code: None)
    monkeypatch.setattr(TuribSource, "fetch_latest_product_price", lambda self, name: MIXED.get(name))
    snap = TuribSource().snapshot()
    assert len(snap.products) == 3  # satırlar kendi tarihleriyle durur
    assert snap.total_volume_tons == 6.0 and snap.total_volume_tl == 59000.0
    assert snap.total_volume_date == "2026-01-08" and snap.total_volume_products == 2
    assert "İşlem Hacmi (08.01.2026, 2/4 ürün): 6,0 Ton" in snap.summary_text


def test_published_summary_total_and_date_and_coverage_agree(monkeypatch):
    monkeypatch.setattr(turib_data, "_today", lambda: date(2026, 1, 8))
    monkeypatch.setattr(TuribSource, "fetch_latest_index", lambda self, code: None)
    monkeypatch.setattr(TuribSource, "fetch_latest_product_price", lambda self, name: MIXED.get(name))
    for name in ("TmoSource", "RealReturnsCalculator", "StorageStrategyBacktester",
                 "RegionalArbitrageScanner", "AgriBistAnalyzer"):
        monkeypatch.setattr(turib_data, name, _boom)
    monkeypatch.setattr("esham.sources.tanker_freight.TankerFreightSource", _boom)
    monkeypatch.setattr("esham.sources.portwatch.PortWatchSource", _boom)
    summary = turib_data.generate_turib_market_data(previous=None)["bulletinSummary"]
    assert summary["totalVolumeTon"] == 6.0 and summary["totalVolumeTonStr"] == "6,0 Ton"
    assert summary["totalValueTl"] == 59000.0
    assert summary["asOf"] == "2026-01-08"
    assert summary["productCount"] == 2 and summary["expectedProductCount"] == 4


def test_mcp_total_coverage_counts_only_the_summed_products(monkeypatch):
    from esham.mcp import server

    monkeypatch.setattr(TuribSource, "fetch_latest_index", lambda self, code: None)
    monkeypatch.setattr(TuribSource, "fetch_latest_product_price", lambda self, name: MIXED.get(name))
    out = server.turib_piyasa_ozeti()
    assert out["toplam_hacim_ton"] == 6.0 and out["toplam_hacim_tl"] == 59000.0
    assert out["toplam_kapsami"] == "2/4 ürün" and out["toplam_hacim_tarihi"] == "2026-01-08"
    assert len(out["urunler"]) == 3


def test_hand_built_snapshot_without_total_fields_is_still_summed_per_day():
    """Toplam alanları elle verilmiş anlık görüntüde de yayınlanan özet ürün satırlarından hesaplanır."""
    snap = TuribSnapshot(date="2026-01-06", products=list(MIXED.values()), total_volume_tons=706.0,
                         total_volume_tl=9159000.0)
    day, rows = turib_data.latest_day_products(snap.products)  # yayıncının kullandığı işlev
    assert day == "2026-01-08" and [p.product for p in rows] == ["MISIR", "ARPA"]


def _boom(*_a, **_k):
    raise RuntimeError("kaynak yok")
