"""Evren genişletme: KAP listesi ayrıştırma/kapsam, sektör eşlemesi, 110 eski satır, dönen bütçeli koşu, veri-yok listesi, medyan."""
from __future__ import annotations

import collections
import hashlib
import json
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from esham import universe as U
from esham import ratios as R
from esham.jobs import publish_stocks as PS
from esham.sector_map import SECTOR_MAP, map_sector
from esham.sources import bist_companies as BC
from esham.sources.financials import SourceBlocked

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------- liste ayrıştırma + kapsam (ağsız)

def _sector_payload() -> str:
    def main(oid: str, name: str) -> str:
        return json.dumps({"mainSectorName": name, "mainSectorOid": "m", "mainSectorNo": "008000.", "mkkMemberOid": oid,
                           "stockCode": "X", "title": "t", "kapTypes": ["IGS"]}, ensure_ascii=False)

    def sub(oid: str, name: str) -> str:
        return json.dumps({"sectorName": name, "sectorOid": "s", "sectorNo": "008000.001000.", "mkkMemberOid": oid,
                           "stockCode": "X", "title": "t", "kapTypes": ["IGS"]}, ensure_ascii=False)

    return "[" + ",".join([
        main("o1", "MALİ KURULUŞLAR"), sub("o1", "BANKALAR"),
        main("o2", "İMALAT"), sub("o2", "ANA METAL SANAYİ"),
        main("o3", "MALİ KURULUŞLAR"), sub("o3", "BANKALAR"),
        main("o4", "DİĞER"),  # alt sektörü yok → sector = sector_main
    ]) + "]"


def _market_block(no: int, name: str, items: list[dict], fin_no: str = "1") -> str:
    return json.dumps({"financialMarketOid": "f", "financialMarketNo": fin_no, "financialMarketName": "PİYASA",
                       "marketOid": "m", "marketNo": no, "marketName": name, "marketDetailContentList": items}, ensure_ascii=False)


def _it(code: str, oid: str | None, title: str = "X A.Ş.") -> dict:
    return {"stockCode": code, "title": title, "types": "IGS", "mkkMemberOid": oid, "fundOid": None if oid else "fon"}


def _market_payload() -> str:
    return "[" + ",".join([
        _market_block(1, "YILDIZ PAZAR", [_it("AAA", "o1"), _it("KRDMD", "o2")]),
        _market_block(2, "ANA PAZAR", [_it("BBB", "o3"), _it("KRDMA", "o2"), _it("KRDMB", "o2")]),
        _market_block(3, "ALT PAZAR", [_it("CCC", "o4")]),
        _market_block(18, "YAPILANDIRILMIŞ ÜRÜNLER VE FON PAZARI", [_it("WARR1", None), _it("GOLDX", None)]),  # varant/fon/sertifika
        _market_block(20, "GİRİŞİM SERMAYESİ PAZARI", [_it("VCFUND", None)]),
        _market_block(94, "KESİN ALIM SATIM PAZARI", [_it("DEBT1", "o9")], fin_no="2"),  # borçlanma aracı piyasası
        _market_block(1, "YILDIZ PAZAR", [_it("AAA", "o1")]),  # sayfada tekrar render edilen blok
    ]) + "]"


def test_parse_sectors_and_missing_sub_sector():
    sec = BC.parse_sectors(_sector_payload())
    assert sec["o1"] == {"sector_main": "MALİ KURULUŞLAR", "sector": "BANKALAR"}
    assert sec["o4"] == {"sector_main": "DİĞER", "sector": "DİĞER"}


def test_scope_filter_keeps_equity_markets_only():
    rows = BC.parse_markets(_market_payload())
    codes = {r["code"] for r in rows}
    assert {"AAA", "BBB", "CCC", "KRDMD", "KRDMA", "KRDMB"} == codes
    # varant / fon / sertifika / girişim sermayesi fonu / borçlanma aracı yok
    assert not codes & {"WARR1", "GOLDX", "VCFUND", "DEBT1"}
    assert sum(1 for r in rows if r["code"] == "AAA") == 1  # tekrar eden blok çift saymaz


def test_multi_class_keeps_top_market_code_and_flags_watch():
    sec = BC.parse_sectors(_sector_payload())
    out = {r["ticker"]: r for r in BC.build_rows(BC.parse_markets(_market_payload()), sec)}
    assert set(out) == {"AAA", "BBB", "CCC", "KRDMD"}
    assert out["KRDMD"]["other_codes"] == ["KRDMA", "KRDMB"] and out["KRDMD"]["market"] == "Yıldız Pazar"
    assert out["AAA"]["watch"] is False and out["BBB"]["watch"] is False
    assert out["CCC"]["watch"] is True and out["CCC"]["market"] == "Alt Pazar"


def test_company_without_sector_is_not_listed():
    rows = BC.build_rows(BC.parse_markets(_market_payload()), {})
    assert rows == []


def test_refresh_writes_dated_file_and_refuses_tiny_list(tmp_path, monkeypatch):
    big = {f"o{i}": {"sector_main": "İMALAT", "sector": "ANA METAL SANAYİ"} for i in range(400)}
    monkeypatch.setattr(BC, "parse_sectors", lambda _p: big)
    monkeypatch.setattr(BC, "parse_markets", lambda _p: [
        {"code": f"T{i:03d}", "title": "T A.Ş.", "oid": f"o{i}", "market_no": 2} for i in range(400)])
    monkeypatch.setattr(BC, "fetch_payload", lambda _u: "")
    path = tmp_path / "bist.json"
    assert BC.refresh(path) == 400
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["count"] == 400 and doc["source"] and doc["fetched_at"] and doc["rows"][0]["ticker"] == "T000"
    monkeypatch.setattr(BC, "parse_markets", lambda _p: [])
    small = tmp_path / "small.json"
    with pytest.raises(ValueError):
        BC.refresh(small)
    assert not small.exists()  # küçük listeyle dosya bozulmaz


# --------------------------------------------------------------------------- commit'li liste + sektör eşlemesi

def _committed() -> dict:
    return BC.load()


def test_committed_list_is_dated_sourced_and_equity_only():
    doc = _committed()
    assert doc["source"] and doc["fetched_at"][:4] == "2026" and doc["count"] == len(doc["rows"]) >= 600
    tickers = [r["ticker"] for r in doc["rows"]]
    assert len(tickers) == len(set(tickers))
    assert {r["market"] for r in doc["rows"]} <= {v[0] for v in BC.EQUITY_MARKETS.values()}
    assert all(r["watch"] == (r["market"] in {"Alt Pazar", "Yakın İzleme Pazarı", "Piyasa Öncesi İşlem Platformu"}) for r in doc["rows"])


def test_sector_mapping_is_total_for_committed_list():
    missing = {r["sector"] for r in _committed()["rows"]} - set(SECTOR_MAP)
    assert not missing, f"Eşlenmemiş KAP sektörü: {missing}"
    assert U._build()[1] == (), "Sektörü etikete çevrilemeyen şirket evrene alınmamış"
    assert map_sector("YOK BÖYLE SEKTÖR") is None


def test_every_label_has_three_companies_or_is_diger_or_legacy():
    legacy = {sector for _t, _n, sector, _f in U._RAW}
    counts = collections.Counter(u["sector"] for u in U.load_universe())
    for label, n in counts.items():
        assert n >= 3 or label.startswith("Diğer ") or label in legacy, f"{label}: {n} şirket"
    # eşlemenin ürettiği her etiket aynı bayrağı taşır (bir etiket hem finansal hem değil olamaz)
    flags: dict[str, set[bool]] = collections.defaultdict(set)
    for label, fin in SECTOR_MAP.values():
        flags[label].add(fin)
    assert all(len(v) == 1 for v in flags.values())


@pytest.mark.parametrize("kap_sector,financial", [
    ("BANKALAR", True), ("SİGORTA ŞİRKETLERİ", True), ("ARACI KURUMLAR", True),
    ("FİNANSAL KİRALAMA VE FAKTORİNG ŞİRKETLERİ", True), ("MENKUL KIYMET YATIRIM ORTAKLIKLARI", True),
    ("GİRİŞİM SERMAYESİ YATIRIM ORTAKLIKLARI", True), ("VARLIK YÖNETİM ŞİRKETLERİ", True),
    ("HOLDİNGLER VE YATIRIM ŞİRKETLERİ", False), ("GAYRİMENKUL YATIRIM ORTAKLIKLARI", False),
    ("KİRALAMA VE LEASING FAALİYETLERİ", False),
])
def test_financial_flag_decisions(kap_sector, financial):
    assert SECTOR_MAP[kap_sector][1] is financial


def test_legacy_110_rows_unchanged():
    assert len(U._RAW) == 110
    digest = hashlib.sha256(json.dumps(U._RAW, ensure_ascii=False).encode()).hexdigest()
    assert digest == "1377c79dc8fc57bb10868812a193dfe53fe257d22a5fddc3ba9651fec3da7cc4", "110 elle yazılmış satır değişmiş"
    uni = U.load_universe()
    for got, (t, name, sector, fin) in zip(uni[:110], U._RAW):
        assert (got["ticker"], got["name"], got["sector"], got["financial"]) == (t, name, sector, fin)
    assert len(uni) > 600 and len({u["ticker"] for u in uni}) == len(uni)
    assert U.is_financial("AKBNK") and not U.is_financial("KCHOL")


def test_display_name_turkish_title_case():
    assert U.display_name("AKBANK T.A.Ş.") == "Akbank"
    assert U.display_name("İŞ GİRİŞİM SERMAYESİ YATIRIM ORTAKLIĞI A.Ş.") == "İş Girişim Sermayesi Yatırım Ortaklığı"
    assert U.display_name("ACISELSAN ACIPAYAM SELÜLOZ SANAYİ VE TİCARET A.Ş.").endswith("Sanayi ve Ticaret")


# --------------------------------------------------------------------------- medyan

def _row(sector: str, v: float | None, **kw):
    return {"ticker": kw.pop("ticker", "T"), "sector": sector, "pe": v, "pb": v, "ev_sales": v, **kw}


def test_median_needs_three_eligible_values():
    rows = [_row("A", 1.0), _row("A", 2.0), _row("A", 3.0), _row("B", 5.0), _row("B", 7.0)]
    med = PS.sector_medians(rows)
    assert med["A"]["pe"] == 2.0 and med["A"]["ev_sales"] == 2.0
    assert "B" not in med  # yalnızca 2 değer → hiçbir anahtarda medyan yok


def test_median_excludes_stale_suspect_watch_and_missing():
    rows = [_row("A", 1.0), _row("A", 2.0), _row("A", 3.0, stale=True), _row("A", 4.0, suspect=True),
            _row("A", 5.0, watch=True), _row("A", None)]
    assert "A" not in PS.sector_medians(rows)  # geriye 2 uygun değer kalır
    assert PS.sector_medians(rows + [_row("A", 9.0)])["A"]["pe"] == 2.0


def test_median_excludes_annual_basis_ratio_but_keeps_the_rest_of_the_row():
    rows = [_row("A", 1.0), _row("A", 2.0), _row("A", 3.0), _row("A", 90.0, annual_ratios={"pe": "2025-12-31"})]
    med = PS.sector_medians(rows)["A"]
    assert med["pe"] == 2.0 and med["pb"] == 2.5  # PD/DD akım kalemine dayanmaz: satır onda kalır


def test_median_excludes_unusual_ratio_but_keeps_the_rest_of_the_row():
    rows = [_row("A", 1.0), _row("A", 2.0), _row("A", 3.0), _row("A", 90.0, unusual_ratios=["pe"])]
    med = PS.sector_medians(rows)["A"]
    assert med["pe"] == 2.0 and med["pb"] == 2.5


def test_row_unusual_fields_only_from_new_files_and_only_screener_keys():
    assert PS.row_unusual_fields({}) == {}
    assert PS.row_unusual_fields({"unusual": {}}) == {"unusual_ratios": []}
    assert PS.row_unusual_fields({"unusual": {"pe": {}, "interest_coverage": {}}}) == {"unusual_ratios": ["pe"]}


def test_recompute_flags_tiny_denominator_and_keeps_value(tmp_path, monkeypatch):
    stocks = [_mk_stock(t, pe=pe, market_cap=100) for t, pe in (("A", 4.0), ("B", 6.0), ("C", 8.0), ("D", 200.0))]  # D: net kâr 0,5 / özkaynak 100
    files = _recompute_dir(tmp_path, monkeypatch, stocks)
    PS.recompute_committed(tmp_path)
    after = files()
    uni = json.loads(after["universe.json"])
    by = {r["ticker"]: r for r in uni["stocks"]}
    assert by["D"]["pe"] == 200.0 and by["D"]["unusual_ratios"] == ["pe"] and by["A"]["unusual_ratios"] == []
    assert uni["sector_median"]["S"]["pe"] == 6.0  # D dahil olsaydı 7
    d = json.loads(after["stocks/D.json"])
    assert d["ratios"]["pe"] == 200.0 and d["unusual"]["pe"]["denominator"] == 0.5 and d["unusual"]["pe"]["numerator"] == 100


def test_web_net_income_floor_in_sync():
    import re

    ts = (Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "stock-page.ts").read_text(encoding="utf-8")
    assert float(re.search(r"MIN_NET_INCOME_TO_EQUITY = ([\d.]+);", ts).group(1)) == R.MIN_NET_INCOME_TO_EQUITY


def test_row_period_fields_only_from_new_files_and_only_screener_keys():
    assert PS.row_period_fields({"basis": "TTM"}) == {}  # eski dosya: satıra uydurma dönem yazılmaz
    s = {"basis": "yillik", "period": "2025-12-31", "annual_ratios": {"pe": "2025-12-31", "dso_days": "2025-12-31"}}
    assert PS.row_period_fields(s) == {"basis": "yillik", "period": "2025-12-31", "annual_ratios": {"pe": "2025-12-31"}}


def test_median_keys_include_new_ratios_and_rows_carry_them():
    for k in ("ev_sales", "p_sales", "net_debt_ebitda", "roic"):
        assert k in PS.MEDIAN_KEYS and k in PS.SCREENER_KEYS


# --------------------------------------------------------------------------- dönen bütçeli koşu

def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds")


def test_order_stalest_first_missing_first_and_cooldown():
    uni = [{"ticker": t} for t in ("NEW", "OLD", "MID", "FRESH", "DEAD", "DEAD2")]
    prev = {"OLD": {"updated_at": _iso(4)}, "MID": {"updated_at": _iso(2)}, "FRESH": {"updated_at": _iso(0.1)}}
    nodata = {"DEAD": {"last_try": (NOW - timedelta(days=2)).date().isoformat()},
              "DEAD2": {"last_try": (NOW - timedelta(days=8)).date().isoformat()}}
    order, cooling = PS.order_for_refresh(uni, prev, nodata, NOW)
    assert cooling == ["DEAD"]
    got = [u["ticker"] for u in order]
    assert "DEAD" not in got and got[0] == "NEW"  # satırsız hisse en eski
    assert got.index("OLD") < got.index("MID") < got.index("FRESH")
    assert got.index("DEAD2") < got.index("OLD")  # 8 gün önce denenmiş → yeniden denenir, eskiden başlar


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(PS, "DATA_DIR", tmp_path)
    monkeypatch.setattr(PS, "NODATA_PATH", tmp_path / "stocks-nodata.json")
    uni = [{"ticker": t, "name": t, "sector": "S", "financial": False, "watch": False}
           for t in ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")]
    monkeypatch.setattr(PS, "load_universe", lambda: uni)
    monkeypatch.setattr(PS, "_fetch_prices", lambda t: [["2026-12-01", 1.0]])
    calls: list[str] = []

    def fake_build(meta):
        t = meta["ticker"]
        calls.append(t)
        if t in dead:
            return None
        if t in blocked:
            raise SourceBlocked("429")
        return {"ticker": t, "name": t, "sector": "S", "financial": False, "price": 10.0, "as_of": "2026-09-30",
                "suspect": False, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "ratios": {"market_cap": 100, "pe": 5.0, "pb": 1.0}}

    dead: set[str] = set()
    blocked: set[str] = set()
    monkeypatch.setattr(PS, "build_stock", fake_build)
    return {"dir": tmp_path, "calls": calls, "dead": dead, "blocked": blocked}


def _seed(dir_: Path, rows: dict[str, str]) -> None:
    (dir_ / "universe.json").write_text(json.dumps({"updated_at": _iso(1), "stocks": [
        {"ticker": t, "name": t, "sector": "S", "financial": False, "updated_at": ts, "market_cap": 50, "pe": 4.0}
        for t, ts in rows.items()]}), encoding="utf-8")


def test_run_refreshes_stalest_first_within_ticker_budget_and_keeps_unreached(sandbox):
    now = datetime.now(timezone.utc)
    old = lambda d: (now - timedelta(days=d)).isoformat(timespec="seconds")  # noqa: E731
    _seed(sandbox["dir"], {"AAA": old(1), "BBB": old(4), "CCC": old(3), "DDD": old(2), "EEE": old(0.5), "FFF": old(0.2)})
    assert PS.run_stocks(workers=1, max_tickers=2) == 2
    assert sorted(sandbox["calls"]) == ["BBB", "CCC"]  # en eski iki satır
    rows = {r["ticker"]: r for r in json.loads((sandbox["dir"] / "universe.json").read_text(encoding="utf-8"))["stocks"]}
    assert set(rows) == {"AAA", "BBB", "CCC", "DDD", "EEE", "FFF"}  # ulaşılamayan satırlar düşmedi
    assert rows["AAA"]["updated_at"] == old(1) and rows["DDD"]["updated_at"] == old(2)  # eski damga korundu
    assert rows["BBB"]["updated_at"] > old(1)
    assert sorted(PS.last_report.skipped) == ["AAA", "DDD", "EEE", "FFF"]


def test_run_time_budget_skips_remaining_without_dropping_rows(sandbox, monkeypatch):
    _seed(sandbox["dir"], {t: _iso(1) for t in ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")})
    clock = iter([0.0] + [0.0] * 3 + [100.0] * 50)  # t0, ilk işler bütçe içinde, sonra süre dolmuş
    monkeypatch.setattr(PS, "time", types.SimpleNamespace(monotonic=lambda: next(clock)))
    n = PS.run_stocks(workers=1, budget_seconds=10)
    assert 0 < n < 6 and len(PS.last_report.skipped) == 6 - n
    rows = json.loads((sandbox["dir"] / "universe.json").read_text(encoding="utf-8"))["stocks"]
    assert len(rows) == 6


def test_no_data_ticker_is_recorded_not_published_and_retried_weekly(sandbox):
    sandbox["dead"].add("CCC")
    PS.run_stocks(workers=1)
    nd = json.loads((sandbox["dir"] / "stocks-nodata.json").read_text(encoding="utf-8"))["tickers"]
    assert set(nd) == {"CCC"} and nd["CCC"]["last_try"] and nd["CCC"]["since"] and nd["CCC"]["reason"]
    uni = json.loads((sandbox["dir"] / "universe.json").read_text(encoding="utf-8"))["stocks"]
    assert "CCC" not in {r["ticker"] for r in uni}  # satır yok → sayfa yok
    assert not (sandbox["dir"] / "stocks" / "CCC.json").exists()
    # ertesi gün: bekleme süresinde → denenmez
    sandbox["calls"].clear()
    PS.run_stocks(workers=1)
    assert "CCC" not in sandbox["calls"] and PS.last_report.cooling == ["CCC"]
    # 8 gün sonra: yeniden denenir ve bu kez alınırsa listeden çıkar
    doc = json.loads((sandbox["dir"] / "stocks-nodata.json").read_text(encoding="utf-8"))
    doc["tickers"]["CCC"]["last_try"] = (datetime.now(timezone.utc) - timedelta(days=8)).date().isoformat()
    (sandbox["dir"] / "stocks-nodata.json").write_text(json.dumps(doc), encoding="utf-8")
    sandbox["dead"].clear()
    sandbox["calls"].clear()
    PS.run_stocks(workers=1)
    assert "CCC" in sandbox["calls"]
    assert "CCC" not in json.loads((sandbox["dir"] / "stocks-nodata.json").read_text(encoding="utf-8"))["tickers"]


def test_previously_published_ticker_failing_is_not_moved_to_no_data(sandbox):
    _seed(sandbox["dir"], {"AAA": _iso(1)})
    sandbox["dead"].add("AAA")
    PS.run_stocks(workers=1)
    assert not (sandbox["dir"] / "stocks-nodata.json").exists() or "AAA" not in json.loads(
        (sandbox["dir"] / "stocks-nodata.json").read_text(encoding="utf-8"))["tickers"]
    rows = json.loads((sandbox["dir"] / "universe.json").read_text(encoding="utf-8"))["stocks"]
    assert "AAA" in {r["ticker"] for r in rows}  # son iyi satır korundu


def test_rate_limit_stops_run_and_marks_nothing_as_no_data(sandbox):
    sandbox["blocked"].update({"AAA", "BBB", "CCC", "DDD", "EEE", "FFF"})
    assert PS.run_stocks(workers=1) == 0
    assert PS.last_report.blocked and len(sandbox["calls"]) == 1  # ilk 429'da durur; ötekilere dokunmaz
    assert not (sandbox["dir"] / "stocks-nodata.json").exists()


def test_scheduled_default_flags_fit_ci_step():
    # CI adımı `stocks --workers 3` bayraksız çalışır: varsayılan bütçe kalan ~11 dk'ya sığmalı.
    assert 0 < PS.DEFAULT_BUDGET_SECONDS <= 540


@pytest.mark.parametrize("msg,blocked", [
    ("HTTP Error 401: ", True), ("HTTP Error 403: Forbidden", True), ("Too Many Requests. Rate limited.", True),
    ("Invalid Crumb", True), ("HTTP Error 404: Not Found", False), ("No data found, symbol may be delisted", False),
])
def test_yahoo_auth_and_rate_limit_errors_are_blocks_not_no_data(msg, blocked):
    from esham.sources.financials import is_rate_limited

    assert is_rate_limited(RuntimeError(msg)) is blocked


# =========================================================================== inceleme düzeltmeleri (tur 2)

def test_fx_block_raises_and_failure_is_never_cached(monkeypatch):
    import sys
    import types as _t

    from esham.sources import financials as F

    state = {"err": RuntimeError("HTTP Error 401: ")}

    class _T:
        def __init__(self, *_a, **_k): ...

        def history(self, **_k):
            if state["err"]:
                raise state["err"]
            import pandas as pd
            return pd.DataFrame({"Close": [30.0, 31.0]})

    monkeypatch.setitem(sys.modules, "yfinance", _t.SimpleNamespace(Ticker=_T))
    F._FX_CACHE.clear()
    with pytest.raises(SourceBlocked):
        F.fx_to_try("USD")
    assert "USD" not in F._FX_CACHE
    state["err"] = RuntimeError("some parse problem")  # engel değil: None döner ama önbelleğe ALINMAZ
    assert F.fx_to_try("USD") is None and "USD" not in F._FX_CACHE
    state["err"] = None
    assert F.fx_to_try("USD") == 31.0 and F._FX_CACHE["USD"] == 31.0
    F._FX_CACHE.clear()


@pytest.mark.parametrize("n,attempted,blocked,code", [
    (0, 0, "429", 1),     # tamamen engelli koşu: kırmızı
    (0, 5, None, 1),      # denenip hiçbiri alınamadı
    (0, 0, None, None),   # denenecek hisse yok: hata değil
    (120, 130, "401", None),  # kısmi ilerleme commit'lenmeli: çıkış 0
])
def test_stocks_command_exit_codes(monkeypatch, capsys, n, attempted, blocked, code):
    import argparse

    from esham import main as M

    monkeypatch.setattr(PS, "run_stocks", lambda **_k: n)
    PS.last_report = PS.RunReport(attempted=attempted, blocked=blocked)
    args = argparse.Namespace(tickers=None, workers=3, no_prices=False, max_tickers=None, budget_seconds=None)
    if code is None:
        M._cmd_stocks(args)
    else:
        with pytest.raises(SystemExit) as e:
            M._cmd_stocks(args)
        assert e.value.code == code
    assert ("::warning" in capsys.readouterr().out) is bool(blocked)


def test_stale_threshold_exceeds_worst_rotation_interval_and_failing_ticker_does_not_starve():
    from esham.freshness import FUND_ROW_STALE_HOURS, STOCK_ROW_STALE_HOURS

    n, cap = 626, PS.DEFAULT_MAX_TICKERS
    uni = [{"ticker": f"T{i:03d}"} for i in range(n)]
    start = datetime(2026, 12, 7, 15, 45, tzinfo=timezone.utc)  # Pazartesi
    missed = {start + timedelta(days=14)}  # bir Pazartesi koşusu kaçtı

    def simulate(missed_runs, failing):
        rows = {u["ticker"]: {"updated_at": (start - timedelta(days=1)).isoformat()} for u in uni}
        worst, attempts = 0.0, collections.Counter()
        for day in range(70):
            now = start + timedelta(days=day)
            if day >= 14:  # ısınma sonrası: koşudan hemen ÖNCEKİ yaş (hafta sonu dahil her gün) en kötü andır
                ages = [(now - datetime.fromisoformat(r["updated_at"])).total_seconds() / 3600
                        for t, r in rows.items() if t not in failing]
                worst = max(worst, max(ages))
            if now.weekday() >= 5 or now in missed_runs:
                continue
            order, _cool = PS.order_for_refresh(uni, rows, {}, now)
            for u in order[:cap]:
                t = u["ticker"]
                attempts[t] += 1
                if t in failing:
                    rows[t]["last_fail"] = now.isoformat()
                else:
                    rows[t] = {"updated_at": now.isoformat()}
        return worst, attempts

    worst, attempts = simulate(missed, {"T000"})
    assert worst < STOCK_ROW_STALE_HOURS, f"en yaşlı satır {worst:.0f} sa >= eşik {STOCK_ROW_STALE_HOURS}"
    assert STOCK_ROW_STALE_HOURS - worst >= 24  # en az bir günlük pay
    nominal, _ = simulate(set(), {"T000"})
    assert nominal <= 96
    assert attempts["T000"] <= 70 // PS.FAIL_BACKOFF_DAYS + 2  # hep başarısız hisse her koşuda slot yemez
    assert FUND_ROW_STALE_HOURS == 120  # fon eşiği gevşemedi


def test_web_threshold_in_sync():
    import re

    from esham.freshness import STOCK_ROW_STALE_HOURS

    ts = (Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "programmatic.ts").read_text(encoding="utf-8")
    assert int(re.search(r"STALE_ROW_HOURS = (\d+);", ts).group(1)) == STOCK_ROW_STALE_HOURS


def test_outlier_flags_make_absurd_values_suspect_without_touching_values():
    from esham import ratios as R

    assert "oran_asiri_deger" in R.SUSPECT_FLAGS
    cases = [{"net_margin": -1324438.0}, {"net_margin": 5830.0}, {"pe": 9070.0}, {"ev_ebitda": 485.0}, {"pb": 50.7}]
    for ratios in cases:
        before = dict(ratios)
        assert "oran_asiri_deger" in R.outlier_flags(ratios, None, "TRY")
        assert ratios == before
    sane = {"net_margin": 45.0, "pe": 120.0, "ev_ebitda": 60.0, "pb": 12.0}
    assert "oran_asiri_deger" not in R.outlier_flags(sane, None, "TRY")


def _mk_stock(t, sector="S", **ratios):
    """Tabloları F/K = ``pe``, PD/DD = 1, net marj = %10 veren hisse dosyası."""
    keep = R.FLOW_KEYS + R.STOCK_KEYS
    quarterly = [{"date": d, **dict.fromkeys(keep), "net_income": 25 / ratios["pe"], "revenue": 250 / ratios["pe"], "equity": 100}
                 for d in RECENT_QUARTERS]
    return {"quarterly": quarterly, "annual": [], "price": 1.0, "fx_to_try": 1.0,
            "ticker": t, "name": t, "sector": sector, "financial": False, "currency": "TRY", "quality": [], "suspect": False,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ratios": ratios}


def _quarter_ends(today):
    y, qn = today.year, (today.month - 1) // 3
    ends = [f"{y - 1}-03-31", f"{y - 1}-06-30", f"{y - 1}-09-30", f"{y - 1}-12-31", f"{y}-03-31", f"{y}-06-30", f"{y}-09-30"]
    return ends[qn:qn + 4]


RECENT_QUARTERS = _quarter_ends(datetime.now(timezone.utc).date())


def _recompute_dir(tmp_path, monkeypatch, stocks):
    monkeypatch.setattr(PS, "load_universe", lambda: [
        {"ticker": s["ticker"], "name": s["ticker"], "sector": "S", "financial": False, "watch": False, "market": "Ana Pazar"} for s in stocks])
    (tmp_path / "stocks").mkdir()
    for s in stocks:
        (tmp_path / "stocks" / f"{s['ticker']}.json").write_text(json.dumps(s), encoding="utf-8")
    rows = [{"ticker": s["ticker"], "sector": "S", "updated_at": s["updated_at"], "market_cap": 100, "pe": 99.0} for s in stocks]
    (tmp_path / "universe.json").write_text(json.dumps({"count": len(rows), "sector_median": {}, "stocks": rows}), encoding="utf-8")
    return lambda: {p.relative_to(tmp_path).as_posix(): p.read_bytes() for p in tmp_path.rglob("*.json")}


def test_recompute_rebuilds_from_stored_tables_and_is_idempotent(tmp_path, monkeypatch):
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    ends = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
    old = _mk_stock("A", pe=8.0, market_cap=100, dividend_yield=3.21)
    old["quarterly"] = [{**p, "date": d, "ebit": 5.0} for p, d in zip(old["quarterly"], ends)]
    old["annual"] = [{"date": "2025-12-31", "net_income": 10.0, "ebit": 30.0, "interest_expense": -6.0, "dividends_paid": -2.0}]
    old["ratios"].update(interest_coverage=3.33, pe=1.0)  # eski kural: TTM FVÖK ÷ yıllık faiz
    old["quality"] = ["kap_eski", "ttm_yok_yillik_kullanildi", "pe_yahoo_farkli"]
    bare = {k: v for k, v in _mk_stock("B", pe=5.0, market_cap=50).items() if k not in ("quarterly", "annual")}
    files = _recompute_dir(tmp_path, monkeypatch, [old, bare])
    before = files()

    dry = PS.recompute_committed(tmp_path, now, dry_run=True)
    assert files() == before and dry["changed"] == 1 and dry["universe_changed"] and dry["untouched"] == ["B"]

    assert PS.recompute_committed(tmp_path, now) == dry
    after = files()
    assert after["stocks/B.json"] == before["stocks/B.json"]
    s = json.loads(after["stocks/A.json"])
    assert s["basis"] == "TTM" and s["period"] == "2026-09-30" and s["ratios"]["pe"] == 8.0
    assert s["ratios"]["interest_coverage"] == 5.0 and s["ratios"]["payout_ratio"] == 20.0
    assert s["annual_ratios"] == {"interest_coverage": "2025-12-31", "payout_ratio": "2025-12-31"}
    assert s["ttm"]["net_income"] == 12.5 and not [k for k in s["ttm"] if k.startswith("_")]
    assert s["flow_periods"]["interest_expense"] == {"basis": "yillik", "period": "2025-12-31"}
    for k in ("updated_at", "price", "quarterly", "annual"):
        assert s[k] == old[k]
    assert s["ratios"]["dividend_yield"] == 3.21 and s["ratios"]["market_cap"] == 100
    assert "kap_eski" in s["quality"] and "pe_yahoo_farkli" in s["quality"] and "ttm_yok_yillik_kullanildi" not in s["quality"]
    by = {r["ticker"]: r for r in json.loads(after["universe.json"])["stocks"]}
    assert by["A"]["pe"] == 8.0 and by["A"]["basis"] == "TTM" and by["B"]["pe"] == 99.0

    again = PS.recompute_committed(tmp_path, now)
    assert files() == after and again["changed"] == 0 and again["universe_changed"] is False


def test_recompute_uses_reporting_currency_for_multiples():
    s = {**_mk_stock("E", pe=10.0, market_cap=5000), "currency": "EUR", "fx_to_try": 50.0}
    r = PS.recompute_stock(s, datetime.now(timezone.utc).date())["ratios"]
    assert r["pe"] == 10.0 and r["market_cap"] == 5000  # 5000 TL ÷ 50 = 100 EUR
    assert PS.recompute_stock({**s, "fx_to_try": None, "price": None}, datetime.now(timezone.utc).date())["ratios"]["pe"] is None


def test_stocks_recompute_command(monkeypatch, capsys):
    from esham import main as M

    seen = []
    monkeypatch.setattr(PS, "recompute_committed", lambda dry_run: seen.append(dry_run) or {
        "rows": 3, "changed": 2, "universe_changed": True, "suspect": 0, "newly_suspect": 0, "stale": 0, "untouched": ["ZZZ"]})
    monkeypatch.setattr("sys.argv", ["esham", "stocks-recompute", "--dry-run"])
    M.main()
    out = capsys.readouterr().out
    assert seen == [True] and "2 / 3" in out and "ZZZ" in out and "hiçbir dosya yazılmadı" in out


def test_recompute_committed_flags_suspects_and_rebuilds_medians(tmp_path, monkeypatch):
    monkeypatch.setattr(PS, "load_universe", lambda: [
        {"ticker": t, "name": f"N{t}", "sector": "S", "financial": False, "watch": t == "W", "market": "Alt Pazar" if t == "W" else "Ana Pazar"}
        for t in ("A", "B", "C", "D", "W")])
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    vals = {"A": 4.0, "B": 6.0, "C": 8.0, "D": 9000.0, "W": 3.0}
    (tmp_path / "stocks").mkdir()
    rows = []
    for t, pe in vals.items():
        s = _mk_stock(t, pe=pe, pb=1.0, net_margin=10.0, market_cap=100)
        (tmp_path / "stocks" / f"{t}.json").write_text(json.dumps(s), encoding="utf-8")
        rows.append({"ticker": t, "name": "x", "sector": "S", "financial": False, "updated_at": now, "suspect": False,
                     "stale": True, "pe": pe, "pb": 1.0, "market_cap": 100})
    (tmp_path / "universe.json").write_text(json.dumps({"updated_at": now, "count": 5, "sector_median": {}, "stocks": rows}), encoding="utf-8")
    summary = PS.recompute_committed(tmp_path)
    assert summary["suspect"] == 1 and summary["newly_suspect"] == 1 and summary["stale"] == 0
    uni = json.loads((tmp_path / "universe.json").read_text(encoding="utf-8"))
    by = {r["ticker"]: r for r in uni["stocks"]}
    assert by["D"]["suspect"] is True and by["D"]["pe"] == 9000.0  # ham değer değişmedi
    assert by["W"]["watch"] is True and by["W"]["market"] == "Alt Pazar" and by["A"]["name"] == "NA"
    assert uni["sector_median"]["S"]["pe"] == 6.0  # yalnız A, B, C (D şüpheli, W watch)
    st = json.loads((tmp_path / "stocks" / "D.json").read_text(encoding="utf-8"))
    assert st["suspect"] and "oran_asiri_deger" in st["quality"] and st["sector_median"]["pe"] == 6.0


def test_legacy_watch_rows_carry_market_segment():
    by = {u["ticker"]: u for u in U.load_universe()}
    for t in ("QNBTR", "GLBMD", "KONTR"):
        assert by[t]["watch"] is True and by[t]["market"] in ("Alt Pazar", "Yakın İzleme Pazarı", "Piyasa Öncesi İşlem Platformu")
    assert by["THYAO"]["watch"] is False and by["THYAO"]["market"] == "Yıldız Pazar"


def test_committed_rows_absurd_values_are_suspect_and_markets_present():
    uni = json.loads((PS.DATA_DIR / "universe.json").read_text(encoding="utf-8"))
    for r in uni["stocks"]:
        absurd = (abs(r.get("net_margin") or 0) > 500 or (r.get("pe") or 0) > 300 or (r.get("ev_ebitda") or 0) > 200 or (r.get("pb") or 0) > 50)
        assert not absurd or r["suspect"], r["ticker"]
        assert r.get("market"), r["ticker"]
        assert r["watch"] is (r["market"] in ("Alt Pazar", "Yakın İzleme Pazarı", "Piyasa Öncesi İşlem Platformu"))


def test_run_writes_incrementally_and_survives_mid_run_abort(sandbox, monkeypatch):
    monkeypatch.setattr(PS, "BATCH_SIZE", 2)
    uni = [{"ticker": f"X{i}", "name": f"X{i}", "sector": "S", "financial": False, "watch": False} for i in range(6)]
    monkeypatch.setattr(PS, "load_universe", lambda: uni)
    real = PS.build_stock

    def boom(meta):
        if meta["ticker"] == "X4":
            raise KeyboardInterrupt  # adım zaman aşımı / çökme benzetimi (3. partide)
        return real(meta)

    monkeypatch.setattr(PS, "build_stock", boom)
    with pytest.raises(KeyboardInterrupt):
        PS.run_stocks(workers=1)
    doc = json.loads((sandbox["dir"] / "universe.json").read_text(encoding="utf-8"))  # geçerli JSON
    assert {r["ticker"] for r in doc["stocks"]} == {"X0", "X1", "X2", "X3"}
    assert all((sandbox["dir"] / "stocks" / f"X{i}.json").exists() for i in range(4))
    assert not list(sandbox["dir"].rglob("*.tmp"))


def test_unexpected_error_is_not_no_data_and_does_not_stop_run(sandbox, monkeypatch):
    real = PS.build_stock
    monkeypatch.setattr(PS, "build_stock", lambda m: (_ for _ in ()).throw(ValueError("bug")) if m["ticker"] == "CCC" else real(m))
    assert PS.run_stocks(workers=1) == 5
    assert PS.last_report.errors == ["CCC"]
    assert not (sandbox["dir"] / "stocks-nodata.json").exists()


def test_failing_published_ticker_backs_off_then_retries(sandbox):
    _seed(sandbox["dir"], {"AAA": _iso(3)})
    sandbox["dead"].add("AAA")
    PS.run_stocks(workers=1)  # AAA alınamadı → last_fail damgası; diğerleri alındı
    rows = {r["ticker"]: r for r in json.loads((sandbox["dir"] / "universe.json").read_text(encoding="utf-8"))["stocks"]}
    assert rows["AAA"].get("last_fail") and rows["AAA"]["updated_at"] == _iso(3).replace("+00:00", "+00:00") or rows["AAA"]["last_fail"]
    sandbox["calls"].clear()
    PS.run_stocks(workers=1)
    assert "AAA" not in sandbox["calls"] and "AAA" in PS.last_report.cooling  # geri çekilmede
    now = datetime.now(timezone.utc)
    assert PS.in_fail_backoff({"last_fail": (now - timedelta(days=PS.FAIL_BACKOFF_DAYS + 1)).isoformat()}, now) is False


def test_nodata_retry_now_is_due_immediately_and_unknown_tickers_are_pruned(sandbox):
    today = datetime.now(timezone.utc).date().isoformat()
    PS.save_nodata({"CCC": {"since": today, "last_try": today, "reason": "x", "retry_now": True},
                    "GONE": {"since": today, "last_try": today, "reason": "x"}}, datetime.now(timezone.utc))
    PS.run_stocks(workers=1)
    assert "CCC" in sandbox["calls"]  # bugün denenmiş olsa da retry_now → hemen
    assert "GONE" not in PS.load_nodata()  # evrende olmayan girdi atıldı
    assert "CCC" not in PS.load_nodata()  # alındı → listeden çıktı


# Canlı stocks-nodata.json'a bakan test kaldırıldı: bot ``retry_now``'ı yeniden denedikten sonra yasal olarak siler.
# Davranış fikstürlü testlerle kapsanır: test_nodata_retry_now_is_due_immediately_and_unknown_tickers_are_pruned
# (retry_now hemen denenir, alınınca listeden çıkar, bilinmeyen girdi atılır) ve
# test_no_data_ticker_is_recorded_not_published_and_retried_weekly (yeni girdi since/last_try/reason ile yazılır,
# bekleme süresinde denenmez, 8 gün sonra yeniden denenir).


@pytest.mark.parametrize("title,expected", [
    ("QUA GRANITE HAYAL YAPI VE ÜRÜNLERİ SANAYİ TİCARET A.Ş.", "QUA Granite Hayal Yapı ve Ürünleri Sanayi Ticaret"),
    ("GSD DENİZCİLİK GAYRİMENKUL İNŞAAT SANAYİ VE TİCARET A.Ş.", "GSD Denizcilik Gayrimenkul İnşaat Sanayi ve Ticaret"),
    ("A.V.O.D. KURUTULMUŞ GIDA VE TARIM ÜRÜNLERİ A.Ş.", "A.V.O.D. Kurutulmuş Gıda ve Tarım Ürünleri"),
    ("ISITMA VE YALITIM A.Ş.", "Isıtma ve Yalıtım"),
    ("ACISELSAN ACIPAYAM SELÜLOZ SANAYİ VE TİCARET A.Ş.", "Acıselsan Acıpayam Selüloz Sanayi ve Ticaret"),
])
def test_display_name_keeps_acronyms_and_foreign_words(title, expected):
    assert U.display_name(title) == expected


def test_display_names_are_not_truncated_or_mangled_in_universe():
    for u in U.load_universe()[110:]:
        assert u["name"] and not u["name"].endswith(("A.Ş.", "A.Ş")), u["ticker"]
