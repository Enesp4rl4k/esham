"""Yıl değişimi (31 Ara 2026 → 1 Oca 2027) ve "bugün" kararının Türkiye gününe bağlanması. Ağ yok.

Sınanan anlar: 31.12.2026 23:59 TSİ, 01.01.2027 00:01 TSİ, 04.01.2027 (yılın ilk iş günü).
GitHub Actions UTC çalışır: 00:00-03:00 TSİ arasında ``date.today()`` bir gün (yılbaşında bir yıl) geridedir.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from esham import formatting, ratios
from esham.formatting import TR_TZ
from esham.jobs import publish_stocks, publish_veri_tbb_sube
from esham.sources import kap, kap_events, peer, regional_arbitrage, tefas, tmo, turib
from esham.sources.storage_backtest import StorageStrategyBacktester
from esham.sources.tmo import TMO_FIYAT_VERITABANI, TmoFiyatKaydi, TmoSource, aktif_sezon_yili
from esham.sources.turib import TuribSource

YIL_SONU = datetime(2026, 12, 31, 23, 59, tzinfo=TR_TZ)
YIL_BASI = datetime(2027, 1, 1, 0, 1, tzinfo=TR_TZ)
ILK_IS_GUNU = datetime(2027, 1, 4, 10, 0, tzinfo=TR_TZ)
ANLAR = [YIL_SONU, YIL_BASI, ILK_IS_GUNU]


# ---- Türkiye günü -------------------------------------------------------------------------------

def test_today_tr_is_the_turkish_calendar_day_not_the_utc_one():
    # 01.01.2027 00:01 TSİ = 31.12.2026 21:01 UTC: UTC günü hâlâ 2026'dadır.
    assert YIL_BASI.astimezone(timezone.utc).date() == date(2026, 12, 31)
    assert formatting.today_tr(YIL_BASI.astimezone(timezone.utc)) == date(2027, 1, 1)
    assert formatting.today_tr(YIL_SONU.astimezone(timezone.utc)) == date(2026, 12, 31)
    assert formatting.today_tr(ILK_IS_GUNU) == date(2027, 1, 4)
    # Saat dilimsiz değer UTC sayılır (``to_tr`` ile aynı kural).
    assert formatting.today_tr(datetime(2026, 12, 31, 21, 1)) == date(2027, 1, 1)
    assert formatting.today_tr() == datetime.now(TR_TZ).date()


@pytest.fixture
def tr_day(monkeypatch):
    """``today_tr`` kullanan modüllerde günü sabitler."""
    def _set(day: date) -> None:
        for mod in (kap, kap_events, tefas, ratios, publish_stocks, publish_veri_tbb_sube, peer, turib,
                    regional_arbitrage, tmo):
            monkeypatch.setattr(mod, "today_tr", lambda now=None: day)
    return _set


def test_kap_query_and_event_window_end_on_the_turkish_day(tr_day):
    tr_day(date(2027, 1, 1))
    payload = kap._query_payload(days=1)
    assert (payload["fromDate"], payload["toDate"]) == ("2026-12-31", "2027-01-01")
    assert kap_events.window(3) == (date(2026, 12, 29), date(2027, 1, 1))
    assert kap_events.window(3, today=date(2026, 12, 31)) == (date(2026, 12, 28), date(2026, 12, 31))


def test_tefas_size_window_ends_on_the_turkish_day(tr_day):
    tr_day(date(2027, 1, 1))
    seen = {}

    class _Client:
        def post(self, endpoint, body):
            seen.update(body)
            return []

    tefas.fetch_sizes(_Client())
    assert (seen["basTarih"], seen["bitTarih"]) == ("20261225", "20270101")


def test_turib_bulletin_and_regional_scan_ask_for_the_turkish_day(tr_day, monkeypatch):
    tr_day(date(2027, 1, 4))
    asked: list[str] = []

    class _Resp:
        content = b"<html></html>"

        def raise_for_status(self):
            return None

    def _post(url, data=None, **kw):
        asked.append(data["getbulletin_date"])
        return _Resp()

    monkeypatch.setattr(turib.requests, "post", _post)
    TuribSource().fetch_bulletin_table()
    assert asked == ["2027-01-04"]

    days: list[str] = []
    monkeypatch.setattr(TuribSource, "fetch_bulletin_table", lambda self, d=None: days.append(d) or [])
    try:
        regional_arbitrage.RegionalArbitrageScanner().scan()
    except Exception:  # noqa: BLE001 — boş bülten: yalnız sorulan günler sınanıyor
        pass
    assert days[0] == "2027-01-04"


def test_stock_flags_and_annual_cutoff_use_the_turkish_day(tr_day):
    # Son bilanço 14.06.2026: 31.12.2026'da 200 gün, 01.01.2027'de 201 gün eski.
    quarterly = [{"date": "2026-06-14"}]
    tr_day(date(2026, 12, 31))
    assert "bilanco_eski" not in publish_stocks._quality_flags({}, quarterly, [], False)
    tr_day(date(2027, 1, 1))
    assert "bilanco_eski" in publish_stocks._quality_flags({}, quarterly, [], False)
    # 1 Ocak'ta bir önceki yılın (2026) bilançosu henüz beklenmez: son beklenen mali yıl 2025'tir.
    annual = [{"date": "2025-12-31"}]
    assert ratios.build_ttm_snapshot([], annual)["_fiscal_years"] == annual


def test_peer_rotation_continues_across_the_year_boundary(tr_day):
    # Eski kural (ISO hafta no % sektör sayısı) 53 haftalık yılın sonunda atlıyordu: 28.12.2026 (H53) → indeks 4,
    # 04.01.2027 (H1) → indeks 1; 5, 6 ve 0 sırası gelmeden geçiliyordu.
    keys = sorted(peer.PEER_GROUPS)
    assert len(keys) == 7
    tr_day(date(2026, 12, 28))  # Pazartesi, ISO 2026-H53
    assert peer.sector_for_today() == keys[4] == "perakende_gida"
    tr_day(date(2027, 1, 3))  # Pazar: hâlâ aynı hafta, aynı sektör
    assert peer.sector_for_today() == keys[4]
    tr_day(date(2027, 1, 4))  # Pazartesi, ISO 2027-H1: sıradaki sektör
    assert peer.sector_for_today() == keys[5] == "sanayi"
    tr_day(date(2027, 1, 11))
    assert peer.sector_for_today() == keys[6]


def test_peer_rotation_never_skips_or_repeats_a_sector(tr_day):
    """Her Pazartesi bir sonraki sektör; hafta içinde değişmez. 2024-2040 arası tüm yıl sınırları (53 haftalı yıllar dahil)."""
    keys = sorted(peer.PEER_GROUPS)
    day = date(2024, 1, 1)  # Pazartesi
    assert day.weekday() == 0
    tr_day(day)
    prev = keys.index(peer.sector_for_today())
    while day < date(2040, 12, 31):
        day += timedelta(days=7)
        tr_day(day)
        cur = keys.index(peer.sector_for_today())
        assert cur == (prev + 1) % len(keys), day
        tr_day(day + timedelta(days=6))  # aynı haftanın Pazar'ı
        assert keys.index(peer.sector_for_today()) == cur, day
        prev = cur


def test_tbb_dataset_is_stamped_with_the_turkish_day(tr_day, monkeypatch, tmp_path):
    tr_day(date(2027, 1, 1))
    seen = {}
    monkeypatch.setattr(publish_veri_tbb_sube, "_inside_repo", lambda p: p)
    monkeypatch.setattr(publish_veri_tbb_sube, "load_existing", lambda p: None)
    monkeypatch.setattr(publish_veri_tbb_sube, "entries_from_network",
                        lambda have, today: seen.setdefault("net", today) and {})

    def _build(entries, stamp):
        seen["stamp"] = stamp
        return {"periods": ["2026-Q3"]}

    monkeypatch.setattr(publish_veri_tbb_sube, "build_dataset", _build)
    monkeypatch.setattr(publish_veri_tbb_sube, "write", lambda ds, out: False)
    assert publish_veri_tbb_sube.main(["--out", str(tmp_path / "x.json")]) == 0
    assert seen == {"net": date(2027, 1, 1), "stamp": "2027-01-01"}


# ---- TMO: sezon yılı ----------------------------------------------------------------------------

@pytest.mark.parametrize("an", ANLAR)
def test_tmo_active_season_stays_2026_across_new_year(an):
    """2027 alım fiyatı Haziran 2027'de açıklanır: yılbaşında geçerli sezon hâlâ 2026'dır (takvim yılı değil)."""
    assert aktif_sezon_yili(an.date()) == 2026


@pytest.mark.parametrize("an", ANLAR)
def test_tmo_compare_default_year_follows_the_active_season(an, tr_day):
    tr_day(an.date())
    rep = TmoSource().compare("BUĞDAY EKMEKLİK", manuel_fiyat=17.0)
    assert rep.tmo_yil == 2026 and rep.tmo_alim_fiyati == 16.50 and rep.tmo_dogrulandi
    assert "TMO 2026 alım fiyatının" in rep.piyasa_yorumu
    assert TmoSource().match_product("ARPA").yil == 2026


def _k27(urun: str, fiyat: float | None, kategori: str = "Buğday") -> TmoFiyatKaydi:
    if fiyat is None:
        return TmoFiyatKaydi(2027, kategori, urun, None)
    return TmoFiyatKaydi(2027, kategori, urun, fiyat, None, None, "https://example.invalid/duyuru", "2027-06-01", True)


_TAM_2027 = [_k27("Ekmeklik Buğday (2. Grup)", 20.0), _k27("Makarnalık Buğday (2. Grup)", 20.0),
             _k27("Arpa (2. Grup)", 15.0, "Arpa"), _k27("Mısır", None, "Mısır")]


@pytest.mark.parametrize("satirlar", [
    [_k27("Ekmeklik Buğday (2. Grup)", 20.0)],  # kısmi: yalnız ekmeklik girilmiş
    [_k27("Ekmeklik Buğday (2. Grup)", 20.0), _k27("Makarnalık Buğday (2. Grup)", 20.0), _k27("Arpa (2. Grup)", None, "Arpa")],
    [_k27("Ekmeklik Buğday (2. Grup)", None), _k27("Makarnalık Buğday (2. Grup)", None),  # yer tutucu: fiyatsız
     _k27("Arpa (2. Grup)", None, "Arpa"), _k27("Mısır", None, "Mısır")],
], ids=["kismi", "arpa-yer-tutucu", "yer-tutucu"])
def test_partial_or_placeholder_2027_rows_do_not_move_the_active_season(monkeypatch, tr_day, satirlar):
    monkeypatch.setattr(tmo, "TMO_FIYAT_VERITABANI", [*satirlar, *TMO_FIYAT_VERITABANI])
    assert aktif_sezon_yili(date(2027, 6, 2)) == 2026
    tr_day(date(2027, 6, 2))
    for urun in ("BUĞDAY EKMEKLİK", "BUĞDAY MAKARNALIK", "ARPA", "MISIR"):
        assert TmoSource().compare(urun, manuel_fiyat=21.0).tmo_yil == 2026


def test_complete_2027_season_becomes_active_from_2027_only(monkeypatch, tr_day):
    monkeypatch.setattr(tmo, "TMO_FIYAT_VERITABANI", [*_TAM_2027, *TMO_FIYAT_VERITABANI])
    assert aktif_sezon_yili(date(2027, 6, 2)) == 2027
    # Takvim yılından sonraki bir sezon kaydı (erken girilmiş satır) bugünün sezonu sayılmaz.
    assert aktif_sezon_yili(date(2026, 12, 31)) == 2026
    tr_day(date(2027, 6, 2))
    assert TmoSource().compare("BUĞDAY EKMEKLİK", manuel_fiyat=21.0).tmo_yil == 2027
    # Mısır fiyatı ayrı ve geç açıklanır: yer tutucu satır sezonu geri çekmez, kıyas "doğrulanamadı" döner.
    assert TmoSource().compare("MISIR", manuel_fiyat=12.0).piyasa_durumu == "TMO_DOGRULANAMADI"
    # Açık yıl verilirse o yıl kullanılır.
    assert TmoSource().compare("BUĞDAY EKMEKLİK", manuel_fiyat=21.0, referans_yili=2026).tmo_yil == 2026


def test_mais_placeholder_of_2026_does_not_pull_the_season_back():
    """2026 mısır satırı yer tutucudur (fiyat açıklanmadı); sezon yine 2026'dır, 2025'e düşmez."""
    assert tmo._sezon_tam(2026) and tmo._sezon_tam(2025) and aktif_sezon_yili(date(2026, 12, 31)) == 2026


# ---- Depolama geriye dönük hesabı: sezon listesi seriden ----------------------------------------

def _seri(rows):
    return lambda self, g: [{"date": d, "avg": p, "close": p} for d, p in sorted(rows)]


def test_backtest_includes_the_2026_harvest_season(monkeypatch):
    rows = []
    for y in range(2020, 2027):
        rows += [(f"{y}-07-01", 10.0), (f"{y}-10-01", 12.0)]
    rows.append(("2026-12-31", 12.5))  # 31.12.2026: serinin son günü
    monkeypatch.setattr(TuribSource, "fetch_product_series", _seri(rows))
    rep = StorageStrategyBacktester().run_backtest(yillik_faiz_pct=0.0)
    assert [s.sezon_yili for s in rep.sezon_sonuclari] == list(range(2020, 2027))
    son = rep.sezon_sonuclari[-1]
    assert [x.vade_ay for x in son.stratejiler] == [3] and "yalnız verisi olan vadeler" in son.kazanan_strateji
    assert rep.stratejik_tavsiye.startswith("7 hasat sezonunda")


def test_backtest_does_not_count_a_sale_month_that_is_still_running(monkeypatch):
    """Seri Ocak'ın ilk işlem günüyle bitiyor: "Ocak ortalaması" tek günün fiyatıdır, 6. ay vadesi sayılmaz."""
    rows = []
    for y in range(2020, 2027):
        rows += [(f"{y}-07-01", 10.0), (f"{y}-10-01", 12.0)]
        if y < 2026:
            rows.append((f"{y + 1}-01-15", 13.0))
    rows.append(("2027-01-04", 99.0))  # 04.01.2027: 2026 hasadının 6. ay satış ayı (Ocak 2027) yeni başladı
    monkeypatch.setattr(TuribSource, "fetch_product_series", _seri(rows))
    rep = StorageStrategyBacktester().run_backtest(yillik_faiz_pct=0.0)
    son = rep.sezon_sonuclari[-1]
    assert son.sezon_yili == 2026 and [x.vade_ay for x in son.stratejiler] == [3]
    assert "yalnız verisi olan vadeler" in son.kazanan_strateji
    assert (rep.vadeler[6].sezon_sayisi, rep.vadeler[6].veri_olmayan_sayisi) == (6, 1)
    assert "6 ay: 6 sezonun 6'sında geçti (1 sezonda 6. ay verisi yok)" in rep.stratejik_tavsiye

    # Ocak tamamlandı, Şubat başladı: 6. ay artık sayılır (Ocak ortalaması = (99 + 101) / 2).
    rows += [("2027-01-29", 101.0), ("2027-02-01", 50.0)]
    monkeypatch.setattr(TuribSource, "fetch_product_series", _seri(rows))
    rep = StorageStrategyBacktester().run_backtest(yillik_faiz_pct=0.0)
    son = rep.sezon_sonuclari[-1]
    assert [(x.vade_ay, x.satis_ayi, x.satis_fiyati) for x in son.stratejiler] == [(3, 10, 12.0), (6, 1, 100.0)]
    assert rep.vadeler[6].veri_olmayan_sayisi == 0
    # 2027 hasadı (Temmuz 2027) henüz yok: boş sezon satırı üretilmez.
    assert all(s.sezon_yili <= 2026 for s in rep.sezon_sonuclari)
