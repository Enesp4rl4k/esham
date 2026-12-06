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
