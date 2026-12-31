"""Fon kategori medyanı, web'in gösterdiği (temizlenmiş) getirilerden hesaplanır. Ağ yok.

Kuralın iki uygulaması vardır: ``web/src/lib/funds.ts`` (liste/kategori/fon sayfası) ve ``esham/fund_clean.py``
(kategori medyanı). Eşitlik ``web/src/lib/fund-clean-vectors.json`` ortak vektörleriyle iki tarafta da sınanır
(web: ``funds.test.mjs``).
"""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from esham import fund_clean as FC
from esham.jobs import fund_series
from esham.jobs import publish_funds as P

from test_funds_all import NOW, FakeTefas, run, universe

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "fund-clean-vectors.json").read_text(encoding="utf-8"))


def test_constants_match_the_web_rule():
    c = VECTORS["constants"]
    assert (FC.PRICE_BREAK_LOW, FC.PRICE_BREAK_HIGH, FC.ROW_DETAIL_MAX_GAP, P.MIN_CATEGORY_FUNDS) == (
        c["price_break_low"], c["price_break_high"], c["row_detail_max_gap"], c["min_category_funds"])


@pytest.mark.parametrize("v", VECTORS["last_price_break"])
def test_last_price_break_vectors(v):
    assert FC.last_price_break(v["prices"]) == v["want"]


@pytest.mark.parametrize("v", VECTORS["last_implied_price_break"])
def test_last_implied_price_break_vectors(v):
    assert FC.last_implied_price_break(v["dates"], v["aum"], v["shares"]) == v["want"]


@pytest.mark.parametrize("v", VECTORS["period_broken"])
def test_period_broken_vectors(v):
    assert FC.period_broken(v["as_of"], v["key"], v["break"]) is v["want"]


@pytest.mark.parametrize("v", VECTORS["clean_and_median"], ids=lambda v: v["name"][:40])
def test_clean_rows_and_category_median_vectors(v):
    cleanup = FC.build_cleanup(v["rows"], v["details"].get, v["series"])
    assert cleanup == {"breaks": v["want"]["breaks"], "fixes": v["want"]["fixes"]}
    clean = FC.clean_fund_rows(v["rows"], cleanup)
    assert clean == v["want"]["rows"]
    assert {r["code"]: r["r1y"] for r in clean} == v["want"]["r1y"]
    assert P.clean_category_medians(v["rows"], v["details"].get, v["series"]) == v["want"]["category_median_1y"]


def test_inputs_are_not_mutated():
    v = VECTORS["clean_and_median"][0]
    before = json.dumps(v["rows"], sort_keys=True)
    FC.clean_fund_rows(v["rows"], FC.build_cleanup(v["rows"], v["details"].get, v["series"]))
    assert json.dumps(v["rows"], sort_keys=True) == before


# ------------------------------------------------------------------ koşu (sahte TEFAS)
class BrokenDaily(FakeTefas):
    """F002'nin günlük fiyat serisi son 20 günde tek adımda 100'de birine düşer (kaynaktaki birim fiyat kırılması)."""

    def post(self, method, body, retries=3):
        rows = super().post(method, body, retries)
        if method == "fonFiyatBilgiGetir" and body["fonKodu"] == "F002":
            rows = [{**r, "fiyat": r["fiyat"] * (0.01 if k >= 380 else 1)} for k, r in enumerate(rows)]
        return rows


def test_fund_with_broken_daily_series_leaves_the_category_median(tmp_path):
    # Hisse Senedi: F000..F011 = 0..11 (DEAD kapalı) → medyan 5,5. F002 (getiri 2) kırık seriyle çıkınca 6,0.
    run(tmp_path, FakeTefas())
    assert universe(tmp_path)["category_median_1y"]["Hisse Senedi"] == 5.5
    run(tmp_path, BrokenDaily(), codes=["F002"])
    # Ayrıntı bu koşuda yazıldı: evren dosyası koşunun SONUNDAKİ duruma göre yazılır (web de derlemede o dosyaları okur).
    assert universe(tmp_path)["category_median_1y"]["Hisse Senedi"] == 6.0
    # Sonraki koşuda yenilenen ayrıntı dosyaları da temiz medyanı taşır.
    run(tmp_path, BrokenDaily(), now=NOW + timedelta(days=1), codes=["F001"])
    assert json.loads((tmp_path / "funds" / "F001.json").read_text(encoding="utf-8"))["category_median_1y"] == 6.0
    assert universe(tmp_path)["category_median_1y"]["Hisse Senedi"] == 6.0


def test_fund_without_detail_with_broken_monthly_series_leaves_the_category_median(tmp_path):
    # F011 ayrıntısız (ilk 8'de değil). Aylık seride birim fiyat (büyüklük ÷ pay) 9900 → 98,9: kırılma. 0..10 → medyan 5,0.
    ends = fund_series.month_ends(NOW.date())
    doc = {"dates": ends, "funds": {"F011": {"aum": [99000.0] * 6 + [989.0] * 6, "shares": [10.0] * 12, "investors_hist": []}}}
    (tmp_path / fund_series.SERIES_FILE).write_text(json.dumps(doc), encoding="utf-8")
    run(tmp_path, FakeTefas())
    assert universe(tmp_path)["category_median_1y"]["Hisse Senedi"] == 5.0
    assert ends[0] < date(2026, 12, 7).isoformat()
