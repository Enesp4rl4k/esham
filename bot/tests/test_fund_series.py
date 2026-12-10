"""Fon aylık serisi: birleştirme, saklı ayın yeniden çekilmemesi, null işleme, akış işareti, engel (ağ yok; sahte istemci)."""
import json
from datetime import date

import pytest

from esham.jobs import fund_series as S
from esham.jobs import publish_funds as P
from esham.sources import tefas as T

TODAY = date(2026, 12, 11)


class FakeSizes:
    """date → {kod: {aum, units}}; ``blocked_on`` tarihte TefasBlocked."""

    def __init__(self, table, blocked_on=None):
        self.table, self.blocked_on, self.calls = table, blocked_on, []

    def __call__(self, d):
        self.calls.append(d.isoformat())
        if d.isoformat() == self.blocked_on:
            raise T.TefasBlocked("HTTP 429")
        return self.table.get(d.isoformat(), {})


def make_table(codes=("AAA", "BBB"), n=12):
    t = {}
    for i, d in enumerate(S.month_ends(TODAY, n)):
        t[d] = {c: {"aum": 1000.0 * (i + 1), "units": 100.0 + 10 * i} for c in codes}
    t[TODAY.isoformat()] = {c: {"aum": 99000.0, "units": 300.0} for c in codes}
    return t


def test_month_ends_are_previous_month_ends():
    me = S.month_ends(TODAY)
    assert len(me) == 12 and me[0] == "2025-12-31" and me[-1] == "2026-11-30"
    assert S.month_ends(date(2026, 3, 1), 2) == ["2026-01-31", "2026-02-28"]
    assert S.month_ends(date(2026, 1, 15), 1) == ["2025-12-31"]


def test_first_run_fetches_12_months_and_reuses_today_sizes():
    table = make_table()
    fx = FakeSizes(table)
    doc, calls = S.update_series(None, fx, TODAY, today_sizes=table[TODAY.isoformat()])
    assert calls == 12 and len(fx.calls) == 12 and TODAY.isoformat() not in fx.calls
    assert doc["dates"][-1] == "2026-12-11" and len(doc["dates"]) == 13
    assert doc["funds"]["AAA"]["aum"][0] == 1000 and doc["funds"]["AAA"]["shares"][-1] == 300


def test_stored_months_are_not_refetched_and_today_replaced():
    table = make_table()
    doc, _ = S.update_series(None, FakeSizes(table), TODAY, today_sizes=table[TODAY.isoformat()])
    fx = FakeSizes(table)
    later = date(2026, 12, 15)
    doc2, calls = S.update_series(doc, fx, later, today_sizes={"AAA": {"aum": 5.0, "units": 7.0}})
    assert calls == 0 and fx.calls == []
    assert doc2["dates"][-1] == "2026-12-15" and "2026-12-11" not in doc2["dates"]  # eski "bugün" noktası düşer
    assert doc2["funds"]["AAA"]["aum"][-1] == 5 and doc2["funds"]["AAA"]["aum"][0] == 1000
    assert doc2["funds"]["BBB"]["aum"][-1] is None  # yeni noktada yok → null, eskisi taşınmaz


def test_month_rollover_fetches_only_the_new_month_end():
    table = make_table()
    doc, _ = S.update_series(None, FakeSizes(table), TODAY, today_sizes=table[TODAY.isoformat()])
    table["2026-12-31"] = {"AAA": {"aum": 777.0, "units": 11.0}}
    fx = FakeSizes(table)
    doc2, calls = S.update_series(doc, fx, date(2027, 1, 5), today_sizes={})
    assert fx.calls == ["2026-12-31"] and calls == 1
    assert doc2["dates"][0] == "2026-01-31" and doc2["dates"][-1] == "2026-12-31" and len(doc2["dates"]) == 12  # 13 aylık pencereden eskisi düştü


def test_empty_response_not_stored_and_retried_next_run():
    table = make_table()
    del table["2026-05-31"]
    fx = FakeSizes(table)
    doc, _ = S.update_series(None, fx, TODAY, today_sizes=table[TODAY.isoformat()])
    assert "2026-05-31" not in doc["dates"]
    fx2 = FakeSizes(table)
    S.update_series(doc, fx2, TODAY, today_sizes=table[TODAY.isoformat()])
    assert fx2.calls == ["2026-05-31"]


def test_missing_fund_values_stay_null_never_interpolated():
    table = make_table()
    table["2026-06-30"] = {"AAA": {"aum": None, "units": None}}  # BBB bu ay yok, AAA boş
    doc, _ = S.update_series(None, FakeSizes(table), TODAY, today_sizes=table[TODAY.isoformat()])
    i = doc["dates"].index("2026-06-30")
    assert doc["funds"]["AAA"]["aum"][i] is None and doc["funds"]["BBB"]["shares"][i] is None
    assert doc["funds"]["AAA"]["aum"][i - 1] == 6000 and doc["funds"]["AAA"]["aum"][i + 1] == 8000


def test_block_stops_immediately_and_keeps_previous():
    table = make_table()
    gap = table.pop("2026-03-31")  # bu ay ilk koşuda boş döner → saklanmaz
    doc, _ = S.update_series(None, FakeSizes(table), TODAY, today_sizes=table[TODAY.isoformat()])
    table["2026-03-31"] = gap
    fx = FakeSizes(table, blocked_on="2026-03-31")
    doc2, calls = S.update_series(doc, fx, TODAY)  # eksik ay istenir → engel → bugünkü çağrı yapılmaz, yeniden deneme yok
    assert fx.calls == ["2026-03-31"] and calls == 1
    assert doc2["dates"] == doc["dates"] and doc2["funds"]["AAA"]["aum"] == doc["funds"]["AAA"]["aum"]


def test_flow_sign_and_nulls():
    dates = ["2026-10-31", "2026-11-30", "2026-12-11"]
    prices = [("2026-10-30", 2.0), ("2026-11-30", 3.0), ("2026-12-11", 4.0)]
    assert S.compute_flow(dates, [100, 110, 90], prices) == [None, 30, -80]  # giriş +, çıkış −
    assert S.compute_flow(dates, [100, None, 90], prices) == [None, None, None]
    assert S.compute_flow(dates, [100, 110, 90], []) == [None, None, None]  # fiyat serisi yok → hepsi null
    far = [("2026-10-01", 2.0)]
    assert S.compute_flow(dates, [100, 110, 90], far) == [None, None, None]  # fiyat tarihe 5 günden uzak → null


def test_price_at_uses_last_price_on_or_before_within_gap():
    p = [("2026-11-26", 5.0), ("2026-11-27", 6.0)]
    assert S.price_at(p, "2026-11-30") == 6.0  # hafta sonu → son iş günü (3 gün)
    assert S.price_at(p, "2026-12-05") is None  # 8 gün
    assert S.price_at(p, "2026-11-25") is None  # sonrası kullanılmaz


def test_apply_flows_only_for_funds_with_prices(tmp_path):
    table = make_table()
    doc, _ = S.update_series(None, FakeSizes(table), TODAY, today_sizes=table[TODAY.isoformat()])
    prices = {"AAA": [(d, 2.0) for d in doc["dates"]], "BBB": []}
    n = S.apply_flows(doc, lambda c: prices[c])
    assert n == 1 and "flow" not in doc["funds"]["BBB"]
    flow = doc["funds"]["AAA"]["flow"]
    assert flow[0] is None and flow[1] == round((110 - 100) * 2.0)
    assert flow[-1] == round((300 - 210) * 2.0)


def test_investors_history_dedup_cap_and_validation():
    doc = {"dates": ["2026-12-11"], "funds": {}}
    rows = [{"code": "AAA", "investors": 10, "detail_at": "2026-12-10T10:00:00+00:00"},
            {"code": "AAA", "investors": 12, "detail_at": "2026-12-10T22:00:00+00:00"},  # aynı gün → değiştirir
            {"code": "BBB", "investors": None, "detail_at": "2026-12-10"}, {"code": "CCC", "investors": 5, "detail_at": None}]
    assert S.append_investors(doc, rows) == 2
    assert doc["funds"]["AAA"]["investors_hist"] == [["2026-12-10", 12]] and "BBB" not in doc["funds"] and "CCC" not in doc["funds"]
    for i in range(450):
        S.append_investors(doc, [{"code": "AAA", "investors": i, "detail_at": f"2025-{1 + i // 40:02d}-{1 + i % 28:02d}T00:00:00+00:00"}])
    h = doc["funds"]["AAA"]["investors_hist"]
    assert len(h) <= S.MAX_HIST and [x[0] for x in h] == sorted(x[0] for x in h)


def test_refresh_series_writes_file(tmp_path):
    table = make_table()
    (tmp_path / "funds").mkdir()
    (tmp_path / "funds" / "AAA.json").write_text(json.dumps({"prices": [[d, 2.0] for d in table]}), encoding="utf-8")

    class C:  # fetch_sizes(client, "YAT", 7, d) → burada doğrudan tabloya bakan sahte istemci
        pass

    orig = T.fetch_sizes
    T.fetch_sizes = lambda client, ft, lb, d: table.get(d.isoformat(), {})
    try:
        st = S.refresh_series(C(), tmp_path, [{"code": "AAA", "investors": 42, "detail_at": "2026-12-10T00:00:00+00:00"}],
                              TODAY, table[TODAY.isoformat()], P._write)
    finally:
        T.fetch_sizes = orig
    doc = json.loads((tmp_path / S.SERIES_FILE).read_text(encoding="utf-8"))
    assert st["requests"] == 12 and st["with_flow"] == 1 and doc["funds"]["AAA"]["investors_hist"] == [["2026-12-10", 42]]
    assert "flow" in doc["funds"]["AAA"] and "flow" not in doc["funds"]["BBB"]


def test_fetch_fund_info_tefas_rank():
    class Cl:
        def __init__(self, row): self.row = row
        def post(self, m, b, retries=3): return [self.row]
    ok = T.fetch_fund_info(Cl({"sonFiyat": 1, "kategoriDerece": 360, "kategoriFonSay": 1310}), "X")
    assert ok["tefas_rank"] == {"rank": 360, "of": 1310}
    assert T.fetch_fund_info(Cl({"sonFiyat": 1, "kategoriDerece": 0, "kategoriFonSay": 10}), "X")["tefas_rank"] is None
    assert T.fetch_fund_info(Cl({"sonFiyat": 1, "kategoriDerece": 11, "kategoriFonSay": 10}), "X")["tefas_rank"] is None
    assert T.fetch_fund_info(Cl({"sonFiyat": 1}), "X")["tefas_rank"] is None
