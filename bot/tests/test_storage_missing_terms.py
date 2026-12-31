"""Fiyatı olmayan vade sayıma ve ortalamaya girmez (sıfır sayılmaz). Ağ yok; sentetik seri."""
from dataclasses import asdict

import pytest

from esham.publishing import turib_data
from esham.sources.storage_backtest import StorageStrategyBacktester, en_cok_gecen_vade, ozet_cumlesi
from esham.sources.turib import TuribSource

# Temmuz hasadı hep 10 TL; faiz 0. Vade satış ayları: Ekim (3), Ocak (6), Nisan (9).
# 2020-2023'te 6 ay var ve kârlı (20 TL); 2024-2025'te Ocak fiyatı yok. Nisan fiyatı hiç yok.
ROWS = []
for _y in range(2020, 2026):
    ROWS += [(f"{_y}-07-01", 10.0), (f"{_y}-10-01", 9.0)]
    if _y < 2024:
        ROWS.append((f"{_y + 1}-01-02", 20.0))
ROWS.append(("2025-11-03", 9.0))  # Ekim 2025 tamamlanmış olsun: serinin son (süren) ayı satış ayı sayılmaz


@pytest.fixture
def synthetic(monkeypatch):
    monkeypatch.setattr(TuribSource, "fetch_product_series",
                        lambda self, g: [{"date": d, "avg": p, "close": p} for d, p in sorted(ROWS)])


def test_missing_term_is_excluded_from_average_and_counts(synthetic):
    rep = StorageStrategyBacktester().run_backtest(yillik_faiz_pct=0.0)
    six = [x.net_getiri_pct for s in rep.sezon_sonuclari for x in s.stratejiler if x.vade_ay == 6]
    assert rep.test_edilen_sezon_sayisi == 6 and len(six) == 4
    # Eski davranış: toplam / 6 (eksik 2 sezon %0) ve 4/6 = %66,7.
    assert rep.ortalama_6ay_net_getiri_pct == pytest.approx(sum(six) / 4, abs=0.01)
    assert rep.ortalama_6ay_net_getiri_pct != pytest.approx(sum(six) / 6, abs=0.01)
    assert rep.strateji_6ay_kazanma_orani_pct == 100.0
    assert asdict(rep.vadeler[6])["veri_olmayan_sayisi"] == 2
    assert "6 ay: 4 sezonun 4'ünde geçti (2 sezonda 6. ay verisi yok)" in rep.stratejik_tavsiye
    # Hiç verisi olmayan vade: sıfır değil "veri yok".
    assert rep.strateji_9ay_kazanma_orani_pct is None
    assert "9 ay: veri yok" in rep.stratejik_tavsiye
    assert rep.en_basarili_strateji.startswith("6 Ay") and "(4/4 sezon)" in rep.en_basarili_strateji
    assert all("yalnız verisi olan vadeler" in s.kazanan_strateji or "6 Ay" in s.kazanan_strateji
               for s in rep.sezon_sonuclari)


def test_sentences_when_a_term_has_no_data_at_all():
    text = ozet_cumlesi(3, 45.0, 1, 0, 0, None, 3, 0, 0)
    assert "6 ay: veri yok" in text and "ortalama net getirisi: veri yok" in text
    assert en_cok_gecen_vade(3, 0, 0, 0, 0, 0, 0) == "Veri yok"
    assert "(9 ay: veri yok)" in en_cok_gecen_vade(3, 1, 1, 0, 3, 3, 0)


def test_publish_and_carry_use_per_term_denominators(synthetic, monkeypatch):
    fields = turib_data._term_fields(StorageStrategyBacktester().run_backtest(yillik_faiz_pct=0.0).vadeler)
    assert (fields["termSeasons6m"], fields["termWins6m"], fields["winRate6mPct"]) == (4, 4, 100.0)
    assert fields["winRate9mPct"] is None
    # Eski yayın: eksik vadeleri %0 saymış oranlar taşınırken sezon satırlarından yeniden sayılır.
    row = {"termMonths": 6, "netReturnPct": 30.0, "beatSpot": True}
    bt = {"stale": True, "annualInterestPct": 50.0, "winRate6mPct": 50.0, "avgNetReturn6mPct": 15.0,
          "seasons": [{"strategies": [row]}, {"strategies": []}]}
    turib_data._recount_carried_backtest(bt)
    assert (bt["winRate6mPct"], bt["avgNetReturn6mPct"], bt["winRate3mPct"]) == (100.0, 30.0, None)
    assert "6 ay: 1 sezonun 1'inde geçti (1 sezonda 6. ay verisi yok)" in bt["strategicAdvice"]


def test_carried_backtest_without_season_rows_drops_sentences():
    bt = {"stale": True, "annualInterestPct": 50.0, "strategicAdvice": "x", "bestStrategy": "y"}
    turib_data._recount_carried_backtest(bt)
    assert "strategicAdvice" not in bt and "bestStrategy" not in bt
