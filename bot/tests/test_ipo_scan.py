"""Halka arz takvimi: "yeni halka arz yok" ile "KAP taraması çalışmadı" ayrılır (ipo-scan.json)."""
import json
from datetime import datetime, timedelta, timezone

import requests

from esham import ipo_scan, news_stream as ns
from esham.sources import Disclosure
from esham.sources import kap as K

T0 = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


def _read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def test_ok_scan_records_time_and_failure_keeps_last_good_time(tmp_path, caplog):
    f = tmp_path / "ipo-scan.json"
    assert ipo_scan.record_scan(ok=True, rows=700, ipo_notice_dates=["2026-12-10"], now=T0, path=f)
    assert _read(f)["lastOkAt"] == T0.isoformat(timespec="seconds") and _read(f)["lastIpoNoticeAt"] == "2026-12-10"
    later = T0 + timedelta(hours=1)
    with caplog.at_level("ERROR"):
        assert ipo_scan.record_scan(ok=False, rows=0, ipo_notice_dates=[], error="ConnectionError", now=later, path=f)
    d = _read(f)
    assert d["lastOk"] is False and d["error"] == "ConnectionError"
    assert d["lastOkAt"] == T0.isoformat(timespec="seconds") and d["lastIpoNoticeAt"] == "2026-12-10"  # son iyi değerler korunur
    assert any("BAŞARISIZ" in r.message for r in caplog.records)  # workflow günlüğünde görünür


def test_ok_scans_do_not_rewrite_file_every_run(tmp_path):
    f = tmp_path / "ipo-scan.json"
    assert ipo_scan.record_scan(ok=True, rows=5, ipo_notice_dates=[], now=T0, path=f)
    assert not ipo_scan.record_scan(ok=True, rows=6, ipo_notice_dates=[], now=T0 + timedelta(minutes=15), path=f)
    assert ipo_scan.record_scan(ok=True, rows=6, ipo_notice_dates=[], now=T0 + timedelta(hours=7), path=f)


def test_kap_failure_is_not_confused_with_an_empty_day(monkeypatch):
    src = K.KapSource()

    def boom(*a, **k):
        raise requests.ConnectionError("x")

    monkeypatch.setattr(K, "kap_post", boom)
    assert src.latest_disclosures() == [] and src.last_fetch["ok"] is False and src.last_fetch["error"] == "ConnectionError"

    class R:
        def raise_for_status(self): pass
        def json(self): return []

    monkeypatch.setattr(K, "kap_post", lambda *a, **k: R())
    assert src.latest_disclosures() == [] and src.last_fetch == {"ok": True, "rows": 0, "error": None}


def test_scan_writes_record_with_ipo_notice_dates(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(ns, "record_scan", lambda **kw: calls.append(kw))
    ipo = Disclosure("X A.Ş.: Taslak İzahname", "X A.Ş.", "2026-12-17", "İzahname", ticker="XXXXX")
    other = Disclosure("Y A.Ş.: Genel Kurul", "Y A.Ş.", "2026-12-17", "Genel Kurul", ticker="YYYYY")
    stream = ns.NewsStream.__new__(ns.NewsStream)
    stream.kap = type("K", (), {"last_fetch": {"ok": True, "rows": 2, "error": None}})()
    stream._record_ipo_scan([ipo, other])
    assert calls == [{"ok": True, "rows": 2, "ipo_notice_dates": ["2026-12-17"], "error": None}]
    stream.kap = type("K", (), {"last_fetch": {"ok": False, "rows": 0, "error": "Timeout"}})()
    stream._record_ipo_scan([])
    assert calls[-1]["ok"] is False and calls[-1]["error"] == "Timeout"
