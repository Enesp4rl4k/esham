"""Kaynakta tarih yoksa bugünün/çekiliş tarihi YAZILMAZ; bilinmeyen tarihli veri güncel sayılmaz (ağsız, sabit saat)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from esham import freshness, pipeline, scheduler
from esham.mcp import server
from esham.sources import viop
from esham.sources.kap import KapSource
from esham.sources.macro_radar import MacroRadarAnalyzer
from esham.sources.turib import TuribIndexValue, TuribProductPrice, TuribSource
from esham.sources.viop import ViopMarginSnapshot, ViopQuote, ViopSource

NOW = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)
FIXTURE = Path(__file__).parent / "fixtures" / "takasbank_viop_synthetic.html"
DATED_HEADING = "26.11.2026 Tarihli"


class _Resp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def _page_snapshot(monkeypatch, dated: bool) -> ViopMarginSnapshot:
    text = FIXTURE.read_text(encoding="utf-8")
    assert DATED_HEADING in text
    if not dated:
        text = text.replace(DATED_HEADING, "Güncel")
    monkeypatch.setattr(viop.requests, "get", lambda *a, **k: _Resp(text))
    snap = ViopSource().margin_snapshot()
    assert snap is not None
    return snap


def _unknown() -> ViopMarginSnapshot:
    return ViopMarginSnapshot(None, 1000, 1_000_000.0, 1_000_000_000.0, 0.1)


def _quote() -> ViopQuote:
    return ViopQuote("XU030", "15.000,00", "+%0,50", "XU030D", "15.300,00", "+%0,40", None, 15000.0, 15300.0,
                     fetched_at=NOW)


def test_takasbank_page_with_date_keeps_it(monkeypatch):
    snap = _page_snapshot(monkeypatch, dated=True)
    assert snap.data_date == snap.as_of == "26.11.2026"


def test_takasbank_page_without_date_is_unknown(monkeypatch):
    snap = _page_snapshot(monkeypatch, dated=False)
    assert snap.data_date is None
    assert snap.as_of == "tarih bilinmiyor"


@pytest.mark.parametrize("extra,expected", [({"as_of": "2026-11-26"}, "2026-11-26"), ({}, None), ({"as_of": None}, None)])
def test_custom_api_date(extra, expected):
    snap = ViopSource()._parse_margin({"snapshot": {"required_margin_total_tl": 10.0}, **extra})
    assert snap.data_date == expected


class _Viop:
    def market_quote(self):
        return _quote()

    def margin_snapshot(self):
        return _unknown()


def test_viop_report_without_data_date_is_not_published(monkeypatch):
    drafts, posts, saved = [], [], []

    class _Store:
        def publish(self, draft, prepared=False):
            drafts.append(draft)
            return Path("x.json")

    class _Social:
        def broadcast(self, message, *a, **k):
            posts.append(message)

    class _State:
        def get_margin_prev_pct(self):
            return 0.05

        def get_margin_prev_date(self):
            return "2026-11-25"

        def set_margin_prev_pct(self, pct, data_date=None):
            saved.append((pct, data_date))

    monkeypatch.setattr(pipeline, "ViopSource", _Viop)
    monkeypatch.setattr(pipeline, "ContentStore", _Store)
    monkeypatch.setattr(pipeline, "SocialPublisher", _Social)
    monkeypatch.setattr(pipeline, "_render_card", lambda spec: None)
    monkeypatch.setattr("esham.state.get_state", lambda: _State())

    assert pipeline.run_viop_report(publish=True, publish_social=True) is None

    assert drafts == posts == saved == []


def test_scheduler_does_not_alert_without_data_date(monkeypatch):
    posts, saved = [], []
    monkeypatch.setattr(scheduler, "ViopSource", _Viop)
    monkeypatch.setattr(scheduler, "run_viop_report", lambda **k: None)
    monitor = scheduler.MarginWatcher.__new__(scheduler.MarginWatcher)
    monitor.jump_threshold, monitor._prev_pct, monitor._prev_date = 0.05, 0.01, "2026-11-25"
    monitor.social = type("S", (), {"broadcast": lambda s, m: posts.append(m)})()
    monitor._state = type("T", (), {"set_margin_prev_pct": lambda s, *a: saved.append(a)})()
    monitor.check()
    assert posts == saved == []
    assert (monitor._prev_pct, monitor._prev_date) == (0.01, "2026-11-25")


def test_mcp_viop_says_unknown(monkeypatch):
    monkeypatch.setattr(server, "ViopSource", _Viop)
    assert server.bist_viop_durum()["takasbank_teminat"]["veri_tarihi"] == "tarih bilinmiyor"


def test_viop_basis_keeps_fetch_time_apart_from_data_date():
    res = MacroRadarAnalyzer(type("V", (), {"market_quote": lambda s: _quote()})()).get_viop_basis()
    out = res.to_dict()
    assert out["veri_tarihi"] is None
    assert out["veri_tarihi_notu"] == "veri tarihi bilinmiyor"
    assert out["alinma_zamani"] == "2026-11-27T18:00:00+03:00"


@pytest.mark.parametrize("raw,expected", [("26.11.2026 18:10:00", "2026-11-26"), (None, ""), ("", ""), ("dün", "")])
def test_kap_publish_date(raw, expected):
    assert KapSource._parse_date(raw) == expected


def test_mcp_disclosure_without_date_says_unknown(monkeypatch):
    disclosure = KapSource()._to_disclosure({"kapTitle": "A A.Ş.", "subject": "Özel Durum"})
    monkeypatch.setattr(server, "KapSource", lambda: type("K", (), {"latest_disclosures": lambda s: [disclosure]})())
    out = server.bist_kap_bildirimleri(sadece_onemli=False)
    assert out[0]["tarih"] == "veri tarihi bilinmiyor"


def _turib(monkeypatch, index_date: str | None, product_date: str | None):
    """None: o kaynaktan hiç satır gelmedi; "": satır var ama tarihsiz."""
    monkeypatch.setattr(TuribSource, "fetch_latest_index", lambda self, code: None if index_date is None else
                        TuribIndexValue(code=code, name=code, price=100.0, change_pct=0.0, high=1.0, low=1.0, volume=1.0, date=index_date))
    monkeypatch.setattr(TuribSource, "fetch_latest_product_price", lambda self, name: None if product_date is None else
                        TuribProductPrice(product=name, price_tl_kg=1.0, avg_price_tl_kg=1.0, change_pct=0.0,
                                          volume_kg=1.0, volume_tl=1.0, high=1.0, low=1.0, date=product_date))
    return TuribSource().snapshot()


def test_turib_snapshot_date_is_oldest_row_date(monkeypatch):
    assert _turib(monkeypatch, "2026-11-27", "2026-11-25").date == "2026-11-25"


@pytest.mark.parametrize("index_date,product_date", [(None, None), ("2026-11-27", ""), ("", "2026-11-27")])
def test_turib_snapshot_without_date_is_unknown(monkeypatch, index_date, product_date):
    assert _turib(monkeypatch, index_date, product_date).date == ""


def test_mcp_turib_without_date_says_unknown(monkeypatch):
    _turib(monkeypatch, None, None)
    assert server.turib_piyasa_ozeti()["tarih"] == "veri tarihi bilinmiyor"


def test_unknown_date_is_never_fresh():
    assert freshness.market_as_of_status(None, NOW) == "unknown"
    meta = freshness.build_section_meta({"spotCommodities": [{"asOf": ""}]}, NOW.isoformat())
    assert meta["spotCommodities"]["status"] == "missing"
    for value in (None, _unknown().as_of):
        status = freshness._ts_status(NOW, "x", "x", "x", "x", value, 100)
        assert (status.status, status.as_of) == ("missing", None)
