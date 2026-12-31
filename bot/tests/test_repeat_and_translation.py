"""Yayın tekrarı ve dil hataları (ağsız).

1. Aynı piyasa hareketi ertesi gün / borsa kapalıyken "yeni olay" diye yeniden yayınlanmaz: tekillik anahtarı
   koşunun değil VERİNİN gününden üretilir, eski veriden olay çıkmaz, işaret en az 7 gün saklanır.
2. Aynı haber 24 saat sonra yeniden yayınlanmaz (14 gün); yayınlanamayan olay kaybolmaz ("görüldü" işareti
   yayın sonucuna göre konur).
3. Yabancı kaynaklı başlık çevrilmeden (İngilizce) yayınlanmaz; Türkçe kaynak gereksiz yere çevrilmez/düşmez.
"""
from __future__ import annotations

import dataclasses
import json
import time as _time
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from esham import config, pipeline, translation
from esham import state as state_mod
from esham.formatting import TR_TZ
from esham.sources import MarketSummary
from esham.sources import news_detector as nd
from esham.sources.global_macro import GlobalMacroSnapshot, MacroTicker
from esham.sources.global_news import GlobalNewsItem
from esham.sources.sector import SectorMove
from esham.sources.watchlist import StockMove

AS_OF = datetime(2026, 12, 23, 20, 0, tzinfo=TR_TZ)  # DAX'ın son işlem zamanı (kaynaktaki veri zamanı)
ENGLISH = "Coinbase confirms exploit on Christmas, says user funds safe"
TURKISH = "Coinbase, Noel'deki açığı doğruladı: Kullanıcı fonları güvende"


# ---- yardımcılar -------------------------------------------------------------------------------------

def _clock(monkeypatch, now: datetime) -> None:
    """Dedektörün ve durum deposunun saatini sabitler (duvar saati yerine)."""

    class _Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    monkeypatch.setattr(nd, "datetime", _Fixed)
    monkeypatch.setattr(state_mod, "time", SimpleNamespace(time=now.timestamp, strftime=_time.strftime))


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Geçici durum dosyası + boş rapor klasörü; çeviri servisi çağrılırsa test kırılır (ayrıca taklit edilmedikçe)."""
    reports = tmp_path / "reports"
    reports.mkdir()
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, content_dir=reports))
    monkeypatch.setattr(state_mod, "get_state", lambda: state_mod.StateStore(tmp_path / "state.json"))
    return SimpleNamespace(tmp=tmp_path, reports=reports, state_path=tmp_path / "state.json")


def _src(method: str, value):
    return type("Src", (), {method: lambda self, *a, **k: value})()


def _detector(*, macro=(), sectors=(), bist=None, watch=(), news=(), crypto_news=(), tech=(), ai=None):
    """Yeni süreç: durum diskten okunur, bütün kaynaklar taklittir."""
    det = nd.NewsDetector()
    det._macro_src = _src("snapshot", GlobalMacroSnapshot(list(macro)))
    det._sector_src = _src("snapshot", list(sectors))
    det._bist_src = _src("market_summary", bist)
    det._fetch_watchlist = lambda threshold: list(watch)
    det._crypto_src = _src("snapshot", [])
    det._crypto_news_src = _src("fetch_crypto_news", list(crypto_news))
    det._global_news_src = type("G", (), {"fetch_latest": lambda self: list(news),
                                          "_fetch_and_dedup": lambda self, sources: list(tech)})()
    det._ai = type("A", (), {"analyze_global_breaking_news": lambda self, text: ai(text) if ai else None})()
    return det


def _dax(as_of=AS_OF, pct=1.41):
    return MacroTicker("DAX", 26305.62, pct, prev=25939.9, as_of=as_of)


def _translator(monkeypatch, answer):
    """Google çeviri uç noktasının taklidi; ``answer(metin)`` çeviriyi verir, None → servis hatası."""
    calls: list[str] = []

    def fake_get(url, params=None, **kwargs):
        calls.append(params["q"])
        out = answer(params["q"])
        if out is None:
            raise translation.requests.ConnectionError("çeviri servisi yok")
        return type("R", (), {"raise_for_status": lambda self: None,
                              "json": lambda self: [[[out, params["q"], None, None, 10]], None, "en"]})()

    monkeypatch.setattr(translation.requests, "get", fake_get)
    return calls


# ---- 1) piyasa hareketi: verinin günü, tazelik, saklama süresi ----------------------------------------

def test_same_market_data_is_not_republished_on_the_next_run_day(env, monkeypatch):
    # Aynı veri (23.12 20:00) iki ayrı UTC gününde taranıyor: 23.12 22:30 UTC ve 24.12 06:05 UTC.
    _clock(monkeypatch, datetime(2026, 12, 24, 1, 30, tzinfo=TR_TZ))
    det = _detector(macro=[_dax()])
    first = det._scan_macro()
    assert [e.key for e in first] == ["macro:DAX:2026-12-23"]  # anahtar VERİNİN günü
    det.confirm(first[0])

    _clock(monkeypatch, datetime(2026, 12, 24, 9, 5, tzinfo=TR_TZ))
    assert _detector(macro=[_dax()])._scan_macro() == []


def test_stale_market_data_produces_no_event(env, monkeypatch):
    # Raporlanan örnek: 25.12 16:35'te, veri zamanı 23.12 20:00 olan DAX "yeni olay" diye yayınlandı.
    _clock(monkeypatch, datetime(2026, 12, 25, 16, 35, tzinfo=TR_TZ))
    assert _detector(macro=[_dax()])._scan_macro() == []
    # Zamanı bilinmeyen veri de olay üretmez.
    assert _detector(macro=[_dax(as_of=None)])._scan_macro() == []
    # Güncel veri (aynı seans) olay üretir.
    fresh = _dax(as_of=datetime(2026, 12, 25, 16, 20, tzinfo=TR_TZ))
    assert [e.key for e in _detector(macro=[fresh])._scan_macro()] == ["macro:DAX:2026-12-25"]


def test_bist_side_events_need_todays_session(env, monkeypatch):
    now = datetime(2026, 12, 25, 10, 20, tzinfo=TR_TZ)
    _clock(monkeypatch, now)
    yesterday, today = date(2026, 12, 24), date(2026, 12, 25)
    old = dict(
        sectors=[SectorMove("XBANK", "Bankacılık", 2.5, as_of=yesterday)],
        bist=MarketSummary("XU100", "11.000,00", "+%2,00", change_pct=2.0,
                           as_of=datetime(2026, 12, 24, 18, 10, tzinfo=TR_TZ)),
        watch=[StockMove("THYAO.IS", "THYAO", 300.0, 4.0, price_date="2026-12-24"),
               StockMove("GARAN.IS", "GARAN", 100.0, 4.0)],  # işlem günü bilinmiyor
    )
    det = _detector(**old)
    assert det._scan_sectors() == [] and det._scan_bist() == [] and det._scan_watchlist() == []

    new = dict(
        sectors=[SectorMove("XBANK", "Bankacılık", 2.5, as_of=today)],
        bist=MarketSummary("XU100", "11.000,00", "+%2,00", change_pct=2.0,
                           as_of=datetime(2026, 12, 25, 10, 5, tzinfo=TR_TZ)),
        watch=[StockMove("THYAO.IS", "THYAO", 300.0, 4.0, price_date="2026-12-25")],
    )
    det = _detector(**new)
    keys = [e.key for e in det._scan_sectors() + det._scan_bist() + det._scan_watchlist()]
    assert keys == ["sector:XBANK:2026-12-25", "bist:XU100:2026-12-25", "hisse:THYAO:2026-12-25"]


def test_market_seen_mark_is_kept_for_a_week(env, monkeypatch):
    _clock(monkeypatch, datetime(2026, 12, 24, 9, 5, tzinfo=TR_TZ))
    state_mod.get_state().save_seen_market_events({"macro:DAX:2026-12-23"})
    _clock(monkeypatch, datetime(2026, 12, 30, 9, 0, tzinfo=TR_TZ))  # 6 gün sonra
    assert "macro:DAX:2026-12-23" in state_mod.get_state().load_seen_market_events()
    _clock(monkeypatch, datetime(2027, 1, 2, 9, 0, tzinfo=TR_TZ))  # 9 gün sonra budanır
    assert state_mod.get_state().load_seen_market_events() == set()


# ---- 2) haber: saklama süresi, disk koruması, yayınlanamayan olay -------------------------------------

def test_news_seen_mark_is_kept_for_two_weeks_and_old_state_file_still_loads(env, monkeypatch):
    start = datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ)
    # Eski biçimli (değişmeyen) durum dosyası: anahtar -> ilk görülme zamanı.
    env.state_path.write_text(json.dumps({
        "seen_news": {"cryptonews:https://example.com/a": start.timestamp()},
        "seen_market_events": {"macro:DAX:2026-12-25": start.timestamp()},
        "seen_disclosures": {"X:Y:2026-12-25": start.timestamp()},
    }), encoding="utf-8")
    _clock(monkeypatch, datetime(2026, 12, 27, 12, 0, tzinfo=TR_TZ))  # 48 saat sonra
    st = state_mod.get_state()
    assert st.load_seen_news() == {"cryptonews:https://example.com/a"}
    assert st.load_seen_market_events() == {"macro:DAX:2026-12-25"}
    assert st.load_seen() == {"X:Y:2026-12-25"}
    _clock(monkeypatch, datetime(2027, 1, 7, 12, 0, tzinfo=TR_TZ))  # 13 gün sonra hâlâ duruyor
    assert state_mod.get_state().load_seen_news() == {"cryptonews:https://example.com/a"}
    _clock(monkeypatch, datetime(2027, 1, 9, 12, 0, tzinfo=TR_TZ))  # 15 gün sonra budanır
    assert state_mod.get_state().load_seen_news() == set()


def test_same_news_is_not_republished_after_24_hours(env, monkeypatch):
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase?utm=x", source="CoinDesk")
    _translator(monkeypatch, lambda text: TURKISH)
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    det = _detector(crypto_news=[item])
    events = det._scan_crypto_news()
    assert len(events) == 1
    det.confirm(events[0])
    _clock(monkeypatch, datetime(2026, 12, 26, 13, 0, tzinfo=TR_TZ))  # 25 saat sonra, yeni süreç
    assert _detector(crypto_news=[item])._scan_crypto_news() == []


def test_disk_guard_reads_the_source_link_written_in_the_report(env, monkeypatch):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    (env.reports / "2026-12-25-coinbase-acigi-dogruladi.json").write_text(json.dumps({
        "title": TURKISH, "tags": ["Kripto"],
        "body": "### Gelişme\nmetin\n\n> **Kaynak:** [CoinDesk](https://example.com/coinbase?utm=x)",
    }), encoding="utf-8")
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk")
    _translator(monkeypatch, lambda text: TURKISH)
    assert _detector(crypto_news=[item])._scan_crypto_news() == []  # durum dosyası boş olsa da


def test_unpublished_event_is_detected_again_by_the_next_process(env, monkeypatch):
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk")
    _translator(monkeypatch, lambda text: TURKISH)
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    for _ in range(2):  # kuyrukta kalıp yayınlanamadan biten koşu → sonraki koşu yeniden bulur
        det = _detector(macro=[_dax(as_of=datetime(2026, 12, 25, 11, 50, tzinfo=TR_TZ))], crypto_news=[item])
        assert [e.kind for e in det.scan()] == ["MAKRO_HAREKET", "KRIPTO_HAREKET"]
        assert det.scan() == []  # aynı süreçte ikinci kez kuyruğa girmez


def _stream(monkeypatch, det, outcomes):
    from esham import news_stream as ns

    monkeypatch.setattr(ns, "get_state", state_mod.get_state)
    monkeypatch.setattr(ns, "KapSource", lambda: type("K", (), {"latest_disclosures": lambda self: []})())
    monkeypatch.setattr(ns, "NewsDetector", lambda: det)
    monkeypatch.setattr(ns, "update_ticker_data", lambda: None)
    calls: list[str] = []

    def fake_run(event=None, disclosure=None, publish_social=True):
        calls.append(event.key)
        status, slug, boom = outcomes.pop(0)
        pipeline._set_status(status)
        if boom:
            raise RuntimeError("sosyal paylaşım hatası")
        return slug

    monkeypatch.setattr(ns, "run_news_report", fake_run)
    return ns.NewsStream(), calls


def _seen_on_disk(env) -> set[str]:
    data = json.loads(env.state_path.read_text(encoding="utf-8")) if env.state_path.exists() else {}
    return set(data.get("seen_news", {})) | set(data.get("seen_market_events", {}))


def test_event_is_marked_seen_only_after_the_publish_result(env, monkeypatch):
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk")
    key = "cryptonews:https://example.com/coinbase"
    _translator(monkeypatch, lambda text: TURKISH)
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))

    # 1. koşu: yayın hatası → işaret yok; 2. koşu: yeniden denenir ve yayınlanır → işaretlenir; 3. koşu: tekrar yok.
    stream, calls = _stream(monkeypatch, _detector(crypto_news=[item]), [("error", None, False)])
    stream.check_once()
    assert calls == [key] and key not in _seen_on_disk(env)

    stream, calls = _stream(monkeypatch, _detector(crypto_news=[item]), [("published", "slug", False)])
    stream.check_once()
    assert calls == [key] and key in _seen_on_disk(env)

    stream, calls = _stream(monkeypatch, _detector(crypto_news=[item]), [])
    stream.check_once()
    assert calls == []


def test_event_published_before_a_later_error_is_not_published_twice(env, monkeypatch):
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk")
    _translator(monkeypatch, lambda text: TURKISH)
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    # Rapor siteye yazıldı (published), ardından sosyal paylaşım patladı: çift yayın olmamalı.
    stream, calls = _stream(monkeypatch, _detector(crypto_news=[item]), [("published", None, True)])
    stream.check_once()
    assert len(calls) == 1 and "cryptonews:https://example.com/coinbase" in _seen_on_disk(env)
    stream, calls = _stream(monkeypatch, _detector(crypto_news=[item]), [])
    stream.check_once()
    assert calls == []


def test_event_that_keeps_failing_is_given_up_after_three_attempts(env, monkeypatch):
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk")
    _translator(monkeypatch, lambda text: TURKISH)
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    total = 0
    for _ in range(5):
        stream, calls = _stream(monkeypatch, _detector(crypto_news=[item]), [("blocked", None, False)])
        stream.check_once()
        total += len(calls)
    assert total == 3
    # Acil durdurma deneme sayılmaz: olay beklemede kalır.
    other = GlobalNewsItem(ENGLISH, "https://example.com/other", source="CoinDesk")
    for _ in range(4):
        stream, calls = _stream(monkeypatch, _detector(crypto_news=[other]), [("paused", None, False)])
        stream.check_once()
        assert len(calls) == 1


# ---- 3) dil: yabancı kaynak her zaman çevrilir, çevrilemeyen yayınlanmaz -------------------------------

def test_reported_headline_slips_past_the_stopword_check():
    # Hatanın kökü: stop-word sayımı bu başlığı "İngilizce değil" sayıyor.
    assert translation.is_mostly_english(ENGLISH) is False


@pytest.mark.parametrize("answer", [lambda text: None, lambda text: text, lambda text: text.upper(),
                                    lambda text: "Coinbase confirms exploit on Christmas, user funds safe"])
def test_forced_translation_never_returns_the_untranslated_text(monkeypatch, answer):
    calls = _translator(monkeypatch, answer)
    assert translation.translate_to_turkish(ENGLISH, force=True) == ""
    assert calls == [ENGLISH]  # ön kontrol atlandı: servis çağrıldı


def test_forced_translation_returns_the_turkish_text(monkeypatch):
    _translator(monkeypatch, lambda text: TURKISH)
    assert translation.translate_to_turkish(ENGLISH, force=True) == TURKISH


@pytest.mark.parametrize("scan,kwarg", [("_scan_crypto_news", "crypto_news"), ("_scan_tech_news", "tech"),
                                        ("_scan_global_news", "news")])
def test_foreign_headline_is_never_published_in_english(env, monkeypatch, scan, kwarg):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    title = ENGLISH if kwarg != "news" else "Coinbase confirms exploit as dollar yield jumps, user funds safe"
    assert translation.is_mostly_english(title) is False
    links = iter(range(10))

    def item():  # her deneme ayrı haber (çevrilemeyen kripto/teknoloji haberi kalıcı olarak elenir)
        return GlobalNewsItem(title, f"https://example.com/coinbase-{next(links)}", source="Reuters Business",
                              description="Coinbase confirms an exploit; user funds remain safe, exchange says.")

    # Çeviri servisi çalışmıyor ya da metni aynen geri veriyor → yayınlanmaz.
    for answer in (lambda text: None, lambda text: text):
        _translator(monkeypatch, answer)
        assert getattr(_detector(**{kwarg: [item()]}), scan)() == []
    # Model başlığı çevirmeden geri verdi → yine İngilizce yayınlanmaz.
    _translator(monkeypatch, lambda text: text)
    assert getattr(_detector(**{kwarg: [item()]}, ai=lambda text: f"SON DAKİKA: {title}"), scan)() == []

    # Çeviri çalışınca Türkçe başlık ve Türkçe gövde ile yayınlanır.
    _translator(monkeypatch, lambda text: TURKISH if text == title else "Coinbase açığı doğruladı; fonlar güvende.")
    events = getattr(_detector(**{kwarg: [item()]}), scan)()
    assert [(e.headline, e.details) for e in events] == [(TURKISH, "Coinbase açığı doğruladı; fonlar güvende.")]
    # Modelin Türkçe başlığı aynen kullanılır (yeniden çevrilmez).
    calls = _translator(monkeypatch, lambda text: "Coinbase açığı doğruladı; fonlar güvende.")
    events = getattr(_detector(**{kwarg: [item()]}, ai=lambda text: f"SON DAKİKA: {TURKISH}"), scan)()
    assert [e.headline for e in events] == [TURKISH] and title not in calls


@pytest.mark.parametrize("source", ["AA Ekonomi", "Sabah Ekonomi", "Hürriyet Ekonomi", "Investing.com TR"])
def test_turkish_source_is_neither_translated_nor_dropped(env, monkeypatch, source):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    calls = _translator(monkeypatch, lambda text: None)  # çağrılırsa hata verir
    title = "Merkez Bankası faiz kararını açıkladı"
    desc = "TCMB politika faizini sabit tuttu."
    item = GlobalNewsItem(title, "https://example.com/tcmb", source=source, description=desc)
    events = _detector(news=[item])._scan_global_news()
    assert [(e.headline, e.details) for e in events] == [(title, desc)]
    assert calls == []


# ---- 4) inceleme bulguları: disk koruması, borsanın yerel günü, hafta sonu, görünür uyarı ---------------

ET = -5 * 3600  # kış saati: New York UTC-5


def _nasdaq(as_of, pct=1.2):
    return MacroTicker("NASDAQ", 23000.0, pct, prev=22700.0, as_of=as_of, utc_offset=ET)


def _publish_report(env, name: str, body: str) -> None:
    (env.reports / name).write_text(json.dumps({"title": "x", "tags": [], "body": body}), encoding="utf-8")


def test_disk_guard_does_not_swallow_the_next_days_close(env, monkeypatch):
    # Pazartesi (21.12) DAX kapanışı Salı 09:05'te yayınlanır: anahtar Pazartesi, rapor dosyası Salı.
    monday_close = _dax(as_of=datetime(2026, 12, 21, 19, 35, tzinfo=TR_TZ))
    _clock(monkeypatch, datetime(2026, 12, 22, 9, 5, tzinfo=TR_TZ))
    det = _detector(macro=[monday_close])
    events = det._scan_macro()
    assert [e.key for e in events] == ["macro:DAX:2026-12-21"]
    det.confirm(events[0])
    _publish_report(env, "2026-12-22-dax-onceki-kapanisa-gore-1-41-26-305-62.json", events[0].details)

    # Salı içinde başka koşular: koruma devrede, başka bir olay da kalıcı işaret yazdırıyor.
    _clock(monkeypatch, datetime(2026, 12, 22, 12, 5, tzinfo=TR_TZ))
    det = _detector(macro=[monday_close])
    assert det._scan_macro() == []
    det._mark("hisse:THYAO:2026-12-22")  # başka bir piyasa olayı yayınlandı: _seen_keys diske yazılır

    # Çarşamba 09:05: Salı kapanışı yeni veridir, yayınlanmalı.
    _clock(monkeypatch, datetime(2026, 12, 23, 9, 5, tzinfo=TR_TZ))
    tuesday_close = _dax(as_of=datetime(2026, 12, 22, 19, 35, tzinfo=TR_TZ), pct=-1.2)
    assert [e.key for e in _detector(macro=[tuesday_close])._scan_macro()] == ["macro:DAX:2026-12-22"]


def test_disk_guard_still_blocks_the_same_data_when_state_is_lost(env, monkeypatch):
    monday_close = _dax(as_of=datetime(2026, 12, 21, 19, 35, tzinfo=TR_TZ))
    _clock(monkeypatch, datetime(2026, 12, 22, 9, 5, tzinfo=TR_TZ))
    event = _detector(macro=[monday_close])._scan_macro()[0]
    _publish_report(env, "2026-12-22-dax-onceki-kapanisa-gore-1-41-26-305-62.json", event.details)
    # Durum dosyası hiç yazılmadı (temiz konteyner): aynı veri yine de ikinci kez olay olmaz.
    _clock(monkeypatch, datetime(2026, 12, 22, 9, 20, tzinfo=TR_TZ))
    assert _detector(macro=[monday_close])._scan_macro() == []


def test_us_session_crossing_turkish_midnight_has_one_key(env, monkeypatch):
    # Aynı ABD seansı (22.12, New York): 23:06 TSİ ve ertesi gün 01:15 TSİ.
    _clock(monkeypatch, datetime(2026, 12, 22, 23, 10, tzinfo=TR_TZ))
    det = _detector(macro=[_nasdaq(datetime(2026, 12, 22, 23, 6, tzinfo=TR_TZ))])
    first = det._scan_macro()
    assert [e.key for e in first] == ["macro:NASDAQ:2026-12-22"]
    det.confirm(first[0])
    _clock(monkeypatch, datetime(2026, 12, 23, 9, 5, tzinfo=TR_TZ))
    assert _detector(macro=[_nasdaq(datetime(2026, 12, 23, 1, 15, tzinfo=TR_TZ))])._scan_macro() == []


def test_friday_us_close_is_reported_once_on_monday_morning(env, monkeypatch):
    friday_close = _nasdaq(datetime(2026, 12, 19, 0, 0, tzinfo=TR_TZ))  # Cuma 16:00 New York = Cumartesi 00:00 TSİ
    _clock(monkeypatch, datetime(2026, 12, 21, 9, 5, tzinfo=TR_TZ))  # Pazartesi sabahı: 57 saat sonra
    det = _detector(macro=[friday_close])
    events = det._scan_macro()
    assert [e.key for e in events] == ["macro:NASDAQ:2026-12-18"]
    det.confirm(events[0])
    _clock(monkeypatch, datetime(2026, 12, 21, 9, 20, tzinfo=TR_TZ))
    assert _detector(macro=[friday_close])._scan_macro() == []
    # Hafta içi aynı yaştaki veri (tatil) hâlâ eskidir; Pazartesi öğleden sonra Cuma kapanışı da eskidir.
    _clock(monkeypatch, datetime(2026, 12, 25, 9, 5, tzinfo=TR_TZ))
    assert _detector(macro=[_nasdaq(datetime(2026, 12, 23, 0, 0, tzinfo=TR_TZ))])._scan_macro() == []
    _clock(monkeypatch, datetime(2026, 12, 28, 19, 0, tzinfo=TR_TZ))
    assert _detector(macro=[_nasdaq(datetime(2026, 12, 26, 0, 0, tzinfo=TR_TZ))])._scan_macro() == []


@pytest.mark.parametrize("scan,kwarg", [("_scan_crypto_news", "crypto_news"), ("_scan_tech_news", "tech"),
                                        ("_scan_global_news", "news")])
def test_news_with_untranslatable_body_waits_then_is_given_up_with_a_warning(env, monkeypatch, capsys, scan, kwarg):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    title = "Coinbase confirms exploit as dollar yield jumps, user funds safe"
    item = GlobalNewsItem(title, "https://example.com/coinbase", source="Reuters Business",
                          description="Coinbase confirms an exploit; user funds remain safe, exchange says.")
    # Başlık çevriliyor, gövde çevrilemiyor → yayınlanmaz (İngilizce ya da boş gövdeyle çıkmaz), yeniden denenir.
    calls = _translator(monkeypatch, lambda text: TURKISH if text == title else None)
    for attempt in range(1, 4):
        det = _detector(**{kwarg: [item]})
        assert getattr(det, scan)() == [] and det.translation_drops == 1
        det._settle_service_failures()  # tek tük servis hatası (başlık çevrildi): deneme sayılır
        out = capsys.readouterr().out
        assert "::warning title=Haber çevrilemedi" in out and title[:40] in out
        assert ("bırakıldı" in out) is (attempt == 3)
    # 3 denemeden sonra bırakılır: bir daha model/çeviri çağrısı yapılmaz.
    calls.clear()
    assert getattr(_detector(**{kwarg: [item]}), scan)() == [] and calls == []

    # Arada çeviri düzelirse haber Türkçe gövdeyle yayınlanır ve sayaç temizlenir.
    other = GlobalNewsItem(title, "https://example.com/other", source="Reuters Business", description=item.description)
    assert getattr(_detector(**{kwarg: [other]}), scan)() == []
    _translator(monkeypatch, lambda text: TURKISH if text == title else "Coinbase açığı doğruladı; fonlar güvende.")
    events = getattr(_detector(**{kwarg: [other]}), scan)()
    assert [e.details for e in events] == ["Coinbase açığı doğruladı; fonlar güvende."]
    assert not any("other" in k for k in state_mod.get_state().get("publish_attempts", {}))


def test_translation_service_outage_and_run_summary_are_visible(env, monkeypatch, capsys):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    monkeypatch.setattr(translation, "_consecutive_failures", 0)
    items = [GlobalNewsItem(f"Bitcoin rally number {i} lifts crypto funds", f"https://example.com/{i}", source="CoinDesk")
             for i in range(4)]
    _translator(monkeypatch, lambda text: None)
    stream, calls = _stream(monkeypatch, _detector(crypto_news=items), [])
    stream.check_once()
    out = capsys.readouterr().out
    assert calls == [] and out.count("::warning title=Çeviri servisi hata veriyor") == 1
    assert "Çeviri özeti: bu koşuda 4 haber çevrilemediği için yayınlanmadı." in out


def test_given_up_event_raises_a_visible_warning(env, monkeypatch, capsys):
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk")
    _translator(monkeypatch, lambda text: TURKISH)
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    for _ in range(3):
        stream, _calls = _stream(monkeypatch, _detector(crypto_news=[item]), [("blocked", None, False)])
        stream.check_once()
    assert capsys.readouterr().out.count("::warning title=Olay yayınlanamadı") == 1


def test_attempt_counters_are_pruned_with_the_retention_period(env, monkeypatch):
    # Eski biçimli sayaç (zaman damgasız) okunur; akıştan düşen olayın girdisi 14 gün sonra budanır.
    env.state_path.write_text(json.dumps({"publish_attempts": {"event:news:https://example.com/eski": 2}}),
                              encoding="utf-8")
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    st = state_mod.get_state()
    assert st.bump_attempt("event:news:https://example.com/eski") == 3
    assert st.bump_attempt("event:news:https://example.com/yeni") == 1
    _clock(monkeypatch, datetime(2027, 1, 5, 12, 0, tzinfo=TR_TZ))  # 11 gün sonra
    st = state_mod.get_state()
    assert st.bump_attempt("event:news:https://example.com/ucuncu") == 1
    assert len(st.get("publish_attempts")) == 3
    _clock(monkeypatch, datetime(2027, 1, 12, 12, 0, tzinfo=TR_TZ))  # ilk ikisi 18 günlük, üçüncü 7 günlük
    st = state_mod.get_state()
    st.clear_attempt("yok")
    assert st.bump_attempt("event:news:https://example.com/dorduncu") == 1
    assert sorted(k.rsplit("/", 1)[1] for k in st.get("publish_attempts")) == ["dorduncu", "ucuncu"]


# ---- 5) çeviri kesintisi deneme saymaz; yalnız özel addan oluşan kısa açıklama haberi düşürmez -----------

def _outage_items():
    return [GlobalNewsItem(f"Bitcoin rally number {i} lifts crypto funds", f"https://example.com/{i}", source="CoinDesk")
            for i in range(4)]


def test_translation_outage_does_not_use_up_the_retry_budget(env, monkeypatch, capsys):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    # Servis tümden kapalı: 5 koşu boyunca hiçbir haber çevrilemiyor.
    _translator(monkeypatch, lambda text: None)
    for _ in range(5):
        monkeypatch.setattr(translation, "_consecutive_failures", 0)  # yeni süreç
        det = _detector(crypto_news=_outage_items())
        assert det.scan() == [] and det.translation_drops == 4
    out = capsys.readouterr().out
    assert "bırakıldı" not in out and "deneme sayılmadı" in out
    assert not state_mod.get_state().get("publish_attempts")
    # Servis dönünce haberler kayıp değil: hepsi yayınlanır.
    monkeypatch.setattr(translation, "_consecutive_failures", 0)
    _translator(monkeypatch, lambda text: TURKISH)
    assert len(_detector(crypto_news=_outage_items()).scan()) == 4


def test_isolated_service_error_and_unchanged_output_still_count_as_attempts(env, monkeypatch, capsys):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    title = "Bitcoin rally number 0 lifts crypto funds"
    item = GlobalNewsItem(title, "https://example.com/0", source="CoinDesk")
    # Servis çalışıyor ama bu başlığı aynen geri veriyor → deneme sayılır, 3 koşuda bırakılır.
    calls = _translator(monkeypatch, lambda text: text)
    for _ in range(3):
        monkeypatch.setattr(translation, "_consecutive_failures", 0)
        assert _detector(crypto_news=[item]).scan() == []
    assert "bırakıldı" in capsys.readouterr().out
    calls.clear()
    assert _detector(crypto_news=[item]).scan() == [] and calls == []

    # Tek tük servis hatası (kesinti değil: aynı koşuda başka çeviriler çalışıyor) da deneme sayılır.
    other = GlobalNewsItem("Ethereum whale moves record funds", "https://example.com/tek", source="CoinDesk")
    _translator(monkeypatch, lambda text: None)
    for _ in range(3):
        monkeypatch.setattr(translation, "_consecutive_failures", 0)
        assert _detector(crypto_news=[other]).scan() == []
    assert "bırakıldı" in capsys.readouterr().out


@pytest.mark.parametrize("desc,published", [
    ("Coinbase Global Inc. (COIN) Q4 2026", True),               # yalnız özel ad/sayı: çeviride aynen döner
    ("BTC-USD 98,450 | ETH-USD 3,410", True),
    ("coinbase confirms an exploit and says funds are safe", False),  # düz İngilizce cümle: çevrilmeliydi
    ("Coinbase Global Inc. (COIN) Q4 2026 Earnings Call Transcript And Full Management Commentary For Investors", False),
])
def test_short_description_of_only_names_does_not_drop_the_news(env, monkeypatch, desc, published):
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk", description=desc)
    _translator(monkeypatch, lambda text: TURKISH if text == ENGLISH else text)  # açıklama aynen geri dönüyor
    events = _detector(crypto_news=[item]).scan()
    assert [(e.headline, e.details) for e in events] == ([(TURKISH, "")] if published else [])


def test_names_only_description_is_not_dropped_into_the_report_when_service_is_down(env, monkeypatch):
    # Servis hatası "aynen döndü" değildir: kısa/özel adlı açıklamada da haber bekler (gövdesiz yayınlanmaz).
    _clock(monkeypatch, datetime(2026, 12, 25, 12, 0, tzinfo=TR_TZ))
    item = GlobalNewsItem(ENGLISH, "https://example.com/coinbase", source="CoinDesk",
                          description="Coinbase Global Inc. (COIN) Q4 2026")
    _translator(monkeypatch, lambda text: TURKISH if text == ENGLISH else None)
    assert _detector(crypto_news=[item]).scan() == []
