"""Geç koşular yanıltmasın (timing.py) + VİOP'ta Takasbank verisi yokken çökmeme. Sabit saatli testler (TSİ = UTC+3)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone

import pytest

from esham import main as esham_main
from esham import timing
from esham.timing import decide, relabel, set_current

TR = timezone.utc  # aşağıda UTC ile verilir; TSİ = +3


def utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=timezone.utc)


def tr(y, m, d, h, mi=0):
    """TSİ duvar saatini UTC anına çevirir (UTC+3)."""
    from datetime import timedelta
    return datetime(y, m, d, h, mi, tzinfo=timezone(timedelta(hours=3))).astimezone(timezone.utc)


WED = (2026, 12, 16)   # Çarşamba, işlem günü
THU = (2026, 12, 17)
SAT = (2026, 12, 19)
HOLIDAY_TUE = (2026, 5, 19)  # 19 Mayıs, Borsa İstanbul kapalı


# (komut, TSİ saat, beklenen eylem) — Çarşamba
@pytest.mark.parametrize("cmd,hm,expected", [
    # zamanında
    ("morning-report", (8, 35), "on_time"), ("newsletter", (8, 45), "on_time"), ("global-report", (8, 50), "on_time"),
    ("opening", (10, 25), "on_time"), ("closing", (18, 20), "on_time"), ("heatmap", (13, 5), "on_time"),
    ("heatmap", (18, 40), "on_time"),
    # ~3 saat geç
    ("morning-report", (11, 40), "late"), ("newsletter", (11, 45), "late"), ("global-report", (11, 50), "late"),
    ("opening", (13, 25), "skip"),          # açılış notu 13:00'ten sonra anlamsız
    ("closing", (21, 20), "late"), ("heatmap", (16, 10), "late"), ("heatmap", (21, 40), "late"),
    # ~11 saat geç
    ("morning-report", (19, 30), "skip"), ("newsletter", (19, 40), "skip"),   # akşam sabah postası YOK
    ("opening", (21, 20), "skip"),                                            # 2026-12-16 21:07'deki gerçek yanlış sayfa
    ("global-report", (19, 50), "skip"), ("heatmap", (3, 0), "skip"),
])
def test_same_day_decisions(cmd, hm, expected):
    d = decide(cmd, tr(*WED, *hm))
    assert d.action == expected, (cmd, hm, d.reason)


def test_viop_slots_each_have_own_window():
    assert decide("viop", tr(*WED, 9, 40)).action == "on_time"
    assert decide("viop", tr(*WED, 14, 50)).action == "on_time"
    assert decide("viop", tr(*WED, 12, 0)).action == "late"       # 09:30 koşusu 2.5 sa geç
    assert decide("viop", tr(*WED, 17, 0)).action == "late"       # 14:45 koşusu 2 sa 15 dk geç
    assert decide("viop", tr(*WED, 20, 24)).action == "skip"      # 2026-12-16 20:24 UTC koşusu (23:24 TSİ) benzeri: seans bitti


def test_after_midnight_belongs_to_previous_day_and_is_skipped():
    # Çarşamba 18:15 kapanış koşusu Perşembe 01:36'da başlarsa: dünün kapanışı bugünün tarihiyle yayınlanmaz
    d = decide("closing", tr(*THU, 1, 36))
    assert d.action == "skip" and "başka güne" in d.reason
    # Çarşamba 08:30 sabah bülteni Perşembe 04:28'de (2026-12-16 01:28 UTC'de yayınlanan gerçek vaka)
    d = decide("morning-report", tr(*THU, 4, 28))
    assert d.action == "skip"
    assert decide("newsletter", tr(*THU, 4, 33)).action == "skip"
    assert decide("opening", tr(*THU, 5, 59)).action == "skip"


def test_weekend_is_skipped_for_daily_reports():
    for cmd in ("morning-report", "newsletter", "global-report", "opening", "closing", "heatmap", "viop"):
        assert decide(cmd, tr(*SAT, 10, 30)).action == "skip", cmd
    # Cuma 08:30 sabah koşusu Cumartesi 04:00'te: başka güne taşmış → atla
    assert decide("morning-report", tr(2026, 12, 19, 4, 0)).action == "skip"


def test_holiday_skips_session_reports_but_not_global_morning():
    for cmd in ("opening", "closing", "viop", "heatmap"):
        d = decide(cmd, tr(*HOLIDAY_TUE, 10, 30) if cmd != "closing" else tr(*HOLIDAY_TUE, 18, 20))
        assert d.action == "skip" and "resmî tatil" in d.reason, cmd
    assert not timing.is_trading_day(datetime(2026, 5, 27).date())     # Kurban Bayramı
    assert timing.is_trading_day(datetime(2026, 12, 16).date())
    assert decide("global-report", tr(*HOLIDAY_TUE, 8, 50)).action == "on_time"


def test_weekly_reports_allow_next_morning_but_not_later():
    mon = (2026, 12, 14)
    assert decide("sector", tr(*mon, 9, 10)).action == "on_time"
    assert decide("sector", tr(2026, 12, 15, 4, 15)).action == "late"   # 2026-12-15 04:15 TSİ'de yayınlanan gerçek vaka: gün dışı ama veri tarihi yazılı
    assert decide("sector", tr(2026, 12, 16, 12, 0)).action == "skip"
    assert decide("peer", tr(2026, 12, 15, 5, 0)).action == "late"
    assert decide("weekly-summary", tr(2026, 12, 18, 18, 40)).action == "on_time"   # Cuma
    assert decide("weekly-summary", tr(2026, 12, 18, 23, 0)).action == "late"
    assert decide("weekly-summary", tr(2026, 12, 21, 12, 0)).action == "skip"


def test_unrelated_command_is_never_blocked():
    assert decide("funds", tr(*SAT, 3, 0)).action == "on_time"


def test_relabel_late_title_and_text_name_real_time():
    d = decide("morning-report", tr(*WED, 11, 40))
    set_current(d)
    try:
        title, summary, body = relabel("BIST & Küresel Piyasalar Sabah Raporu", "Özet.", "## Genel Görünüm")
    finally:
        set_current(None)
    assert "11:40 TSİ itibarıyla" in title
    assert "16.12.2026 11:40 TSİ" in summary and "planlanan saatten 3 sa 10 dk geç" in summary
    assert body.startswith("> Bu rapor planlanan saatten")
    # zamanında koşuda hiçbir şey değişmez
    set_current(decide("morning-report", tr(*WED, 8, 35)))
    try:
        assert relabel("T", "S", "B") == ("T", "S", "B")
        assert timing.late_prefix() == ""
    finally:
        set_current(None)


def test_guard_logs_clear_skip_line(capsys):
    d = timing.guard("opening", tr(*WED, 21, 20))
    out = capsys.readouterr().out
    assert not d.publish
    assert "ZAMANLAMA ATLANDI [opening] 16.12.2026 21:20 TSİ" in out
    assert timing.current() is None


def test_ignore_timing_env_for_local_runs(monkeypatch):
    monkeypatch.setenv("ESHAM_IGNORE_TIMING", "1")
    assert decide("opening", tr(*WED, 21, 20)).action == "on_time"


def test_cmd_skips_report_without_calling_producer(monkeypatch):
    called = []
    monkeypatch.setattr(esham_main, "run_opening_report", lambda **k: called.append(1))
    monkeypatch.setattr(timing, "decide", lambda c, now=None: timing.Decision(c, "skip", "test", tr(*WED, 21, 20), 600, None, "x"))
    esham_main._cmd_opening(argparse.Namespace())
    assert called == []


def test_late_social_prefix_and_newsletter_subject_use_tr_date(monkeypatch):
    from esham import newsletter

    d = decide("newsletter", tr(*WED, 11, 45))
    set_current(d)
    try:
        assert timing.late_prefix().startswith("Gecikmeli yayın (16.12.2026 11:45 TSİ)")
        monkeypatch.setattr(timing, "tr_now", lambda now=None: tr(*WED, 11, 45).astimezone(timezone.utc).astimezone(timing.TR_TZ))
        subject, _h, _t = newsletter.build_digest([])
    finally:
        set_current(None)
    assert "16.12.2026" in subject and "11:45 TSİ'de gönderildi" in subject and "08:40" in subject
    # gece yarısından sonra (UTC hâlâ önceki gün): konu TSİ tarihini taşır
    monkeypatch.setattr(timing, "tr_now", lambda now=None: tr(2026, 12, 17, 0, 30).astimezone(timing.TR_TZ))
    subject, _h, _t = newsletter.build_digest([])
    assert "17.12.2026" in subject


# ---- VİOP: Takasbank verisi yok (2026-12-16 koşu 49896553487'nin çöküşü) ---------------------------------------
class _Quote:
    index_symbol, index_price, index_change = "XU030", "13.700,00", "+%0,10"
    has_futures = False
    fetched_at = None


def _viop_args(publish=True):
    return argparse.Namespace(positions=None, params=None, prior_pct=None, publish=publish, no_social=True)


def test_viop_no_margin_does_not_crash_and_publishes_nothing(monkeypatch, capsys):
    class Src:
        def market_quote(self): return _Quote()
        def margin_snapshot(self): return None

    published = []
    monkeypatch.setattr(esham_main, "ViopSource", Src)
    monkeypatch.setattr(esham_main, "run_viop_report", lambda **k: published.append(k))
    monkeypatch.setenv("ESHAM_IGNORE_TIMING", "1")
    with pytest.raises(SystemExit) as e:
        esham_main._cmd_viop(_viop_args())
    assert e.value.code == 1                       # diğer işler gibi: kaynak yok → çıkış 1 (AttributeError değil)
    out = capsys.readouterr().out
    assert "XU030" in out                          # çalışan parça (kotasyon) yazıldı
    assert "Takasbank VİOP teminat verisi okunamadı" in out
    assert "Margin-call" not in out                # uydurma/örnek teminat satırı yok
    assert published == []


def test_viop_no_quote_exits_1_without_publishing(monkeypatch):
    class Snap:
        is_sample = False
        required_margin_total_tl = 1.0
        margin_call_to_required_pct = 1.0
        margined_account_count = 1
        def margin_call_pretty(self): return "1"
        def required_pretty(self): return "1"

    class Src:
        def market_quote(self): return None
        def margin_snapshot(self): return Snap()

    published = []
    monkeypatch.setattr(esham_main, "ViopSource", Src)
    monkeypatch.setattr(esham_main, "run_viop_report", lambda **k: published.append(k))
    monkeypatch.setenv("ESHAM_IGNORE_TIMING", "1")
    with pytest.raises(SystemExit) as e:
        esham_main._cmd_viop(_viop_args())
    assert e.value.code == 1 and published == []


def test_margin_watcher_survives_missing_snapshot(monkeypatch):
    from esham import scheduler

    class Src:
        def margin_snapshot(self): return None

    monkeypatch.setattr(scheduler, "ViopSource", Src)
    w = scheduler.MarginWatcher.__new__(scheduler.MarginWatcher)
    w._prev_pct, w.jump_threshold = 1.0, 0.05
    w.check()  # AttributeError atmamalı
    assert w._prev_pct == 1.0


def test_content_store_applies_late_label_to_published_report(tmp_path, monkeypatch):
    from esham.publishing import ContentStore, ReportDraft

    monkeypatch.setattr("esham.publishing.content_store.ContentStore._git_push", lambda *a, **k: None)
    set_current(decide("closing", tr(*WED, 21, 20)))
    try:
        draft = ReportDraft(title="Kapanış Bülteni (16.12.2026): BIST XU100 -%1,73", category="bist",
                            summary="BIST XU100 endeksi 16.12.2026 seansını 10.707,79 puandan kapattı.", body="## Kapanış Görünümü\n\nVeri.",
                            ai_generated=False)
        path = ContentStore(content_dir=tmp_path, cards_dir=tmp_path).publish(draft)
    finally:
        set_current(None)
    assert path is not None
    import json
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert "21:20 TSİ itibarıyla" in doc["title"]
    assert "planlanan saatten 3 sa 5 dk geç" in doc["summary"]
