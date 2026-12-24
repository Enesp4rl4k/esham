"""Raporun ``sources`` listesi yalnız o raporda gerçekten kullanılan veri kaynaklarını içerir (ağsız, sabit saat)."""
from __future__ import annotations

from dataclasses import replace

import pytest

import test_producers_neutral as P
from esham import analysis, pipeline
from esham.sources import MarketSnapshot
from esham.sources.global_macro import GlobalMacroSnapshot
from esham.sources.news_detector import MarketEvent

fakes = P.fakes  # aynı sahte kaynaklar (autouse)
BIST = replace(P.SUMMARY, source="Yahoo Finance")


class _NoKap:
    def latest_disclosures(self, days=1):
        return []


class _NoMacro:
    def snapshot(self):
        return GlobalMacroSnapshot(tickers=[])

    def fetch_closes(self, *a, **k):
        return [1.0, 2.0]


@pytest.fixture(autouse=True)
def _bist_source(monkeypatch):
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: BIST)
    monkeypatch.setattr("esham.sources.crypto.CryptoSource.fetch_closes", lambda self, *a, **k: [1.0, 2.0])


def _sources() -> list[str]:
    (draft,) = P._Store.drafts
    return draft.sources


def _morning(monkeypatch, **data) -> list[str]:
    monkeypatch.setattr(pipeline, "gather_snapshot", lambda: MarketSnapshot(**data))
    assert pipeline.run_morning_report(publish_social=False, now=P.NOW)
    return _sources()


def test_morning_without_any_data_has_no_sources(monkeypatch):
    assert _morning(monkeypatch) == []


def test_morning_lists_only_what_it_used(monkeypatch):
    assert _morning(monkeypatch, bist=BIST) == ["Yahoo Finance"]


def test_morning_with_kap(monkeypatch):
    assert _morning(monkeypatch, disclosures=list(P.DISCLOSURES)) == ["KAP"]


def test_morning_tradingview_bist_is_not_labelled_yahoo(monkeypatch):
    # TradingView yedeği zaman damgası vermez: endeks rakamı rapora yazılmaz, kaynağı da listelenmez.
    assert _morning(monkeypatch, bist=replace(BIST, source="TradingView", as_of=None)) == []


def test_weekly_without_kap(monkeypatch):
    monkeypatch.setattr(pipeline, "KapSource", _NoKap)
    assert pipeline.run_weekly_summary(publish_social=False, now=P.NOW)
    assert _sources() == ["Yahoo Finance"]


def test_weekly_with_kap():
    assert pipeline.run_weekly_summary(publish_social=False, now=P.NOW)
    assert _sources() == ["Yahoo Finance", "KAP"]


def test_opening_names_the_providers(monkeypatch):
    monkeypatch.setattr(P._Bist, "market_summary", lambda self: replace(BIST, market_open=True))
    assert pipeline.run_opening_report(publish_social=False, now=P.NOW.replace(hour=18, minute=15))
    # sahte VİOP kotasyonunda vadeli yok → TradingView kullanılmadı
    assert _sources() == ["Yahoo Finance"]


def test_closing_names_the_providers():
    assert pipeline.run_closing_report(publish_social=False, now=P.NOW)
    assert _sources() == ["Yahoo Finance", "TradingView"]


def test_sector_report_data_is_yahoo():
    assert pipeline.run_sector_report(publish_social=False)
    assert _sources() == ["Yahoo Finance"]


def test_gundem_has_no_known_source():
    assert pipeline.run_gundem_report("Başlık", "Gövde metni.", "Özet.", publish_social=False)
    assert _sources() == []


def test_kap_notice_source_is_not_the_ticker():
    assert pipeline.run_news_report(disclosure=P.DISCLOSURES[0], publish_social=False)
    assert _sources() == ["KAP"]


def _event(kind, **kw) -> MarketEvent:
    return MarketEvent(kind=kind, label="VIX", change_pct=1.8, value_str="16,10", change_str="+%1,80",
                       headline="Gelişme başlığı burada yazıyor.", key="k", **kw)


@pytest.mark.parametrize("kind,expected", [
    ("MAKRO_HAREKET", ["Yahoo Finance"]),
    ("HISSE_HAREKET", ["Yahoo Finance"]),
    ("TEKNOLOJI_HAREKET", []),
    ("KRIPTO_HAREKET", []),
    ("SON_DAKIKA", []),
    ("BIST_HAREKET", []),
])
def test_event_without_source_name_prints_no_default(monkeypatch, kind, expected):
    monkeypatch.setattr(pipeline, "GlobalMacroSource", _NoMacro)
    assert pipeline.run_news_report(event=_event(kind), publish_social=False)
    (draft,) = P._Store.drafts
    assert draft.sources == expected
    for name in ("TechCrunch", "CoinDesk", "Küresel Haber Ajansları", "/ BIST"):
        assert name not in draft.facts


def test_event_keeps_its_own_source_name():
    assert pipeline.run_news_report(event=_event("SON_DAKIKA", source_name="AA Ekonomi"), publish_social=False)
    assert _sources() == ["AA Ekonomi"]


@pytest.mark.parametrize("source,extra,expected", [
    ("Belge metni", {}, []),
    ("https://www.kap.org.tr/tr/Bildirim/1", {}, ["KAP"]),
    ("Bildirim metni", {"from_kap": True}, ["KAP"]),
])
def test_ipo_sources(monkeypatch, source, extra, expected):
    P._with_llm_json(P.IPO_JSON, lambda: analysis.analyze_ipo_document(
        source, "A A.Ş.", "AAAAA", make_pdf=False, **extra))
    assert _sources() == expected


def test_financial_analysis_of_unknown_document_has_no_source():
    P._with_llm_json(P.FIN_JSON, lambda: analysis.analyze_company_report("Belge metni", "A A.Ş."))
    assert _sources() == []


def test_bist_source_records_which_provider_answered():
    from esham.sources.bist import BistSource

    tv = BistSource()._parse_tv({"data": [{"s": "BIST:XU100", "d": ["XU100", 100.0, 1.0, 99.0, 101.0, 98.0, 5]}]},
                                "BIST:XU100")
    assert tv is not None and tv.source == "TradingView"
    yahoo = BistSource()._parse_yahoo({"chart": {"result": [{
        "meta": {"regularMarketPrice": 100.0, "chartPreviousClose": 99.0},
        "indicators": {"quote": [{"close": [99.0, 100.0], "open": [98.0, 99.5]}]},
    }]}})
    assert yahoo is not None and yahoo.source == "Yahoo Finance"
