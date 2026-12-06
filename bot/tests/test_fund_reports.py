"""Haftalık/aylık fon raporları: getiri hesabı, tatil haftası, eksik veri, bayat/ince veri iptali, net giriş-çıkış
yalnız iki anlık görüntü varsa, tarafsız dil, dosya adı/şema, anlık görüntü budama ve CLI --dry-run.

Sabit veri: Cuma 2026-11-06 resmî tatil (fiyat yok). Eylül sonu 2026-09-30, ekim sonu 2026-10-30.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from esham.config import settings
from esham.formatting import TR_TZ
from esham.guardrails import validate_report
from esham.jobs import fund_history as H
from esham.jobs import fund_reports as FR
from esham.neutral import REPORT_SCHEMA_VERSION, find_banned

NOW = datetime(2026, 11, 7, 9, 0, tzinfo=TR_TZ)  # Cumartesi sabahı
UPDATED = "2026-11-07T06:00:00+03:00"

# kod: (kategori, ekim sonu fiyatı 30.10, 05.11 fiyatı, 30.09 fiyatı, pay adedi 30.10, pay adedi 05.11, yatırımcı 30.10, 05.11)
# Her fon diğer günlerde 100'dür; getiri = bitiş/başlangıç.
FUNDS = {
    "AAA": ("Hisse", 100.0, 110.0, 100.0, 1000.0, 1500.0, 100, 120),   # hafta +%10,00
    "BBB": ("Hisse", 100.0, 105.0, 100.0, 2000.0, 1500.0, 200, 180),   # +%5,00
    "CCC": ("Hisse", 100.0, 95.0, 100.0, 3000.0, 3000.0, 300, 300),    # -%5,00
    "DDD": ("Hisse", 100.0, 100.0, 100.0, 1000.0, 1000.0, 50, 50),     # %0,00
    "EEE": ("Borç", 100.0, 102.0, 100.0, 500.0, 600.0, 10, 11),        # +%2,00
    "FFF": ("Borç", 100.0, 101.0, 100.0, 500.0, 500.0, 10, 10),        # +%1,00
    "GGG": ("Borç", 100.0, 99.0, 100.0, 500.0, 400.0, 10, 9),          # -%1,00
    "HHH": ("Tek", 100.0, 103.0, 100.0, 100.0, 100.0, 5, 5),           # 2'den az fonlu kategori
}


@pytest.fixture(autouse=True)
def _fixture_holiday(monkeypatch):
    """Sabit verideki 06.11.2026 tatili gerçek tabloda yok; yalnız testler için tabloya eklenir."""
    monkeypatch.setitem(FR.HOLIDAYS, date(2026, 11, 6), "Test tatili")


def _weekdays(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5 and d != date(2026, 11, 6):  # 06.11 tatil
            yield d
        d += timedelta(days=1)


def _build(tmp_path: Path, *, drop_end: tuple[str, ...] = (), drop_start: tuple[str, ...] = (), last: date = date(2026, 11, 5),
           oct_prices: dict[str, float] | None = None, updated: str = UPDATED) -> Path:
    """Veri klasörü: evren + fon dosyaları. ``drop_end``: dönem sonu fiyatı olmayan, ``drop_start``: başı olmayan fonlar."""
    data = tmp_path / "data"
    (data / "funds").mkdir(parents=True)
    rows = []
    for k, (cat, p_oct, p_nov, p_sep, *_rest) in FUNDS.items():
        series = []
        for d in _weekdays(date(2026, 9, 28), last):
            iso = d.isoformat()
            price = 100.0
            if iso == "2026-10-30":
                price = (oct_prices or {}).get(k, p_oct)
            if iso == "2026-11-05":
                price = p_nov
            if k in drop_end and iso == "2026-11-05":
                continue
            if k in drop_start and iso < "2026-11-02":
                continue
            series.append([iso, price])
        (data / "funds" / f"{k}.json").write_text(json.dumps({"code": k, "prices": series}), encoding="utf-8")
        rows.append({"code": k, "name": f"{k} PORTFÖY FONU", "category": cat, "aum": 2.5e9, "as_of": last.isoformat(), "investors": 10})
    (data / "universe-funds.json").write_text(json.dumps({"updated_at": updated, "funds": rows}), encoding="utf-8")
    return data


def _snap(data: Path, with_start: bool = True, with_end: bool = True) -> None:
    for day, idx, flag in (("2026-10-30", 4, with_start), ("2026-11-05", 5, with_end)):
        if not flag:
            continue
        funds = {k: {"units": v[idx], "investors": v[idx + 2], "aum": 1e9, "price": 100.0} for k, v in FUNDS.items()}
        (data / H.HISTORY_DIRNAME).mkdir(exist_ok=True)
        (data / H.HISTORY_DIRNAME / f"{day}.json").write_text(json.dumps({"date": day, "funds": funds}), encoding="utf-8")


def _weekly(data: Path, now=NOW):
    d = FR.load_fund_data(data)
    return FR.build_report(FR.weekly_period(date(2026, 11, 5)), d, H.load_snapshots(data), now)


# --------------------------------------------------------------- getiri / tatil haftası
def test_holiday_week_uses_dates_not_row_counts(tmp_path):
    rep = _weekly(_build(tmp_path))
    assert rep is not None
    # Cuma 06.11 tatil: bitiş Perşembe 05.11, başlangıç dönemden önceki son işlem günü 30.10
    assert (rep.start, rep.end) == ("2026-10-30", "2026-11-05")
    assert "30.10.2026" in rep.body and "05.11.2026" in rep.body and "Dönemde resmî tatil: 06.11.2026 (Test tatili)" in rep.body
    assert rep.title == "Haftalık Fon Raporu — 2 – 5 Kasım 2026 haftası"
    assert "| 1 | [AAA](/fon/AAA) | AAA PORTFÖY FONU | Hisse | +%10,00 |" in rep.body
    assert "-%5,00" in rep.body  # CCC


def test_weekly_figures_are_exactly_the_fixture_derived_ones(tmp_path):
    rep = _weekly(_build(tmp_path))
    returns = {"+%10,00", "+%5,00", "-%5,00", "%0,00", "+%2,00", "+%1,00", "-%1,00", "+%3,00"}
    medians = {"+%2,50", "+%1,00", "+%1,50"}  # Hisse, Borç, tüm fonlar
    found = set(re.findall(r"[+-]?%\d+,\d+", rep.body))
    assert len(found) >= 8 and found <= returns | medians, found - returns - medians
    assert rep.stats["covered"] == 8 and rep.stats["total"] == 8


def test_median_value_exact(tmp_path):
    rep = _weekly(_build(tmp_path))
    # sıralı: -5,-1,0,1,2,3,5,10 -> medyan (1+2)/2 = 1,5
    assert rep.stats["median"] == pytest.approx(1.5)
    assert "medyan getiri +%1,50" in rep.summary


def test_missing_end_price_and_new_fund_left_out_and_counted(tmp_path):
    rep = _weekly(_build(tmp_path, drop_end=("GGG",), drop_start=("HHH",)))
    assert rep is not None
    assert "Verisi eksik: 2 fon (GGG, HHH)" in rep.body
    assert rep.stats["covered"] == 6 and rep.stats["total"] == 8
    assert "[GGG](/fon/GGG)" not in rep.body and "[HHH](/fon/HHH)" not in rep.body


def test_category_table_needs_three_funds_and_has_best_worst(tmp_path):
    rep = _weekly(_build(tmp_path))
    assert "| Hisse | 4 | +%2,50 |" in rep.body  # 10,5,0,-5 -> medyan 2,5
    assert "| Borç | 3 | +%1,00 |" in rep.body
    assert "| Tek | 1 |" not in rep.body
    hisse = next(l for l in rep.body.splitlines() if l.startswith("| Hisse |"))
    assert "[AAA](/fon/AAA) AAA PORTFÖY FONU (+%10,00)" in hisse and "[CCC](/fon/CCC) CCC PORTFÖY FONU (-%5,00)" in hisse


# --------------------------------------------------------------- aylık
def test_monthly_is_calendar_month_first_to_last_trading_day(tmp_path):
    data = _build(tmp_path, oct_prices={"AAA": 114.0, "BBB": 90.0})
    d = FR.load_fund_data(data)
    rep = FR.build_report(FR.monthly_period(2026, 10), d, {}, datetime(2026, 11, 2, 9, 0, tzinfo=TR_TZ))
    assert rep is not None
    assert (rep.start, rep.end) == ("2026-09-30", "2026-10-30")
    assert rep.title == "Aylık Fon Raporu — Ekim 2026"
    assert "+%14,00" in rep.body and "-%10,00" in rep.body
    assert "dönemin ilk işlem günü 01.10.2026" in rep.body and "son işlem günü 30.10.2026" in rep.body
    assert rep.slug_base == "fon-aylik-2026-10"
    assert "kıyası bu raporda yok" in rep.body and "12 aylık" in rep.body  # eşleşmeyen kıyas yazılmaz


# --------------------------------------------------------------- net giriş-çıkış
def test_flows_only_when_both_snapshots_exist(tmp_path):
    data = _build(tmp_path)
    assert "Net giriş ve çıkış" not in _weekly(data).body
    assert "Pay adedi geçmişi henüz birikmedi" in _weekly(data).body

    _snap(data, with_start=False)
    body = _weekly(data).body
    assert "## Net giriş ve çıkış" not in body and "0/8" in body

    _snap(data)
    rep = _weekly(data)
    assert "## Net giriş ve çıkış" in rep.body
    # AAA: (1500-1000) x 110 = 55.000 TL; BBB: (1500-2000) x 105 = -52.500 TL; yatırımcı +20 / -20
    assert "| [AAA](/fon/AAA) | AAA PORTFÖY FONU | +55.000 TL | +500 | +20 |" in rep.body
    assert "| [BBB](/fon/BBB) | BBB PORTFÖY FONU | -52.500 TL | -500 | -20 |" in rep.body
    assert rep.stats["flows"] == 8


def test_flows_need_enough_funds_with_both_snapshots(tmp_path):
    data = _build(tmp_path)
    _snap(data)
    f = data / H.HISTORY_DIRNAME / "2026-10-30.json"
    doc = json.loads(f.read_text(encoding="utf-8"))
    for k in list(doc["funds"])[:5]:
        del doc["funds"][k]
    f.write_text(json.dumps(doc), encoding="utf-8")
    assert "## Net giriş ve çıkış" not in _weekly(data).body


# --------------------------------------------------------------- iptal kuralları
def test_cancel_when_data_is_stale(tmp_path):
    # veri çarşamba 04.11'de bitiyor, perşembe/cuma fiyatı yok ve veri o günden sonra yenilenmemiş -> bayat
    data = _build(tmp_path, last=date(2026, 11, 4), updated="2026-11-04T19:30:00+03:00")
    assert _weekly(data, now=datetime(2026, 11, 5, 9, 0, tzinfo=TR_TZ)) is None
    # veri yaşlı (7 günden eski) -> bayat
    assert _weekly(_build(tmp_path / "b"), now=datetime(2026, 11, 20, 9, 0, tzinfo=TR_TZ)) is None


def test_cancel_when_coverage_is_thin(tmp_path):
    data = _build(tmp_path, drop_end=("AAA", "BBB", "CCC", "DDD"))  # 4/8 = %50 < %60
    assert _weekly(data) is None


def test_cancel_without_data(tmp_path):
    assert FR.load_fund_data(tmp_path / "yok") is None


def test_no_prior_trading_day_means_no_report(tmp_path):
    d = FR.load_fund_data(_build(tmp_path))
    assert FR.build_report(FR.monthly_period(2026, 9), d, {}, NOW) is None  # Eylül öncesi fiyat yok


# --------------------------------------------------------------- dil
def test_neutral_language_and_required_statements(tmp_path):
    data = _build(tmp_path)
    _snap(data)
    rep = _weekly(data)
    text = f"{rep.title}\n{rep.summary}\n{rep.body}"
    assert find_banned(text) == []
    assert validate_report(rep.title, rep.summary, rep.body) == []
    for must in ("TEFAS (Takasbank)", "en büyük 8 fon", "garantisi değildir", "yatırım tavsiyesi değildir", "Veri tarihi: 05.11.2026"):
        assert must in rep.body
    for banned in ("fırsat", "kazandır", "alın", "satın", "tavsiye ederiz"):
        assert banned not in text.lower()


# --------------------------------------------------------------- dosya / şema / dry-run
def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_dry_run_writes_only_to_out_dir_with_schema_slug_filename(tmp_path):
    data = _build(tmp_path)
    out = tmp_path / "out"
    before_data = _tree(data)
    content_before = sorted(p.name for p in settings.content_dir.glob("*")) if settings.content_dir.exists() else []
    slug = FR.run_fund_weekly_report(False, dry_run=True, out_dir=out, week_of=date(2026, 11, 5), data_dir=data, now=NOW)
    assert slug == "fon-haftalik-2026-11-05-2026-11-07"
    files = sorted(p.name for p in tmp_path.rglob("*.json") if "out" in p.parts)
    assert files == ["2026-11-07-fon-haftalik-2026-11-05.json"]
    doc = json.loads((out / files[0]).read_text(encoding="utf-8"))
    assert doc["slug"] == slug and doc["category"] == "fon" and doc["schemaVersion"] == REPORT_SCHEMA_VERSION
    assert doc["sources"] == ["TEFAS (Takasbank)"] and "fon-haftalik" in doc["tags"] and doc["aiGenerated"] is False
    assert doc["publishedAt"].endswith("Z") and "image" not in doc
    assert _tree(data) == before_data  # veri klasörüne dokunulmadı
    assert (sorted(p.name for p in settings.content_dir.glob("*")) if settings.content_dir.exists() else []) == content_before
    # aynı dönem ikinci kez üretilmez
    assert FR.run_fund_weekly_report(False, dry_run=True, out_dir=out, week_of=date(2026, 11, 5), data_dir=data, now=NOW) is None


def test_dry_run_requires_out_dir(tmp_path):
    with pytest.raises(ValueError):
        FR.run_fund_monthly_report(False, dry_run=True, data_dir=_build(tmp_path), now=NOW)


def test_cli_dry_run(tmp_path, monkeypatch, capsys):
    from esham import main as M

    data = _build(tmp_path)
    monkeypatch.setattr(FR, "DATA_DIR", data)
    monkeypatch.setattr(FR, "MAX_DATA_AGE_DAYS", 10**6)  # CLI gerçek saati kullanır; sabit veri bayat sayılmasın
    out = tmp_path / "cli-out"
    parser_args = ["fund-weekly", "--dry-run", "--out-dir", str(out), "--week-of", "2026-11-05", "--no-social"]
    monkeypatch.setattr("sys.argv", ["esham", *parser_args])
    M.main()
    assert [p.name for p in out.glob("*.json")] and "dry-run" in capsys.readouterr().out
    for bad in (["fund-weekly", "--dry-run"], ["fund-monthly", "--out-dir", str(out)]):
        monkeypatch.setattr("sys.argv", ["esham", *bad])
        with pytest.raises(SystemExit):
            M.main()


def test_default_periods():
    assert FR.default_weekly_ref(date(2026, 12, 5)) == date(2026, 12, 4)  # Cumartesi -> dünkü Cuma
    assert FR.default_weekly_ref(date(2026, 12, 4)) == date(2026, 11, 27)  # Cuma -> önceki hafta
    assert FR.default_month(date(2026, 12, 2)) == (2026, 11)
    assert FR.default_month(date(2027, 1, 2)) == (2026, 12)
    p = FR.monthly_period(2026, 2)
    assert (p.start, p.end) == (date(2026, 2, 1), date(2026, 2, 28))


# --------------------------------------------------------------- anlık görüntü
def test_snapshot_groups_by_as_of_merges_and_prunes(tmp_path):
    funds = [
        {"code": "AAA", "as_of": "2026-11-05", "units": 10.0, "aum": 1.0, "investors": 3, "price": 2.0},
        {"code": "BBB", "as_of": "2026-11-04", "units": 5.0, "price": 1.0},
        {"code": "CCC", "as_of": None, "units": 1.0},
    ]
    hist = tmp_path / H.HISTORY_DIRNAME
    hist.mkdir()
    old = hist / "2026-08-01.json"  # 96 gün eski
    old.write_text("{}", encoding="utf-8")
    keep = hist / "2026-09-20.json"  # 46 gün
    keep.write_text("{}", encoding="utf-8")
    other = hist / "notlar.json"
    other.write_text("{}", encoding="utf-8")
    assert H.write_snapshots(funds, tmp_path) == ["2026-11-04.json", "2026-11-05.json"]
    assert not old.exists() and keep.exists() and other.exists()
    # aynı gün ikinci yazım kod bazında birleşir
    H.write_snapshots([{"code": "ZZZ", "as_of": "2026-11-05", "units": 7.0}], tmp_path)
    snaps = H.load_snapshots(tmp_path)
    assert snaps[("AAA", "2026-11-05")] == {"units": 10.0, "aum": 1.0, "investors": 3, "price": 2.0}
    assert ("ZZZ", "2026-11-05") in snaps and ("AAA", "2026-11-05") in snaps and ("BBB", "2026-11-04") in snaps
    assert ("CCC", "2026-11-05") not in snaps


def test_fund_job_writes_snapshot(tmp_path, monkeypatch):
    from esham.jobs import publish_funds as P

    monkeypatch.setattr(P, "DATA_DIR", tmp_path)
    (tmp_path / "funds").mkdir()
    fund = {"code": "AAA", "as_of": "2026-11-05", "units": 10.0, "aum": 1.0, "investors": 3, "price": 2.0}
    monkeypatch.setattr(P.T, "TefasClient", lambda **k: object())
    monkeypatch.setattr(P.T, "fetch_return_table", lambda c: [{"code": "AAA", "category": "Hisse", "name": "A", "returns": {}, "risk": 1}])
    monkeypatch.setattr(P.T, "fetch_sizes", lambda c: {"AAA": {"aum": 1.0, "units": 10.0}})
    monkeypatch.setattr(P.T, "fetch_fees", lambda c: {})
    monkeypatch.setattr(P.T, "fetch_benchmarks", lambda c, code: {})
    monkeypatch.setattr(P, "_collect", lambda *a, **k: [fund])
    monkeypatch.setattr(P, "_merge_universe", lambda *a, **k: None)
    assert P.run_funds(limit=1) == 1
    assert (tmp_path / H.HISTORY_DIRNAME / "2026-11-05.json").exists()


# --------------------------------------------------------------- sıçrama koruması
def _set_series(data: Path, code: str, series: dict[str, float]) -> None:
    f = data / "funds" / f"{code}.json"
    doc = json.loads(f.read_text(encoding="utf-8"))
    doc["prices"] = [[d, series.get(d, p)] for d, p in doc["prices"]]
    f.write_text(json.dumps(doc), encoding="utf-8")


def test_single_day_jump_fund_is_left_out_of_rankings_but_stays_in_coverage(tmp_path):
    data = _build(tmp_path)
    _set_series(data, "CCC", {"2026-11-05": 80.0})  # 04.11'de 100, 05.11'de 80: tek günde -%20
    rep = _weekly(data)
    assert rep is not None
    assert rep.stats["covered"] == 8 and rep.stats["ranked"] == 7 and rep.stats["flagged"] == 1
    assert "Olağandışı tek günlük fiyat hareketi nedeniyle sıralamaya alınmadı: 1 fon (CCC)" in rep.body
    assert "[CCC](/fon/CCC)" not in rep.body  # tablolarda ve kategori en düşük hücresinde yok
    assert "Hisse | 3 | +%5,00" in rep.body  # AAA 10, BBB 5, DDD 0 -> medyan 5; CCC medyana girmedi
    assert "kâr payı dağıtımı, pay bölünmesi ya da birleşme" in rep.body
    assert "-%20,00" not in rep.body


def test_gradual_fall_without_big_single_day_stays_in(tmp_path):
    data = _build(tmp_path)
    days = [d.isoformat() for d in _weekdays(date(2026, 10, 16), date(2026, 10, 30))]  # on işlem günü
    assert len(days) == 11
    price = {d: round(100 * (0.8 ** ((i + 1) / 10)), 4) for i, d in enumerate(days[1:])}  # 100 -> 80, günlük ~%2,2
    price = {d: p for d, p in price.items()}
    _set_series(data, "DDD", price)
    rep = FR.build_report(FR.monthly_period(2026, 10), FR.load_fund_data(data), {}, datetime(2026, 11, 2, 9, 0, tzinfo=TR_TZ))
    assert rep is not None and rep.stats["flagged"] == 0
    assert "[DDD](/fon/DDD)" in rep.body and "-%20,00" in rep.body


# --------------------------------------------------------------- tazelik / tatil tablosu
def test_missing_friday_that_is_not_a_listed_holiday_cancels(tmp_path, monkeypatch):
    monkeypatch.delitem(FR.HOLIDAYS, date(2026, 11, 6))
    assert _weekly(_build(tmp_path)) is None  # TEFAS Cuma fiyatını henüz yayımlamamış olabilir


def test_listed_holiday_friday_ends_report_on_thursday_and_says_so(tmp_path):
    rep = _weekly(_build(tmp_path))
    assert rep is not None and rep.end == "2026-11-05"
    assert "Dönemde resmî tatil: 06.11.2026" in rep.body


def test_unknown_year_fails_closed(monkeypatch):
    monkeypatch.setitem(FR.HOLIDAYS, date(2028, 1, 7), "Test")
    p = FR.weekly_period(date(2028, 1, 5))
    assert FR.is_fresh(p, ["2028-01-05", "2028-01-06"], None, datetime(2028, 1, 8, 9, tzinfo=TR_TZ)) is False


def _build_december(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    (data / "funds").mkdir(parents=True)
    rows = []
    for i, k in enumerate("ABCDEF"):
        series = [[d.isoformat(), 100.0 + i + (d.day % 3)] for d in _weekdays(date(2026, 11, 25), date(2026, 12, 31))]
        (data / "funds" / f"{k}XX.json").write_text(json.dumps({"prices": series}), encoding="utf-8")
        rows.append({"code": f"{k}XX", "name": f"{k} FON", "category": "Hisse", "aum": 1e9, "as_of": "2026-12-31", "investors": 1})
    (data / "universe-funds.json").write_text(json.dumps({"updated_at": "2027-01-02T06:00:00+03:00", "funds": rows}), encoding="utf-8")
    return data


def test_run_on_2027_01_02_gives_new_year_week_and_december_month(tmp_path):
    data = _build_december(tmp_path)  # 01.01.2027 Cuma yılbaşı tatili (gerçek tabloda)
    now = datetime(2027, 1, 2, 9, 0, tzinfo=TR_TZ)
    out = tmp_path / "out"
    w = FR.run_fund_weekly_report(False, dry_run=True, out_dir=out, data_dir=data, now=now)
    m = FR.run_fund_monthly_report(False, dry_run=True, out_dir=out, data_dir=data, now=now)
    assert w == "fon-haftalik-2026-12-31-2027-01-02" and m == "fon-aylik-2026-12-2027-01-02"
    wd = json.loads((out / "2027-01-02-fon-haftalik-2026-12-31.json").read_text(encoding="utf-8"))
    md = json.loads((out / "2027-01-02-fon-aylik-2026-12.json").read_text(encoding="utf-8"))
    assert wd["title"] == "Haftalık Fon Raporu — 28 – 31 Aralık 2026 haftası"
    assert "Dönemde resmî tatil: 01.01.2027 (Yılbaşı)" in wd["body"] and "28.12.2026 – 03.01.2027" in wd["body"]
    assert md["title"] == "Aylık Fon Raporu — Aralık 2026"
    assert "30.11.2026 (dönemden önceki son işlem günü)" in md["body"] and "son işlem günü 31.12.2026" in md["body"]


# --------------------------------------------------------------- büyüklük sütunu
def test_size_shown_only_when_fund_as_of_matches_header_date(tmp_path):
    data = _build(tmp_path)
    u = data / "universe-funds.json"
    doc = json.loads(u.read_text(encoding="utf-8"))
    next(r for r in doc["funds"] if r["code"] == "AAA")["as_of"] = "2026-11-04"
    u.write_text(json.dumps(doc), encoding="utf-8")
    rep = _weekly(data)
    assert "Büyüklük (05.11.2026)" in rep.body
    assert "| 1 | [AAA](/fon/AAA) | AAA PORTFÖY FONU | Hisse | +%10,00 | — |" in rep.body
    assert "1 fonun büyüklük verisi farklı tarihli olduğu için gösterilmedi." in rep.body


def test_size_column_dropped_when_size_date_is_long_after_period_end(tmp_path):
    data = _build(tmp_path)
    u = data / "universe-funds.json"
    doc = json.loads(u.read_text(encoding="utf-8"))
    for r in doc["funds"]:
        r["as_of"] = "2026-11-20"
    u.write_text(json.dumps(doc), encoding="utf-8")
    rep = FR.build_report(FR.monthly_period(2026, 10), FR.load_fund_data(data), {}, datetime(2026, 11, 10, 9, 0, tzinfo=TR_TZ))
    assert rep is not None and "Büyüklük (" not in rep.body
    assert "Büyüklük sütunu gösterilmedi" in rep.body
