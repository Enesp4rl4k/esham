"""Geç başlayan koşular: kapanış raporu verinin işlem gününe aittir; günlük rapor "sabah" demez (ağsız, sabit saat)."""
from __future__ import annotations

from datetime import datetime

import pytest

from esham import market_text, pipeline
from esham.formatting import TR_TZ
from esham.publishing import outbox as outbox_mod
from esham.publishing import social as social_mod
from esham.publishing.content_store import ContentStore
from esham.sources import MarketSnapshot, MarketSummary

import test_producers_neutral as P
from test_producers_neutral import fakes  # noqa: F401 — sahte kaynaklar (autouse)

T = lambda *a: datetime(*a, tzinfo=TR_TZ)  # noqa: E731


def _bist(as_of, **kw) -> MarketSummary:
    return MarketSummary(**{**P.SUMMARY.__dict__, "as_of": as_of, **kw})


TUE = T(2026, 12, 22, 18, 10)
FRI = T(2026, 12, 25, 18, 10)
HALF = T(2026, 10, 28, 12, 40)


@pytest.mark.parametrize("as_of,now,produces", [
    (TUE, T(2026, 12, 22, 18, 15), True),    # zamanında
    (TUE, T(2026, 12, 22, 23, 50), True),
    (TUE, T(2026, 12, 23, 0, 40), True),     # gece yarısını aşan geç koşu
    (TUE, T(2026, 12, 23, 9, 29), True),
    (TUE, T(2026, 12, 23, 9, 30), False),    # yeni seans
    (TUE, T(2026, 12, 23, 18, 15), False),
    (FRI, T(2026, 12, 26, 1, 0), True),      # Cuma kapanışı, Cumartesi 01:00
    (FRI, T(2026, 12, 27, 1, 0), False),     # Pazar
    (FRI, T(2026, 12, 28, 0, 40), False),    # Pazartesi gecesi
    (HALF, T(2026, 10, 28, 18, 15), True),   # yarım gün seansı
    (HALF, T(2026, 10, 29, 18, 15), False),  # tatil günü koşusu, veri önceki günün
    (T(2026, 12, 22, 15, 0), T(2026, 12, 22, 23, 0), False),  # yarım veri
    (TUE, T(2026, 12, 21, 23, 0), False),    # veri gelecekte
    (None, T(2026, 12, 22, 18, 15), False),  # veri yok
])
def test_closing_decision(as_of, now, produces):
    b = _bist(as_of)
    reason = market_text.closing_block_reason(b, now)
    assert (reason is None) is produces, reason
    assert (market_text.bist_close(b, now) is not None) is produces


@pytest.mark.parametrize("market_open", [True, None])
def test_closing_refused_while_session_open_or_unknown(market_open):
    assert market_text.bist_close(_bist(TUE, market_open=market_open), T(2026, 12, 23, 0, 40)) is None


def _use_real_store(monkeypatch, tmp_path, as_of):
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: _bist(as_of))
    monkeypatch.setattr(pipeline, "ContentStore", lambda: ContentStore(tmp_path / "reports", tmp_path / "cards"))
    monkeypatch.setattr(pipeline, "_now", lambda: pytest.fail("saat enjekte edilmeli"))


def test_late_closing_names_the_trade_date_and_publishes_once(monkeypatch, tmp_path):
    _use_real_store(monkeypatch, tmp_path, TUE)
    assert pipeline.run_closing_report(now=T(2026, 12, 22, 23, 50))
    (post,) = P._Social.posts
    assert "22.12.2026 seansını" in post and "bugün" not in post.lower()
    # 05:00 TSİ = ertesi UTC günü: dosya adı değişse de aynı işlem günü ikinci kez yayınlanmaz.
    assert pipeline.run_closing_report(now=T(2026, 12, 23, 5, 0)) is None
    assert len(P._Social.posts) == 1
    assert len(list((tmp_path / "reports").glob("*.json"))) == 1


def test_next_session_closing_logs_reason(monkeypatch, tmp_path, caplog):
    _use_real_store(monkeypatch, tmp_path, TUE)
    assert pipeline.run_closing_report(now=T(2026, 12, 23, 9, 30)) is None
    assert "yeni seans saati geldi; veri 22.12.2026" in caplog.text
    assert P._Social.posts == []


@pytest.mark.parametrize("now", [T(2026, 12, 23, 10, 20), T(2026, 12, 23, 21, 0)])
def test_daily_report_label_carries_data_time_not_morning(monkeypatch, now):
    b = _bist(T(2026, 12, 23, 10, 5), market_open=True)
    monkeypatch.setattr(pipeline, "gather_snapshot", lambda: MarketSnapshot(bist=b))
    monkeypatch.setattr(pipeline, "SocialPublisher", social_mod.SocialPublisher)
    monkeypatch.setattr(social_mod, "get_state", lambda: type("S", (), {
        "get_daily_post_count": lambda self: 0, "increment_daily_post_count": lambda self: None})())
    P._Store.drafts = []
    assert pipeline.run_morning_report(now=now)
    (d,) = P._Store.drafts
    assert d.title == "BIST & Küresel Piyasalar Günün Raporu (BIST verisi: 23 Aralık, 10:05)"
    assert d.resolved_slug() == "bist-kuresel-piyasalar-gunun-raporu-2026-12-23"
    (entry,) = outbox_mod.load_entries(outbox_mod.outbox_path())
    text = entry["text"]
    assert text.startswith("Günün raporu (BIST verisi: 23 Aralık, 10:05)")
    assert "sabah" not in " ".join([d.title, d.summary, d.body, text]).lower()


def test_daily_report_without_bist_time_says_no_data(monkeypatch):
    monkeypatch.setattr(pipeline, "gather_snapshot", lambda: MarketSnapshot(bist=_bist(None)))
    P._Store.drafts = []
    assert pipeline.run_morning_report(publish_social=False, now=T(2026, 12, 23, 21, 0))
    assert P._Store.drafts[0].title.endswith("(BIST verisi yok)")
