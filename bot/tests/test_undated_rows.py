"""Tarihsiz satır "güncel" sayılmaz; alınma zamanı veri tarihi yerine geçmez (ağ yok, sabit saat)."""
import json
from datetime import datetime, timezone

from esham import freshness
from esham.sources import regional_arbitrage
from esham.sources.tmo import TmoSource

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
FETCHED = "2026-11-24T10:00:00+00:00"


def _w(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def _meta(rows):
    return freshness.build_section_meta({"spotCommodities": rows}, FETCHED)["spotCommodities"]


def test_all_rows_dated_is_fresh():
    m = _meta([{"asOf": "2026-11-23"}, {"asOf": "2026-11-20"}])
    assert (m["status"], m["asOf"], m["undatedCount"]) == ("fresh", "2026-11-20", 0)


def test_one_undated_row_is_not_fresh_and_is_counted():
    m = _meta([{"asOf": "2026-11-23"}, {"asOf": ""}, {"name": "x"}])
    assert (m["status"], m["asOf"], m["undatedCount"]) == ("stale", "2026-11-23", 2)


def test_no_dated_row_stays_missing_with_count():
    m = _meta([{"asOf": ""}])
    assert (m["status"], m["asOf"], m["undatedCount"]) == ("missing", None, 1)


def test_data_status_reports_undated_rows(tmp_path):
    _w(tmp_path / "turib-market.json", {"updatedAt": FETCHED, "spotCommodities": [{"asOf": "2026-11-23"}, {"asOf": ""}]})
    row = {s.id: s for s in freshness.evaluate_sections(NOW, tmp_path, tmp_path)}["turib:spotCommodities"]
    assert row.status == "stale" and row.detail.endswith("1 satırda tarih bilinmiyor")


def test_kap_without_as_of_keeps_data_date_empty_and_fetch_time_separate(tmp_path):
    _w(tmp_path / "kap-dividends.json", {"fetchedAt": FETCHED, "asOf": None, "scan": {}})
    _w(tmp_path / "kap-buybacks.json", {"fetchedAt": FETCHED, "asOf": "2026-11-23", "scan": {}})
    rows = {s.id: s for s in freshness.evaluate_sections(NOW, tmp_path, tmp_path)}
    unknown = rows["kap_dividends"]
    assert (unknown.as_of, unknown.fetched_at, unknown.status) == (None, FETCHED, "stale")
    assert f"veri tarihi bilinmiyor · alınma zamanı {FETCHED}" in freshness.summarize([unknown])
    assert (rows["kap_buybacks"].as_of, rows["kap_buybacks"].status) == ("2026-11-23", "fresh")


def test_macro_date_is_oldest_indicator_or_unknown(tmp_path):
    def row(indicators):
        _w(tmp_path / "macro-indicators.json", {"fetchedAt": FETCHED, "indicators": indicators, "evdsEnabled": True})
        return {s.id: s for s in freshness.evaluate_sections(NOW, tmp_path, tmp_path)}["macro_indicators"]

    dated = row([{"asOf": "2026-11-23"}, {"asOf": "2026-10-01"}])
    assert (dated.as_of, dated.fetched_at, dated.status) == ("2026-10-01", FETCHED, "fresh")
    unknown = row([{"asOf": "2026-11-23"}, {}])
    assert (unknown.as_of, unknown.fetched_at, unknown.status) == (None, FETCHED, "stale")


def test_manual_tmo_price_has_no_data_date():
    rep = TmoSource().compare("BUĞDAY EKMEKLİK", manuel_fiyat=18.0)
    assert rep.tarih == ""
    assert rep.piyasa_yorumu.endswith("veri tarihi bilinmiyor.")


def test_arbitrage_without_bulletin_has_no_date(monkeypatch):
    monkeypatch.setattr(regional_arbitrage.TuribSource, "fetch_bulletin_table", lambda self, d=None: [])
    assert regional_arbitrage.RegionalArbitrageScanner().scan(tarih_str="2026-11-24").tarih == ""
