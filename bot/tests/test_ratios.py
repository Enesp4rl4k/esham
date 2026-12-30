"""Oran motoru testleri — elle doğrulanmış sentetik şirket."""
from datetime import date

import pytest

from esham import ratios as R


def q(date, **kw):
    return {"date": date, **kw}


QUARTERS = [
    q("2024-12-31", revenue=100, gross_profit=30, ebit=15, ebitda=20, net_income=10, cfo=18, capex=-8,
      interest_expense=-3, total_assets=500, current_assets=200, current_liabilities=120, cash=40,
      inventory=50, receivables=60, payables=45, total_debt=150, equity=250, cogs=70),
    q("2025-03-31", revenue=110, gross_profit=33, ebit=17, ebitda=22, net_income=11, cfo=20, capex=-9),
    q("2025-06-30", revenue=120, gross_profit=36, ebit=18, ebitda=24, net_income=12, cfo=21, capex=-9),
    q("2025-09-30", revenue=130, gross_profit=39, ebit=20, ebitda=26, net_income=13, cfo=23, capex=-10,
      interest_expense=-4, total_assets=600, current_assets=240, current_liabilities=150, cash=60,
      inventory=60, receivables=70, payables=50, total_debt=170, equity=300),
]


def test_ttm_sums_last_four_quarters():
    assert R.ttm(QUARTERS, "revenue") == 460
    assert R.ttm(QUARTERS[:3], "revenue") is None  # 4 çeyrek yok


def test_ttm_missing_value_returns_none():
    qs = [dict(x) for x in QUARTERS]
    qs[1]["revenue"] = None
    assert R.ttm(qs, "revenue") is None


def test_snapshot_uses_latest_balance_sheet():
    snap = R.build_ttm_snapshot(QUARTERS, [])
    assert snap["revenue"] == 460 and snap["net_income"] == 46
    assert snap["equity"] == 300 and snap["total_assets"] == 600
    assert snap["_basis"] == "TTM" and snap["_period"] == "2025-09-30"


def test_snapshot_falls_back_to_annual():
    annual = [q("2024-12-31", revenue=400, net_income=40, equity=250, total_assets=500)]
    snap = R.build_ttm_snapshot([], annual, date(2025, 12, 28))
    assert snap["revenue"] == 400 and snap["_basis"] == "yillik" and snap["_period"] == "2024-12-31"
    assert snap["_periods"]["revenue"] == {"basis": "yillik", "period": "2024-12-31"}


def test_ttm_requires_consecutive_quarters():
    gap = [q(d, revenue=100, net_income=10) for d in ("2025-03-31", "2025-06-30", "2026-03-31", "2026-06-30")]  # ICUGS
    assert R.ttm(gap, "revenue") is None
    snap = R.build_ttm_snapshot(gap, [q("2025-12-31", revenue=300, net_income=20)], date(2026, 12, 28))
    assert (snap["revenue"], snap["_basis"], snap["_period"]) == (300, "yillik", "2025-12-31")
    shifted = [q(d, revenue=100) for d in ("2025-08-31", "2025-11-30", "2026-02-28", "2026-05-31")]  # Mayıs yıl sonlu
    assert R.ttm(shifted, "revenue") == 400
    assert R.ttm([q("bozuk", revenue=1)] * 4, "revenue") is None


def test_old_annual_row_is_missing_not_shown():
    for d in ("2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31"):  # GLCVY, MOGAN, SANKO
        snap = R.build_ttm_snapshot([], [q(d, revenue=400, net_income=40, equity=250)], date(2026, 12, 28))
        assert snap["net_income"] is None and snap["_periods"] == {} and snap["_basis"] is None and snap["_period"] is None
        assert snap["equity"] == 250  # bilanço kalemleri kendi kuralında kalır
        assert R.compute_ratios(snap, price=1, market_cap=1000)["pe"] is None


def test_annual_cutoff_uses_own_fiscal_year_end_and_lag():
    dec, may = [q("2025-12-31")], [q("2025-05-31")]
    assert R.annual_cutoff(dec, date(2027, 1, 1)) == "2025-12-31"  # 1 Ocak'ta hiçbir şey kararmaz
    assert R.annual_cutoff(dec, date(2027, 3, 15)) == "2025-12-31"  # 74. gün
    assert R.annual_cutoff(dec, date(2027, 3, 16)) == "2026-12-31"  # 75. gün
    assert R.annual_cutoff(may, date(2026, 8, 13)) == "2025-05-31"
    assert R.annual_cutoff(may, date(2026, 8, 14)) == "2026-05-31"
    assert R.annual_cutoff([q("2024-02-29")], date(2026, 12, 1)) == "2026-02-28"
    assert R.annual_cutoff([], date(2026, 12, 1)) is None


def test_may_fiscal_year_boundary_in_snapshot():
    annual = [q("2025-05-31", revenue=400, net_income=40)]  # FENER/TSPOR
    assert R.build_ttm_snapshot([], annual, date(2026, 8, 13))["net_income"] == 40
    assert R.build_ttm_snapshot([], annual, date(2026, 8, 14))["net_income"] is None


def test_early_report_is_used_before_lag_ends():
    annual = [q("2025-12-31", revenue=300), q("2026-12-31", revenue=400)]
    assert R.build_ttm_snapshot([], annual, date(2027, 2, 10))["_periods"]["revenue"]["period"] == "2026-12-31"


def test_mixed_period_ratio_is_none():
    """Faiz gideri ve temettü yalnızca yıllık tabloda: TTM kalemlerle oranlanmaz; tek kaleme dayananlar kalır."""
    annual = [q("2024-12-31", interest_expense=-10, dividends_paid=-5, capex=-30, revenue=400)]
    qs = [{**x, "capex": None} for x in QUARTERS]
    snap = R.build_ttm_snapshot(qs, annual, date(2025, 12, 28))
    assert snap["_periods"]["interest_expense"] == {"basis": "yillik", "period": "2024-12-31"}
    r = R.compute_ratios(snap, price=10.0, market_cap=460.0)
    assert r["interest_coverage"] is None and r["fcf"] is None and r["fcf_yield"] is None
    assert r["pe"] == 10.0 and r["net_margin"] == 10.0
    assert snap["_basis"] == "TTM" and R.annual_ratios(snap, r) == {}


FY = q("2024-12-31", revenue=400, net_income=40, ebit=60, interest_expense=-10, dividends_paid=-5, cfo=70, capex=-30)


def test_mixed_ratio_is_rebuilt_from_one_fiscal_year_and_labelled():
    qs = [{**x, "capex": None} for x in QUARTERS]
    snap = R.build_ttm_snapshot(qs, [FY], date(2025, 12, 28))
    r = R.compute_ratios(snap, price=10.0, market_cap=460.0)
    assert r["interest_coverage"] == 6.0  # 60 / 10; TTM FVÖK (70) ÷ yıllık faiz değil
    assert r["fcf"] == 40 and r["fcf_yield"] == pytest.approx(8.7)  # 70 − 30; güncel piyasa değerine (yıllık F/K ile aynı kural)
    assert r["payout_ratio"] == 12.5  # 5 / 40
    assert R.annual_ratios(snap, r) == dict.fromkeys(("interest_coverage", "fcf", "fcf_yield", "payout_ratio"), "2024-12-31")
    assert r["pe"] == 10.0 and r["net_margin"] == 10.0 and snap["_basis"] == "TTM"  # gerçek TTM oranlar değişmez


def test_mixed_ratio_never_borrows_a_missing_input():
    qs = [{**x, "capex": None} for x in QUARTERS]
    for item, key in (("ebit", "interest_coverage"), ("cfo", "fcf"), ("net_income", "payout_ratio")):
        snap = R.build_ttm_snapshot(qs, [{**FY, item: None}], date(2025, 12, 28))
        r = R.compute_ratios(snap, price=10.0, market_cap=460.0)
        assert r[key] is None and key not in R.annual_ratios(snap, r)
    # eski yılın satırı dolu olsa da kullanılmaz
    snap = R.build_ttm_snapshot(qs, [{**FY, "date": "2023-12-31"}, {**FY, "ebit": None}], date(2025, 12, 28))
    assert R.compute_ratios(snap, price=10.0, market_cap=460.0)["interest_coverage"] is None


def test_mixed_ratio_inputs_split_over_two_annual_rows_use_one_row():
    annual = [{**FY, "date": "2025-12-31"}, q("2026-12-31", ebit=90)]  # yeni yıl erken ve eksik geldi
    snap = R.build_ttm_snapshot([], annual, date(2027, 2, 10))
    assert snap["_periods"]["ebit"]["period"] == "2026-12-31" and snap["_periods"]["interest_expense"]["period"] == "2025-12-31"
    r = R.compute_ratios(snap, price=1, market_cap=1)
    assert r["interest_coverage"] == 6.0 and R.annual_ratios(snap, r)["interest_coverage"] == "2025-12-31"


def test_payout_ratio_ttm_loss_and_empty_quarter():
    qs = [{**x, "dividends_paid": -2.3} for x in QUARTERS]
    snap = R.build_ttm_snapshot(qs, [], date(2025, 12, 28))
    r = R.compute_ratios(snap, price=1, market_cap=1)
    assert r["payout_ratio"] == 20.0 and "payout_ratio" not in R.annual_ratios(snap, r)
    qs[2]["dividends_paid"] = None  # boş çeyrek sıfır sayılmaz
    assert R.compute_ratios(R.build_ttm_snapshot(qs, [], date(2025, 12, 28)), price=1, market_cap=1)["payout_ratio"] is None
    loss = R.build_ttm_snapshot(qs, [{**FY, "net_income": -40}], date(2025, 12, 28))
    assert R.compute_ratios(loss, price=1, market_cap=1)["payout_ratio"] is None
    bank = R.compute_ratios(R.build_ttm_snapshot(qs, [FY], date(2025, 12, 28)), price=1, market_cap=1, financial=True)
    assert bank["payout_ratio"] == 12.5


def test_same_twelve_months_from_both_tables_is_not_mixed():
    qs = [q(d, ebit=10) for d in ("2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31")]
    snap = R.build_ttm_snapshot(qs, [q("2025-12-31", interest_expense=-8)], date(2026, 6, 1))
    r = R.compute_ratios(snap, price=1, market_cap=1)
    assert r["interest_coverage"] == 5.0
    assert R.annual_ratios(snap, r)["interest_coverage"] == "2025-12-31"


def test_headline_basis_is_ttm_only_when_income_and_revenue_are():
    t, y = {"basis": "TTM", "period": "2026-09-30"}, {"basis": "yillik", "period": "2025-12-31"}
    assert R.headline_basis({"net_income": t, "revenue": t}) == ("TTM", "2026-09-30")
    assert R.headline_basis({"net_income": y, "revenue": y}) == ("yillik", "2025-12-31")
    assert R.headline_basis({"net_income": t, "revenue": y}) == (None, None)
    assert R.headline_basis({"net_income": t}) == (None, None)
    assert R.headline_basis({}) == (None, None)


def test_annual_ratios_lists_only_flow_ratios_with_their_year():
    annual = [q("2024-12-31", revenue=400, net_income=40, equity=250, total_assets=500)]
    snap = R.build_ttm_snapshot([], annual, date(2025, 6, 1))
    a = R.annual_ratios(snap, R.compute_ratios(snap, price=10, market_cap=400))
    assert a["pe"] == a["net_margin"] == "2024-12-31" and "pb" not in a and "ev_ebitda" not in a


def test_valuation_and_profitability():
    snap = R.build_ttm_snapshot(QUARTERS, [])
    r = R.compute_ratios(snap, price=10.0, market_cap=460.0, dividend_per_share_ttm=0.5)
    assert r["pe"] == 10.0                      # 460 / 46
    assert r["pb"] == pytest.approx(1.53, abs=0.01)  # 460 / 300
    assert r["net_margin"] == 10.0              # 46 / 460
    assert r["roe"] == pytest.approx(15.33, abs=0.01)
    assert r["dividend_yield"] == 5.0
    assert r["net_debt"] == 110                 # 170 - 60
    assert r["enterprise_value"] == 570
    assert r["ev_ebitda"] == pytest.approx(570 / 92, abs=0.01)
    assert r["net_debt_ebitda"] == pytest.approx(110 / 92, abs=0.01)
    assert r["fcf"] == 46                       # cfo 82 - capex 36
    assert r["current_ratio"] == 1.6
    assert r["quick_ratio"] == 1.2              # (240-60)/150


def test_negative_earnings_gives_none_multiples():
    snap = R.build_ttm_snapshot(QUARTERS, [])
    snap["net_income"] = -5
    r = R.compute_ratios(snap, price=10, market_cap=460)
    assert r["pe"] is None
    assert r["net_margin"] < 0


def test_zero_denominators_are_none_not_crash():
    r = R.compute_ratios({"net_income": 5}, price=None, market_cap=None)
    assert r["pe"] is None and r["pb"] is None and r["roe"] is None


def test_financial_company_gets_reduced_set():
    snap = {"net_income": 100, "equity": 800, "total_assets": 9000, "revenue": 500, "ebitda": None}
    r = R.compute_ratios(snap, price=20, market_cap=1000, financial=True)
    assert set(r) == set(R.FINANCIAL_RATIO_KEYS)
    assert r["pe"] == 10.0 and r["pb"] == 1.25 and r["equity_to_assets"] == pytest.approx(8.89, abs=0.01)


def test_growth_rules():
    assert R.growth(120, 100) == 20.0
    assert R.growth(50, -10) is None   # önceki negatif → tanımsız
    assert R.growth(50, None) is None
    assert R.cagr(100, 200, 3) == pytest.approx(25.99, abs=0.01)
    assert R.cagr(-1, 5, 3) is None


def test_growth_series_lag():
    ps = [q("2023", revenue=100), q("2024", revenue=110), q("2025", revenue=132)]
    s = R.growth_series(ps, "revenue", 1)
    assert s[0]["growth_pct"] is None and s[1]["growth_pct"] == 10.0 and s[2]["growth_pct"] == 20.0


def test_cash_cycle_and_roic():
    snap = R.build_ttm_snapshot(QUARTERS, [])
    r = R.compute_ratios(snap, price=10, market_cap=460)
    # DSO 70/460*365, DIO 60/(460-138)*365, DPO 50/322*365
    assert r["dso_days"] == pytest.approx(55.5, abs=1)
    assert r["cash_cycle_days"] == pytest.approx(r["dso_days"] + r["dio_days"] - r["dpo_days"])
    assert r["roic"] == pytest.approx(70 * 0.75 / (300 + 170 - 60) * 100, abs=0.1)


def test_quarterly_history_series():
    qs = [
        q("2025-06-30", revenue=100, gross_profit=30, ebitda=20, net_income=10,
          total_assets=500, equity=200, current_assets=150, current_liabilities=100),
        q("2025-09-30", revenue=0, total_assets=0, equity=-5),
    ]
    h = R.quarterly_history(qs)
    assert h[0]["gross_margin"] == 30.0 and h[0]["net_margin"] == 10.0
    assert h[0]["current_ratio"] == 1.5
    assert h[0]["leverage"] == 60.0            # (500-200)/500
    assert h[0]["roe_annualized"] == 20.0      # 10*4/200
    assert h[1]["gross_margin"] is None and h[1]["leverage"] is None and h[1]["roe_annualized"] is None


def test_outlier_flags():
    ok = R.outlier_flags({"pe": 10, "pb": 1.2, "roe": 20, "dividend_yield": 3}, {"pe": 11}, "TRY")
    assert ok == []
    assert "temettu_verimi_uc" in R.outlier_flags({"dividend_yield": 24}, None, "TRY")
    assert "carpan_uc_deger" in R.outlier_flags({"pe": 1.5}, None, "TRY")
    assert "roe_uc_deger" in R.outlier_flags({"roe": -208}, None, "TRY")
    # Yahoo ile >%35 fark → şüpheli; dövizli raporlayanda karşılaştırma yapılmaz
    assert "pe_yahoo_farkli" in R.outlier_flags({"pe": 10.9}, {"pe": 188}, "TRY")
    assert R.outlier_flags({"pe": 3.35, "pb": 0.37}, {"pe": 80}, "USD") == []


def test_outlier_flag_low_ev_ebitda():
    assert "carpan_uc_deger" in R.outlier_flags({"ev_ebitda": 0.81}, None, "TRY")
    assert R.outlier_flags({"ev_ebitda": 4.5}, None, "TRY") == []


# --------------------------------------------------------------------------- "olağan dışı": paydası çok küçük oranlar

BASE = dict(revenue=1000, net_income=100, ebit=150, ebitda=200, interest_expense=-50, dividends_paid=-40,
            equity=1000, total_assets=2000, total_debt=300, cash=100)


def _unusual(financial=False, **kw):
    snap = R.build_ttm_snapshot([], [q("2025-12-31", **{**BASE, **kw})], date(2026, 12, 28))
    r = R.compute_ratios(snap, price=1, market_cap=5000, financial=financial)
    before = dict(r)
    u = R.unusual_ratios(snap, r)
    assert r == before  # değer değişmez, silinmez
    return r, u


def test_unusual_ordinary_company_has_no_flag():
    assert _unusual()[1] == {} and _unusual(financial=True)[1] == {}


@pytest.mark.parametrize("item,at_limit,below,keys", [
    ("net_income", 10, 9.99, {"pe", "payout_ratio"}),                 # özkaynağın %1'i = 10
    ("ebitda", 10, 9.99, {"ev_ebitda", "net_debt_ebitda"}),           # varlıkların %0,5'i = 10
    ("revenue", 20, 19.99, {"net_margin", "ebit_margin", "ebitda_margin", "ev_sales", "p_sales"}),  # varlıkların %1'i = 20
    ("interest_expense", -1.5, -1.49, {"interest_coverage"}),         # FVÖK'ün %1'i = 1,5
])
def test_unusual_rule_boundaries(item, at_limit, below, keys):
    assert _unusual(**{item: at_limit})[1] == {}  # eşikte işaret yok
    r, u = _unusual(**{item: below})
    assert set(u) == keys and all(r[k] is not None for k in keys)
    assert all(v["reason"] == "payda-cok-kucuk" and v["denominator_item"] == item and v["denominator"] == below for v in u.values())


def test_unusual_keeps_raw_numerator_and_denominator():
    r, u = _unusual(net_income=2, dividends_paid=-48)
    assert r["payout_ratio"] == 2400.0
    assert u["payout_ratio"] == {"reason": "payda-cok-kucuk", "numerator_item": "dividends_paid", "numerator": -48,
                                 "denominator_item": "net_income", "denominator": 2}
    assert u["pe"]["numerator"] == 5000


def test_unusual_missing_zero_or_negative_inputs_stay_missing():
    for v in (None, 0, -5):  # payda yok/sıfır/zarar: F/K ve dağıtım zaten yok, işaret de yok
        r, u = _unusual(net_income=v)
        assert r["pe"] is None and r["payout_ratio"] is None and not {"pe", "payout_ratio"} & set(u)
    r, u = _unusual(interest_expense=0)
    assert r["interest_coverage"] is None and u == {}
    assert _unusual(net_income=2, dividends_paid=None)[1].keys() == {"pe"}
    assert "payout_ratio" not in _unusual(net_income=2, dividends_paid=0)[1]  # oran gerçekten 0
    for eq in (None, -100, 0):  # ölçek yoksa küçüklük söylenemez
        assert _unusual(net_income=2, equity=eq)[1] == {}


def test_unusual_large_ratio_with_real_denominator_and_tiny_ratio_are_not_flagged():
    r, u = _unusual(net_income=30, dividends_paid=-400)  # yüksek ama payda anlamlı: birikmiş kârdan dağıtım
    assert r["payout_ratio"] > 1300 and u == {}
    r, u = _unusual(dividends_paid=-0.01)  # TSKB: pay küçük, payda normal
    assert r["payout_ratio"] == 0.01 and u == {}


def test_unusual_negative_ebit_uses_absolute_scale():
    r, u = _unusual(ebit=-150, interest_expense=-1)
    assert r["interest_coverage"] == -150 and set(u) == {"interest_coverage"}


def test_unusual_mixed_period_ratio_reads_the_fiscal_year_it_was_built_from():
    qs = [dict(x) for x in QUARTERS]  # TTM net kâr 46, özkaynak 300
    snap = R.build_ttm_snapshot(qs, [{**FY, "net_income": 2}], date(2025, 12, 28))
    r = R.compute_ratios(snap, price=10.0, market_cap=460.0)
    u = R.unusual_ratios(snap, r)
    assert r["payout_ratio"] == 250.0 and u["payout_ratio"]["denominator"] == 2 and "pe" not in u
