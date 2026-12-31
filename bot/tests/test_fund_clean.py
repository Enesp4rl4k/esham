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


# ------------------------------------------------------------------ kategori sırası (medyanla aynı küme)
def rows_by_code(tmp_path):
    return {r["code"]: r for r in universe(tmp_path)["funds"]}


def test_rank_and_denominator_come_from_the_same_clean_set_as_the_median(tmp_path):
    # 13 fon sıralanır (F000..F011 + kapalı DEAD = 99). F002'nin serisi kırılınca: kendi sırası boş, payda 12,
    # altındaki fonlar bir basamak yükselir (F001: 12/13 → 11/12, F000: 13/13 → 12/12); üsttekiler aynı kalır.
    run(tmp_path, FakeTefas())
    before = rows_by_code(tmp_path)
    assert [(before[c]["rank"], before[c]["rank_of"]) for c in ("F011", "F003", "F002", "F001", "F000")] == [(2, 13), (10, 13), (11, 13), (12, 13), (13, 13)]
    run(tmp_path, BrokenDaily(), codes=["F002"])
    after = rows_by_code(tmp_path)
    assert [(after[c]["rank"], after[c]["rank_of"]) for c in ("F011", "F003", "F002", "F001", "F000")] == [(2, 12), (10, 12), (None, None), (11, 12), (12, 12)]
    assert universe(tmp_path)["category_median_1y"]["Hisse Senedi"] == 6.0
    # Sonraki koşuda yenilenen ayrıntı dosyası da temiz sırayı ve paydayı taşır.
    run(tmp_path, BrokenDaily(), now=NOW + timedelta(days=1), codes=["F001"])
    assert json.loads((tmp_path / "funds" / "F001.json").read_text(encoding="utf-8"))["category_rank"] == {"rank": 11, "of": 12, "by": "1y"}
    assert rows_by_code(tmp_path)["F001"]["rank"] == 11 and rows_by_code(tmp_path)["B00"]["rank"] is None


def test_clean_view_ranks_use_fixed_returns_and_skip_blanked_ones():
    v = next(c for c in VECTORS["clean_and_median"] if "BTJ" in c["name"])
    medians, ranks = P.clean_view(v["rows"], v["details"].get, v["series"])
    assert medians == v["want"]["category_median_1y"]
    # temiz getiriler: LONG 30, BTJ 12,3351 (ayrıntıdan), EQ 10, KLH −20,3414 (ayrıntıdan), W −30
    assert ranks == {"LONG": (1, 5), "BTJ": (2, 5), "EQ": (3, 5), "KLH": (4, 5), "W": (5, 5)}
    v = VECTORS["clean_and_median"][0]
    assert "HPH" not in P.clean_view(v["rows"], v["details"].get, v["series"])[1]


def test_row_detail_fix_leaves_rank_alone():
    # Ayrıntı dosyasındaki sıra o dosyanın gününe aittir (eski payda); evren satırındaki sıra temiz kümeden yeniden hesaplanır.
    v = next(c for c in VECTORS["clean_and_median"] if "BTJ" in c["name"])
    fix = FC.row_detail_fix(v["rows"][0], v["details"]["BTJ"])
    assert fix is not None and "rank" not in fix and "rank_of" not in fix and fix["r1y"] == 12.3351
    btj = FC.clean_fund_rows(v["rows"], FC.build_cleanup(v["rows"], v["details"].get, v["series"]))[0]
    assert (btj["rank"], btj["rank_of"]) == (347, 376)
