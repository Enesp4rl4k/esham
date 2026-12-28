"""Geç başlayan koşular, diğer gönderiler: ısı haritası, VİOP, açılış, haftalık özet, günlük tekillik (ağsız, sabit saat)."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest

from esham import market_text, pipeline
from esham.formatting import TR_TZ
from esham.jobs import publish_heatmap
from esham.publishing.content_store import ContentStore, ReportDraft
from esham.sources import MarketSummary, heatmap
from esham.sources.bars import PeriodChange
from esham.sources.viop import ViopQuote

import test_producers_neutral as P
from test_producers_neutral import fakes  # noqa: F401 — sahte kaynaklar (autouse)

T = lambda *a: datetime(*a, tzinfo=TR_TZ)  # noqa: E731
DATA = T(2026, 12, 23, 14, 5)  # Çarşamba


# ---- ısı haritası --------------------------------------------------------------------------------

def _heatmap_post(monkeypatch, now, data) -> str:
    monkeypatch.setattr(publish_heatmap, "generate_heatmap", lambda path: data)
    monkeypatch.setattr(publish_heatmap, "SocialPublisher", P._Social)
    assert publish_heatmap.run_heatmap(now=now)
    return P._Social.posts[-1].splitlines()[0]


@pytest.mark.parametrize("now,head", [
    (T(2026, 12, 23, 14, 10), "🔥 Güncel BIST30 ısı haritası · veri: 23 Aralık 14:05"),   # zamanında
    (T(2026, 12, 23, 20, 10), "🔥 Güncel BIST30 ısı haritası · veri: 23 Aralık 14:05"),   # 6 saat geç, aynı gün
    (T(2026, 12, 24, 0, 40), "🔥 BIST30 ısı haritası · veri: 23 Aralık 14:05"),           # gece yarısını aştı
    (T(2026, 12, 26, 12, 0), "🔥 BIST30 ısı haritası · veri: 23 Aralık 14:05"),           # hafta sonu
])
def test_heatmap_says_current_only_on_the_data_day(monkeypatch, now, head):
    assert _heatmap_post(monkeypatch, now, heatmap.HeatmapData(DATA, DATA)) == head


def test_heatmap_unknown_or_mixed_data_time(monkeypatch):
    now = T(2026, 12, 23, 14, 10)
    assert _heatmap_post(monkeypatch, now, heatmap.HeatmapData(None, None)) == (
        "🔥 BIST30 ısı haritası · veri zamanı bilinmiyor")
    assert _heatmap_post(monkeypatch, now, heatmap.HeatmapData(T(2026, 12, 22, 18, 9), DATA)) == (
        "🔥 BIST30 ısı haritası · veri: 22 Aralık 18:09 – 23 Aralık 14:05")


@pytest.mark.parametrize("stamps,expected", [
    ([int(DATA.timestamp())] * 2, heatmap.HeatmapData(DATA, DATA)),
    ([int(DATA.timestamp()), None], heatmap.HeatmapData(None, None)),  # biri bilinmiyorsa uydurulmaz
])
def test_heatmap_source_reads_trade_time(monkeypatch, tmp_path, stamps, expected):
    times = dict(zip(["A.IS", "B.IS"], stamps))

    def get(url, **kw):
        meta = {"regularMarketPrice": 10.0, "chartPreviousClose": 9.0, "regularMarketVolume": 5,
                "regularMarketTime": times[url.rsplit("/", 1)[1]]}
        return type("R", (), {"raise_for_status": lambda self: None,
                              "json": lambda self: {"chart": {"result": [{
                                  "meta": meta, "timestamp": [int(DATA.timestamp())],
                                  "indicators": {"quote": [{"close": [10.0]}]}}]}}})()

    monkeypatch.setattr(heatmap, "retry_get", get)
    monkeypatch.setattr(heatmap, "BIST30_SYMBOLS", list(times))
    assert heatmap.generate_heatmap(tmp_path / "h.png") == expected
    assert (tmp_path / "h.png").stat().st_size > 0


# ---- VİOP ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("fetched,label", [
    (DATA, "veri alınma: 23 Aralık 14:05"),
    (T(2026, 12, 24, 0, 40), "veri alınma: 24 Aralık 00:40"),
    (None, "veri zamanı bilinmiyor"),
])
def test_viop_carries_data_time(monkeypatch, fetched, label):
    monkeypatch.setattr(P._Viop, "market_quote",
                        lambda self: ViopQuote("XU030", "11.000,00", "+%1,00", fetched_at=fetched))
    assert pipeline.run_viop_report(publish=True)
    (d,), (post,) = P._Store.drafts, P._Social.posts
    assert d.title == f"VİOP Piyasa & Teminat Stresi Raporu ({label})"
    assert d.slug == "viop-piyasa-teminat-stresi-raporu"
    assert post.startswith(f"VİOP piyasa görünümü ({label}): BIST 30")


# ---- açılış --------------------------------------------------------------------------------------

def _bist(as_of, market_open) -> MarketSummary:
    return MarketSummary(**{**P.SUMMARY.__dict__, "as_of": as_of, "market_open": market_open})


@pytest.mark.parametrize("as_of,market_open,now,reason", [
    (T(2026, 12, 23, 10, 5), True, T(2026, 12, 23, 10, 20), None),                 # zamanında
    (T(2026, 12, 23, 16, 5), True, T(2026, 12, 23, 16, 20), None),                 # 6 saat geç, seans açık
    (T(2026, 12, 23, 18, 10), False, T(2026, 12, 23, 18, 30), "seans kapandı"),
    (T(2026, 12, 23, 18, 10), None, T(2026, 12, 23, 21, 0), "seans saati geçti"),
    (T(2026, 12, 23, 10, 5), None, T(2026, 12, 23, 10, 20), None),
    (T(2026, 12, 23, 18, 10), False, T(2026, 12, 24, 0, 40), "açılış verisi yok"),  # gece yarısını aştı
    (T(2026, 12, 25, 18, 10), False, T(2026, 12, 26, 11, 0), "açılış verisi yok"),  # hafta sonu
])
def test_opening_only_before_session_end(monkeypatch, caplog, as_of, market_open, now, reason):
    b = _bist(as_of, market_open)
    got = market_text.opening_block_reason(b, now)
    assert (got is None) if reason is None else (reason in got)
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: b)
    monkeypatch.setattr(pipeline, "_now", lambda: pytest.fail("saat enjekte edilmeli"))
    slug = pipeline.run_opening_report(publish_social=True, now=now)
    assert bool(slug) is (reason is None) and bool(P._Social.posts) is (reason is None)
    if reason:
        assert "Açılış raporu üretilmedi" in caplog.text and reason in caplog.text


# ---- haftalık özet -------------------------------------------------------------------------------

WEEK = PeriodChange(pct=-1.39, base_date=date(2026, 12, 18), last_date=date(2026, 12, 25), last_close=10000.0)


def _weekly(monkeypatch, tmp_path):
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: _bist(T(2026, 12, 25, 18, 10), False))
    monkeypatch.setattr(P._Bist, "weekly_change", lambda self: WEEK)
    monkeypatch.setattr(pipeline, "ContentStore", lambda: ContentStore(tmp_path / "reports", tmp_path / "cards"))
    monkeypatch.setattr(pipeline, "_now", lambda: pytest.fail("saat enjekte edilmeli"))


@pytest.mark.parametrize("now", [
    T(2026, 12, 25, 18, 30),  # zamanında (Cuma)
    T(2026, 12, 26, 0, 30),   # 6 saat geç, gece yarısını aştı
    T(2026, 12, 26, 12, 0),   # hafta sonu
    T(2026, 12, 28, 8, 0),    # Pazartesi'ye sarktı
])
def test_weekly_label_comes_from_last_trading_day(monkeypatch, tmp_path, now):
    _weekly(monkeypatch, tmp_path)
    assert pipeline.run_weekly_summary(publish_social=False, now=now)
    (path,) = (tmp_path / "reports").glob("*.json")
    assert json.loads(path.read_text(encoding="utf-8"))["title"] == "Haftalık Piyasa Özeti — 25 Aralık 2026 haftası"


@pytest.mark.parametrize("old_title_day", [25, 26])  # eski kod etiketi koşu gününden alıyordu
def test_weekly_not_republished_over_old_record(monkeypatch, tmp_path, old_title_day):
    _weekly(monkeypatch, tmp_path)
    _old_record(tmp_path, f"2026-12-{old_title_day}-haftalik-piyasa-ozeti-{old_title_day}-aralik-2026-haftasi.json",
                f"2026-12-{old_title_day}T16:00:00Z")
    assert pipeline.run_weekly_summary(publish_social=True, now=T(2026, 12, 28, 8, 0)) is None
    assert P._Social.posts == []


def test_previous_weeks_record_does_not_block(monkeypatch, tmp_path):
    _weekly(monkeypatch, tmp_path)
    _old_record(tmp_path, "2026-12-18-haftalik-piyasa-ozeti-18-aralik-2026-haftasi.json", "2026-12-18T16:00:00Z")
    assert pipeline.run_weekly_summary(publish_social=False, now=T(2026, 12, 25, 18, 30))


# ---- günlük tekillik: Türkiye günü, eski (UTC günlü) kayıtlarla uyumlu -----------------------------

def _old_record(tmp_path, name, published_at):
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "reports" / name).write_text(json.dumps({"publishedAt": published_at}), encoding="utf-8")


def _daily(at, title="Günün Raporu", slug="bist-kuresel-piyasalar-gunun-raporu") -> ReportDraft:
    return ReportDraft(title=title, slug=slug, category="bist", summary="Özet.", body="Metin.",
                       published_at=at.astimezone(timezone.utc))


def _decide(tmp_path, draft) -> str:
    return ContentStore(tmp_path / "reports", tmp_path / "cards").prepare(draft)


def test_report_after_midnight_does_not_collide_with_previous_day(tmp_path):
    store = ContentStore(tmp_path / "reports", tmp_path / "cards")
    assert store.publish(_daily(T(2026, 12, 22, 8, 30)))
    late = _daily(T(2026, 12, 23, 0, 30))  # UTC günü hâlâ 22 Aralık
    assert late.filename().startswith("2026-12-23-")
    assert store.publish(late)
    assert len(list((tmp_path / "reports").glob("*.json"))) == 2
    assert _decide(tmp_path, _daily(T(2026, 12, 23, 8, 30))) == "duplicate"


@pytest.mark.parametrize("name,published,now", [
    # zamanında yazılmış eski kayıt
    ("2026-12-23-bist-kuresel-piyasalar-gunun-raporu.json", "2026-12-23T05:30:00Z", T(2026, 12, 23, 14, 30)),
    # eski kod 00:30 TSİ'de yazdı: adı UTC günü (22), Türkiye günü 23
    ("2026-12-22-bist-kuresel-piyasalar-gunun-raporu.json", "2026-12-22T21:30:00Z", T(2026, 12, 23, 8, 30)),
    # eski "sabah raporu" adı
    ("2026-12-23-bist-kuresel-piyasalar-sabah-raporu.json", "2026-12-23T05:30:00Z", T(2026, 12, 23, 14, 30)),
])
def test_old_records_still_block_a_second_publish(tmp_path, name, published, now):
    _old_record(tmp_path, name, published)
    assert _decide(tmp_path, _daily(now)) == "duplicate"


@pytest.mark.parametrize("token,title", [("viop-piyasa", "VİOP Piyasa Raporu"),
                                         ("bist-seans-acilisi", "BIST Seans Açılışı (23.12.2026)")])
def test_single_per_day_assets_use_turkish_day(tmp_path, token, title):
    _old_record(tmp_path, f"2026-12-22-{token}-eski.json", "2026-12-22T21:30:00Z")  # Türkiye günü 23
    assert _decide(tmp_path, _daily(T(2026, 12, 23, 10, 20), title, None)) == "duplicate"
    assert _decide(tmp_path, _daily(T(2026, 12, 24, 10, 20), title, None)) == "ok"
