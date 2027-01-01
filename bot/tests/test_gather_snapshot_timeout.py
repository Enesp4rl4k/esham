"""Tek bir yavaş/asılı kaynak sabah raporunu düşürmez.

1 Ocak 2027 koşusunda TÜRİB sitesi yanıt vermedi; ``gather_snapshot`` içindeki ``as_completed`` zaman aşımı
(``TimeoutError: 1 (of 8) futures unfinished``) yakalanmadığı için bütün sabah raporu öldü. Beklenen: süresi
dolan kaynak "çekilemedi" sayılır (alan boş), uyarı yazılır, kalan kaynaklarla devam edilir.
"""
from __future__ import annotations

import logging
import threading
import time

from esham import pipeline


def _source(method: str, fn):
    """Kurucusu argümansız, tek yöntemi ``fn`` olan sahte kaynak sınıfı."""
    return type("FakeSource", (), {method: lambda self: fn()})


def _patch_sources(monkeypatch, turib_fn, bist_fn=lambda: "bist-ok"):
    monkeypatch.setattr(pipeline, "BistSource", _source("market_summary", bist_fn))
    monkeypatch.setattr(pipeline, "KapSource", _source("latest_disclosures", lambda: []))
    monkeypatch.setattr(pipeline, "EconomicCalendarSource", _source("daily_events", lambda: ["olay"]))
    monkeypatch.setattr(pipeline, "GlobalMacroSource", _source("snapshot", lambda: "macro-ok"))
    viop = type("FakeViop", (), {"market_quote": lambda self: "quote-ok", "margin_snapshot": lambda self: "margin-ok"})
    monkeypatch.setattr(pipeline, "ViopSource", viop)
    monkeypatch.setattr(pipeline, "SectorSource", _source("snapshot", lambda: ["sektor"]))
    monkeypatch.setattr(pipeline, "TuribSource", _source("snapshot", turib_fn))


def test_hung_source_is_skipped_and_report_continues(monkeypatch, caplog):
    release = threading.Event()
    _patch_sources(monkeypatch, turib_fn=release.wait)  # süresiz asılı kalır
    monkeypatch.setattr(pipeline, "_FETCH_TIMEOUT", 0.3)

    try:
        started = time.monotonic()
        with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
            snapshot = pipeline.gather_snapshot()  # istisna atmamalı
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert elapsed < 5, "asılı kaynak beklenmemeli"
    assert snapshot.turib is None
    assert snapshot.bist == "bist-ok"
    assert snapshot.calendar == ["olay"]
    assert snapshot.macro == "macro-ok"
    assert snapshot.viop_quote == "quote-ok"
    assert snapshot.viop_margin == "margin-ok"
    assert snapshot.sector == ["sektor"]
    assert snapshot.disclosures == []

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("turib" in m and "zaman aşımı" in m for m in warnings), warnings
    assert not any("bist" in m for m in warnings), warnings


def test_failing_source_still_skipped_with_warning(monkeypatch, caplog):
    def boom():
        raise RuntimeError("site kapalı")

    _patch_sources(monkeypatch, turib_fn=lambda: "turib-ok", bist_fn=boom)
    monkeypatch.setattr(pipeline, "_FETCH_TIMEOUT", 5)

    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        snapshot = pipeline.gather_snapshot()

    assert snapshot.bist is None
    assert snapshot.turib == "turib-ok"
    assert snapshot.macro == "macro-ok"
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("bist" in m and "site kapalı" in m for m in warnings), warnings


def test_sources_run_in_daemon_threads(monkeypatch):
    """Asılı kalan kaynak süreç çıkışını kilitlemesin: iş parçacığı daemon olmalı."""
    seen: dict[str, bool] = {}

    def record():
        seen["daemon"] = threading.current_thread().daemon
        return "turib-ok"

    _patch_sources(monkeypatch, turib_fn=record)
    monkeypatch.setattr(pipeline, "_FETCH_TIMEOUT", 5)

    assert pipeline.gather_snapshot().turib == "turib-ok"
    assert seen == {"daemon": True}
