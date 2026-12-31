"""TÜM TEFAS fonları: liste satırları (toplu çağrılar) + dönen ayrıntı (ağ yok; sahte istemci, sentetik satırlar)."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from esham.freshness import FUND_DETAIL_KEEP_HOURS, FUND_DETAIL_STALE_HOURS, FUND_ROW_STALE_HOURS, oldest_fund_detail
from esham.jobs import publish_funds as P
from esham.jobs.health import evaluate
from esham.sources import tefas as T

NOW = datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc)  # Pazartesi


def yat_row(i, cat="Hisse Senedi Şemsiye Fonu", r1y="auto", aum="auto"):
    return {"fonKodu": f"F{i:03d}", "fonUnvan": f"Fon {i}", "fonTurAciklama": cat, "tefasDurum": True,
            "getiri1a": 1.0, "getiri3a": 2.0, "getiri6a": 3.0, "getiriyb": 4.0,
            "getiri1y": float(i) if r1y == "auto" else r1y, "getiri3y": None, "getiri5y": None, "riskDegeri": "5"}


class FakeTefas:
    """TefasClient.post yerine geçer. ``block_after_prices``: o kadar fiyat çağrısından sonra TefasBlocked."""

    def __init__(self, n_yat=12, n_byf=3, block_after_prices=None, empty_prices=(), block_bulk=False):
        self.n_yat, self.n_byf = n_yat, n_byf
        self.block_after_prices, self.empty_prices, self.block_bulk = block_after_prices, set(empty_prices), block_bulk
        self.calls: list[tuple[str, str | None]] = []
        self.price_calls = 0

    def post(self, method, body, retries=3):
        self.calls.append((method, body.get("fonKodu") or body.get("fonTipi")))
        if self.block_bulk and method.startswith("fon") and method.endswith("BilgiGetir") and "Bazli" in method:
            raise T.TefasBlocked("HTTP 429")
        if method == "fonGetiriBazliBilgiGetir":
            if body["fonTipi"] == "BYF":
                return [{**yat_row(900 + i, "Altın Fonu"), "fonKodu": f"B{i:02d}", "tefasDurum": None, "getiri1y": None if i == 0 else 7.0}
                        for i in range(self.n_byf)]
            rows = [yat_row(i) for i in range(self.n_yat)]
            rows.append({**yat_row(99), "fonKodu": "DEAD", "tefasDurum": False})
            return rows
        if method == "fonBuyuklukBazliBilgiGetir":
            if body["fonTipi"] == "BYF":
                return []
            return [{"fonKodu": f"F{i:03d}", "sonPortfoyDegeri": 0 if i == 0 else float(1000 - i), "sonPayAdedi": 10.0} for i in range(self.n_yat)]
        if method == "fonYonetimBazliBilgiGetir":
            return [{"fonKodu": f"F{i:03d}", "uygulananYu1Y": "-" if i == 1 else "1,5"} for i in range(self.n_yat)]
        if method == "fonProfilDtyGetir":
            return [{"fonKodu": "TUFE", "fonTurGetiri": 0.30}, {"fonKodu": "MEVDUAT FAIZI", "fonTurGetiri": 0.40}]
        if method == "fonFiyatBilgiGetir":
            self.price_calls += 1
            if self.block_after_prices is not None and self.price_calls > self.block_after_prices:
                raise T.TefasBlocked("HTTP 429")
            if body["fonKodu"] in self.empty_prices:
                return []
            end = date(2026, 12, 5)
            return [{"tarih": (end - timedelta(days=400 - k)).isoformat(), "fiyat": 1.0 * 1.001 ** k} for k in range(400)]
        if method == "fonBilgiGetir":
            return [{"fonKodu": body["fonKodu"], "sonFiyat": 1.49, "gunlukGetiri": 0.1, "payAdet": 5, "portBuyukluk": 1e6,
                     "yatirimciSayi": 321, "pazarPayi": 0.5}]
        raise AssertionError(method)


def run(tmp_path, fake, now=NOW, **kw):
    kw.setdefault("limit", 3)
    kw.setdefault("top_n", 8)
    return P.run_funds(client=fake, data_dir=tmp_path, now=now, **kw)


def universe(tmp_path):
    return json.loads((tmp_path / "universe-funds.json").read_text(encoding="utf-8"))


def rows_by_code(tmp_path):
    return {r["code"]: r for r in universe(tmp_path)["funds"]}


def tables_from(fake):
    return {ft: T.fetch_return_table(fake_client(fake), ft) for ft in ("YAT", "BYF")}


def fake_client(fake):
    class C:
        post = staticmethod(fake.post)
    return C()


# ------------------------------------------------------------------ liste satırları
def test_list_rows_cover_all_funds_incl_closed_and_keep_missing_as_null():
    fake = FakeTefas()
    t = tables_from(fake)
    assert len(t["YAT"]) == 13 and len(t["BYF"]) == 3  # tefasDurum=False de listelenir (bayrakla)
    assert {r["code"]: r["tefas_open"] for r in t["YAT"]}["DEAD"] is False and t["YAT"][0]["tefas_open"] is True
    assert all(r["tefas_open"] is None for r in t["BYF"])  # TEFAS değer vermedi: tahmin yok
    sizes = T.fetch_sizes(fake_client(fake))
    rows = {r["code"]: r for r in P.build_list_rows(t, sizes, T.fetch_fees(fake_client(fake)), "2026-12-07T19:30:00+03:00")}
    assert len(rows) == 16 and rows["DEAD"]["tefas_open"] is False and rows["F001"]["tefas_open"] is True and rows["B00"]["tefas_open"] is None
    f1 = rows["F001"]
    assert f1["fund_type"] == "YAT" and f1["fee"] is None and f1["detail"] is False  # "-" ücret = yok
    for k in ("price", "daily", "investors", "as_of", "vol", "mdd", "sharpe", "real_1y"):
        assert f1[k] is None  # fon başına çağrı gerektirir: uydurulmaz
    assert rows["F000"]["aum"] is None  # büyüklük 0 -> bilinmiyor
    b = rows["B00"]
    assert b["fund_type"] == "BYF" and b["aum"] is None and b["rank"] is None and b["r1y"] is None
    # anlık görüntü uyumluluğu: eski tüketicilerin beklediği alanlar satırda var
    assert {"code", "category", "price", "as_of", "aum", "updated_at", "rank", "rank_of", "r1y", "fee"} <= set(f1)


def test_rank_and_median_are_over_all_funds_of_the_category_not_only_published_ones():
    fake = FakeTefas(n_yat=12)
    t = tables_from(fake)
    rows = {r["code"]: r for r in P.build_list_rows(t, T.fetch_sizes(fake_client(fake)), {}, "x")}
    # F000'ın büyüklüğü yok (yayınlanan ilk N'e giremez) ama 1Y getirisi var: sıraya ve rank_of'a dahildir
    assert rows["F011"]["rank"] == 2 and rows["F011"]["rank_of"] == 13  # kapalı DEAD (r1y 99) sıraya girer; kategori sırası tüm fonlar üzerinden
    assert rows["F000"]["rank"] == 13 and rows["F000"]["rank_of"] == 13
    assert P._category_medians(t["YAT"]) == {"Hisse Senedi": 5.5}  # TEFAS'ta işlem görmeyen DEAD (99) medyanı etkilemez


def test_top_detail_codes_by_aum_excludes_unknown_aum_and_byf():
    rows = P.build_list_rows(tables_from(FakeTefas()), T.fetch_sizes(fake_client(FakeTefas())), {}, "x")
    assert P.top_detail_codes(rows, 3) == ["F001", "F002", "F003"]
    assert "F000" not in P.top_detail_codes(rows, 99) and not any(c.startswith("B") for c in P.top_detail_codes(rows, 99))


# ------------------------------------------------------------------ koşu
def test_run_writes_all_rows_and_only_limit_details(tmp_path):
    fake = FakeTefas()
    assert run(tmp_path, fake) == 16
    u = universe(tmp_path)
    assert u["count"] == 16 and u["count_by_type"] == {"YAT": 13, "BYF": 3} and u["detail_count"] == 3 and u["detail_top_n"] == 8
    detail_rows = [r["code"] for r in u["funds"] if r["detail"]]
    assert sorted(detail_rows) == ["F001", "F002", "F003"]  # hiç ayrıntısı yok -> büyükten başlar
    assert sorted(p.stem for p in (tmp_path / "funds").glob("*.json")) == detail_rows
    r = rows_by_code(tmp_path)["F001"]
    assert r["price"] == 1.49 and r["investors"] == 321 and r["vol"] is not None and r["detail_at"] and r["real_1y"] is not None
    assert rows_by_code(tmp_path)["F004"]["price"] is None and rows_by_code(tmp_path)["F004"]["detail"] is False
    # fon başı istek: 3 fon x 2 + 1 kıyas; toplu: 3 YAT + 2 BYF (BYF büyüklüğü çağrılmaz)
    methods = [m for m, _ in fake.calls]
    assert methods.count("fonFiyatBilgiGetir") == 3 and methods.count("fonBilgiGetir") == 3 and methods.count("fonProfilDtyGetir") == 1
    assert len(methods) == 5 + 1 + 6 + 12  # +12: ilk koşuda 12 ay sonu büyüklük çağrısı (fon_series)
    detail = json.loads((tmp_path / "funds" / "F001.json").read_text(encoding="utf-8"))
    assert detail["fund_type"] == "YAT" and detail["category_rank"]["of"] == 13 and detail["category_median_1y"] == 5.5


def test_rotation_is_stalest_first_and_covers_everything(tmp_path):
    seen = []
    now = NOW
    for _ in range(3):  # 8 fon / koşu başı 3 -> 3 koşu
        run(tmp_path, FakeTefas(), now=now)
        seen.append(sorted(c for c, r in rows_by_code(tmp_path).items() if r["detail"] and r["detail_at"] == now.astimezone().isoformat(timespec="seconds")))
        now += timedelta(days=1)
    assert seen[0] == ["F001", "F002", "F003"] and seen[1] == ["F004", "F005", "F006"] and seen[2] == ["F001", "F007", "F008"]
    detail_codes = {c for c, r in rows_by_code(tmp_path).items() if r["detail"]}
    assert detail_codes == {f"F{i:03d}" for i in range(1, 9)}  # 3. koşuda kalan 2 fon + en eski (F001) yenilenir


def test_block_mid_run_keeps_progress_and_is_not_a_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "CHECKPOINT_EVERY", 1)
    fake = FakeTefas(block_after_prices=2)
    assert run(tmp_path, fake, limit=5) == 16  # liste yazıldı: çıkış kodu 0
    assert sorted(p.stem for p in (tmp_path / "funds").glob("*.json")) == ["F001", "F002"]
    rows = rows_by_code(tmp_path)
    assert rows["F001"]["detail"] and rows["F002"]["detail"] and not rows["F003"]["detail"]
    assert "last_fail" not in rows["F003"]  # engel, fonun hatası değildir
    assert P.last_report.blocked and P.last_report.skipped
    # sonraki koşu F003'ten devam eder
    run(tmp_path, FakeTefas(), now=NOW + timedelta(days=1), limit=2)
    assert {c for c, r in rows_by_code(tmp_path).items() if r["detail"]} == {"F001", "F002", "F003", "F004"}


def test_block_in_bulk_call_touches_nothing(tmp_path):
    (tmp_path / "universe-funds.json").write_text('{"funds":[]}', encoding="utf-8")
    assert run(tmp_path, FakeTefas(block_bulk=True)) == 0
    assert universe(tmp_path) == {"funds": []} and not (tmp_path / "funds").exists()


def test_failing_fund_backs_off_then_retries(tmp_path):
    run(tmp_path, FakeTefas(empty_prices={"F001"}), limit=2)
    r = rows_by_code(tmp_path)
    assert r["F001"]["last_fail"] and not r["F001"]["detail"] and r["F002"]["detail"]
    fake = FakeTefas()
    run(tmp_path, fake, now=NOW + timedelta(days=1), limit=2)  # geri çekilmede: sıraya girmez
    assert "F001" in P.last_report.cooling and ("fonFiyatBilgiGetir", "F001") not in fake.calls
    assert not rows_by_code(tmp_path)["F001"]["detail"]
    run(tmp_path, FakeTefas(), now=NOW + timedelta(days=3), limit=8)
    r = rows_by_code(tmp_path)
    assert r["F001"]["detail"] and "last_fail" not in r["F001"]


def test_time_budget_stops_before_detail(tmp_path):
    assert run(tmp_path, FakeTefas(), budget_seconds=-1) == 16
    assert universe(tmp_path)["detail_count"] == 0 and P.last_report.skipped


def test_demoted_fund_keeps_detail_until_stale_then_loses_it(tmp_path):
    run(tmp_path, FakeTefas(), top_n=3, limit=3)
    assert {c for c, r in rows_by_code(tmp_path).items() if r["detail"]} == {"F001", "F002", "F003"}
    # F001 ilk N'den düşer (top_n=2 -> F001, F002 kalır... F003 düşer): dosyası eşikten önce kalır
    day = NOW + timedelta(days=1)
    run(tmp_path, FakeTefas(), top_n=2, limit=0, now=day)
    r = rows_by_code(tmp_path)
    assert r["F003"]["detail"] and r["F003"]["price"] is not None and (tmp_path / "funds" / "F003.json").exists()
    late = NOW + timedelta(hours=FUND_DETAIL_KEEP_HOURS + 1)
    run(tmp_path, FakeTefas(), top_n=2, limit=0, now=late)
    r = rows_by_code(tmp_path)
    assert not r["F003"]["detail"] and r["F003"]["price"] is None and r["F003"]["vol"] is None
    assert not (tmp_path / "funds" / "F003.json").exists()
    assert r["F001"]["detail"]  # ilk N'deki fon yaşlansa da (yenilenmeyi bekliyor) sayfası durur; sağlık denetimi uyarır


def test_fund_gone_from_tefas_loses_row_and_file(tmp_path):
    run(tmp_path, FakeTefas())
    run(tmp_path, FakeTefas(n_yat=2), now=NOW + timedelta(days=1), top_n=1, limit=0)  # F001 dışındakiler listeden çıktı
    assert "F002" not in rows_by_code(tmp_path) and not (tmp_path / "funds" / "F002.json").exists()


def test_only_codes_mode_refreshes_just_those_detail(tmp_path):
    run(tmp_path, FakeTefas(), codes=["F005", "ZZZ"])
    assert {c for c, r in rows_by_code(tmp_path).items() if r["detail"]} == {"F005"}


# ------------------------------------------------------------------ sağlık / tazelik
def weekdays(start, n):
    d, out = start, []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


@pytest.mark.parametrize("top_n,per_run", [(8, 3), (10, 2)])  # ~1000/200 = 5 koşuluk tur oranı (10/2) dahil
def test_rotation_simulation_list_always_fresh_detail_within_limit(tmp_path, top_n, per_run):
    """Hafta sonu boşluğu dahil 3 haftalık koşu; liste her gün taze, en yaşlı ayrıntı sınırın altında kalır."""
    worst_detail = 0.0
    for day in weekdays(NOW, 15):
        run(tmp_path, FakeTefas(), now=day, top_n=top_n, limit=per_run)
        u = universe(tmp_path)
        # ertesi sabah (sonraki koşudan önce en kötü an) sağlık denetimi
        probe = day + timedelta(hours=23)
        oldest = oldest_fund_detail(u["funds"])
        if oldest:
            worst_detail = max(worst_detail, (probe - oldest).total_seconds() / 3600)
        checks = {c.name: c for c in evaluate(probe, probe, probe, probe, 200, True, offline=True,
                                              funds_updated=datetime.fromisoformat(u["updated_at"]), check_funds=True, fund_detail_oldest=oldest)}
        assert checks["Fon verisi (universe-funds.json) tazeliği"].ok
        if "Fon ayrıntı dosyaları (dönen) tazeliği" in checks:
            assert checks["Fon ayrıntı dosyaları (dönen) tazeliği"].ok, (day, worst_detail)
    assert 0 < worst_detail <= FUND_DETAIL_STALE_HOURS
    assert all(r["updated_at"] == universe(tmp_path)["updated_at"] for r in universe(tmp_path)["funds"])  # liste satırları her koşuda taze


def test_fund_dropped_from_top_n_never_trips_the_gate_between_two_runs(tmp_path):
    """25 Aralık 2026 olayı: ilk N'den düşen fonun ayrıntısı yenilenmez; koşuda 229,6 saatlikken saklanırsa sonraki koşuya
    (hafta sonu) dek 240 saati aşar. Koşu, sonraki koşuya kadar sınırı aşabilecek ayrıntıyı bırakmamalı."""
    run(tmp_path, FakeTefas(), top_n=3, limit=3)
    friday = NOW + timedelta(hours=229.6)
    run(tmp_path, FakeTefas(), top_n=2, limit=2, now=friday)  # F003 ilk N'den düştü, F001/F002 yenilendi
    assert _gate_ok(tmp_path, friday + timedelta(hours=70))  # Pazartesi makro koşusu, fon koşusundan önce
    # Genel güvence: koşular arası boşluk liste sınırını aşmadıkça saklanan ayrıntı sağlık sınırını aşamaz
    assert FUND_DETAIL_KEEP_HOURS + FUND_ROW_STALE_HOURS <= FUND_DETAIL_STALE_HOURS == 240


def _gate_ok(tmp_path, at):
    u = universe(tmp_path)
    checks = {c.name: c for c in evaluate(at, at, at, at, 200, True, offline=True, funds_updated=datetime.fromisoformat(u["updated_at"]),
                                          check_funds=True, fund_detail_oldest=oldest_fund_detail(u["funds"]))}
    return checks["Fon ayrıntı dosyaları (dönen) tazeliği"].ok


def test_health_flags_a_stuck_rotation_even_when_list_is_fresh():
    t = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
    old = t - timedelta(hours=FUND_DETAIL_STALE_HOURS + 5)
    by = {c.name: c for c in evaluate(t, t, t, t, 200, True, offline=True, funds_updated=t, check_funds=True, fund_detail_oldest=old)}
    assert by["Fon verisi (universe-funds.json) tazeliği"].ok and not by["Fon ayrıntı dosyaları (dönen) tazeliği"].ok
    assert oldest_fund_detail([{"detail": False, "detail_at": None}, {"code": "x"}]) is None
    assert oldest_fund_detail([{"detail": True, "detail_at": "2026-12-01T00:00:00+00:00"}, {"detail": True, "detail_at": "2026-12-03T00:00:00+00:00"}]) == datetime(2026, 12, 1, tzinfo=timezone.utc)


def _detail_ats(tmp_path):
    return sorted(r["detail_at"] for r in universe(tmp_path)["funds"] if r.get("detail"))


def test_catchup_doubles_per_run_limit_only_when_oldest_detail_is_over_a_week_old(tmp_path, capsys):
    run(tmp_path, FakeTefas(), top_n=6, limit=6)  # 6 fonun ayrıntısı NOW'da
    t0 = _detail_ats(tmp_path)[0]
    run(tmp_path, FakeTefas(), now=NOW + timedelta(days=5), top_n=6, limit=2)  # 120 sa: normal sınır
    assert sum(1 for a in _detail_ats(tmp_path) if a != t0) == 2
    assert "yakalama" not in capsys.readouterr().out
    run(tmp_path, FakeTefas(), now=NOW + timedelta(days=8), top_n=6, limit=2)  # en yaşlı 192 sa > 168: sınır 2 → 4
    assert "yakalama" in capsys.readouterr().out
    assert P.last_report.catchup and len(P.last_report.refreshed) == 4


def test_budget_shortfall_is_a_visible_workflow_warning(tmp_path, capsys):
    run(tmp_path, FakeTefas(), top_n=6, limit=6, budget_seconds=1e-9)  # bütçe baştan bitti → hiçbir ayrıntı yenilenmez
    out = capsys.readouterr().out
    assert "::warning title=Fon ayrıntı yenilemesi eksik kaldı::" in out
    assert len(P.last_report.refreshed) == 0


def test_no_data_zeros_reach_neither_rows_nor_ranks_nor_medians(tmp_path):
    """TEFAS veri yokken 0 döndürür (büyüklük de 0): satırda None, sırada ve medyanda yok; gerçek 0 kalır."""
    zero = {k: 0 for k in ("getiri6a", "getiriyb", "getiri1y")}

    class Zeros(FakeTefas):
        def post(self, method, body, retries=3):
            rows = super().post(method, body, retries)
            if method == "fonGetiriBazliBilgiGetir" and body["fonTipi"] == "YAT":
                rows[0] = {**rows[0], "getiri1a": None, "getiri3a": None, **zero}  # F000: büyüklüğü 0 → veri yok
                rows[5] = {**rows[5], "getiri1a": 0, "getiri3a": 0, **zero}  # F005: büyüklüğü var → gerçek 0
            return rows

    run(tmp_path, Zeros())
    rows = rows_by_code(tmp_path)
    f0, f5 = rows["F000"], rows["F005"]
    assert all(f0[k] is None for k in ("r1m", "r3m", "r6m", "ytd", "r1y", "rank", "rank_of"))
    assert f5["r1y"] == 0 and f5["r1m"] == 0 and f5["rank"] == 12 and f5["rank_of"] == 12
    # F001..F011, F005 = 0 (DEAD kapalı: medyana girmez); F000'ın sıfırı sayılsaydı 5.0 çıkardı
    assert universe(tmp_path)["category_median_1y"]["Hisse Senedi"] == 6.0
